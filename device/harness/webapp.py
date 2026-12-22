"""Application adapter, JSON/NDJSON routes and turn runner for the web console."""

import gc
import json
import os

from . import __version__
from .agent import (
    AgentError,
    SEARCH_PROVIDERS,
    auto_source_is_safe,
    message_kind,
)
from .config import (
    ConfigDraft,
    ConfigError,
    normalize_i2s_gain_mode,
    normalize_tts_voice,
    read_text,
    validate_ca_path,
    validate_i2s_pin,
    validate_i2s_pins,
    validate_tts_url,
    write_text,
)
from .llm import (
    LLMStreamCancelled,
    default_base_url,
    normalize_api_provider,
    normalize_thinking_level,
)
from .web import WebError
from .webauth import (
    WebAuthError,
    cookie_header,
    expired_cookie_header,
    parse_cookie,
)


# The web file manager can browse the whole MicroPython VFS, but only
# /workspace is user data. Everything else is system firmware, configuration
# or harness state and must stay read-only from this interface.
FILE_SENSITIVE_NAMES = ("secrets.json", "mcp.json")
FILE_PROTECTED_PATHS = ("/workspace", "/workspace/tmp")
FILE_LIST_LIMIT = 200
# One whole workspace file in UTF-8 can be up to four bytes per character.
# This is an HTTP/editor transport bound, not a workspace storage quota.
FILE_MAX_BYTES = 524288
# Request bodies are read into RAM; keep a transport bound independent of
# workspace storage.
FILE_BODY_LIMIT = 1048576


def _error(message, status=400, code="invalid"):
    return WebError(message, status, code)


def _asset_path(name):
    """Locate a static UI file beside webapp.py/webapp.mpy (or test source)."""
    path = str(globals().get("__file__", "/harness/webapp.py")).replace("\\", "/")
    directory = path.rsplit("/", 1)[0] if "/" in path else "/harness"
    return directory + "/" + name


def _tts_available(config):
    # Do not import the optional speech engine just to report "disabled".
    if not config.get("tts_enabled", False):
        return False
    from .speech import tts_available
    return tts_available(config)


def _boolean(body, key, default=None):
    if key not in body:
        return default
    value = body[key]
    if not isinstance(value, bool):
        raise _error("%s must be a JSON boolean" % key, 400, "invalid")
    return value


def _search_status(app, key, default):
    try:
        return app.agent.search_status().get(key, default)
    except Exception:
        return default


def _truncate(value, limit):
    value = value or ""
    if len(value) <= limit:
        return value, False
    if limit <= 0:
        return "", True
    marker = "\n...[truncated]"
    if limit <= len(marker):
        return value[:limit], True
    return value[:limit - len(marker)] + marker, True


class WebCommandInteractive(Exception):
    pass


class WebCommandConfirm(Exception):
    pass


class CommandCaptureSink:
    def __init__(self, limit=16384, confirmed=False):
        self.limit = limit
        self.confirmed = confirmed
        self.parts = []
        self.size = 0
        self.closed = False

    def _append(self, text):
        text = str(text)
        remaining = self.limit - self.size
        if remaining > 0:
            part = text[:remaining]
            self.parts.append(part)
            self.size += len(part)
        if len(text) > remaining:
            self.closed = True

    def write(self, text):
        self._append(text)

    def line(self, text=""):
        self._append(str(text) + "\n")

    def readline(self, prompt="", secret=False):
        raise WebCommandInteractive(
            "This command needs interactive input; use the corresponding web "
            "form or the serial console")

    def ask_yes_no(self, prompt, default=False):
        if self.confirmed:
            self._append("%s yes (confirmed)\n" % prompt)
            return True
        raise WebCommandConfirm(prompt)

    def model_start(self):
        self._append("--- model request ---\n")

    def model_result(self, error, llm):
        if error:
            self._append("model error: %s\n" % error)

    def reasoning(self, text):
        self._append(text)

    def content(self, text):
        self._append(text)

    def notice(self, text):
        self._append(str(text) + "\n")

    def tool_start(self, name, args):
        self._append("tool %s\n" % name)

    def tool_result(self, name, result):
        self._append("tool %s %s\n" % (name, "OK" if result.ok else "ERROR"))
        if result.output:
            self._append(result.output + "\n")
        if result.error:
            self._append(result.error + "\n")

    def execution(self, result):
        self._append("execution %s %sms\n" % ("OK" if result.ok else "ERROR", result.elapsed_ms))

    def getvalue(self):
        value = "".join(self.parts)
        if self.closed:
            value += "\n...[command output truncated]"
        return value


class WebTurnSink:
    def __init__(self, writer, app):
        self.writer = writer
        self.app = app
        self.pending_kind = None
        self.pending_text = ""
        self.closed = False
        self.cancelled = False
        try:
            batch_chars = int(app.config.get("web_stream_batch_chars", 32))
        except (TypeError, ValueError):
            batch_chars = 32
        self.batch_chars = max(1, batch_chars)
        self.size = 0
        self.reasoning_size = 0

    def _send(self, value):
        if self.cancelled:
            return False
        if self.closed or self.writer.closed:
            self.closed = True
            raise LLMStreamCancelled()
        if not self.writer.event(value):
            self.closed = True
            raise LLMStreamCancelled()
        return True

    def stop(self):
        # The client is gone or the user pressed Stop: drop pending text and
        # make the remaining cleanup calls no-ops.
        self.cancelled = True
        self.pending_text = ""
        self.pending_kind = None
        self.closed = True

    def check_cancel(self):
        if self.cancelled or self.closed:
            raise LLMStreamCancelled()
        if self.writer.client_closed():
            self.stop()
            raise LLMStreamCancelled()

    def _append(self, kind, text):
        if not text or self.cancelled:
            return
        if self.pending_kind != kind:
            self.flush()
            self.pending_kind = kind
        # Reasoning and answer text are streamed only and never stored on the
        # device, so do not cap either here. The browser appends text
        # incrementally; content must remain complete even for long answers.
        part = text
        if kind == "reasoning":
            self.reasoning_size += len(part)
        else:
            self.size += len(part)
        self.pending_text += part
        if len(self.pending_text) >= self.batch_chars:
            self.flush()

    def flush(self):
        if not self.pending_text:
            return
        kind = self.pending_kind
        text = self.pending_text
        self.pending_text = ""
        self.pending_kind = None
        if kind == "reasoning":
            self._send({"t": "reasoning", "d": text})
        else:
            self._send({"t": "content", "d": text})

    def start(self):
        self._send({"t": "start"})

    def write(self, text):
        self.notice(text)

    def line(self, text=""):
        self.notice(str(text))

    def readline(self, prompt="", secret=False):
        raise WebCommandInteractive("This action requires the serial console")

    def ask_yes_no(self, prompt, default=False):
        raise WebCommandInteractive("This action requires serial confirmation")

    def model_start(self):
        self.flush()
        self._send({"t": "model_start"})

    def model_result(self, error, llm):
        self.flush()
        value = {
            "t": "model", "ok": not bool(error),
            "finish": getattr(llm, "last_finish_reason", None),
            "elapsed_ms": getattr(llm, "last_elapsed_ms", 0),
            "timeout_ms": getattr(llm, "last_timeout_ms", 0),
            "header_timeout_ms": getattr(llm, "last_header_timeout_ms", 0),
            "idle_timeout_ms": getattr(llm, "last_idle_timeout_ms", 0),
            "event_idle_timeout_ms": getattr(llm, "last_event_idle_timeout_ms", 0),
            "headers_ms": getattr(llm, "last_headers_ms", 0),
            "first_token_ms": getattr(llm, "last_first_token_ms", 0),
            "token_count": getattr(llm, "last_token_count", 0),
            "max_gap_ms": getattr(llm, "last_max_gap_ms", 0),
            "tail_gap_ms": getattr(llm, "last_tail_gap_ms", 0),
            "reasoning_chars": getattr(llm, "last_reasoning_chars", 0),
            "content_chars": getattr(llm, "last_content_chars", 0),
            "streamed": bool(getattr(llm, "last_streamed", False)),
            "thinking_level": getattr(llm, "last_thinking_level", ""),
            "thinking_configured": getattr(
                llm, "last_thinking_configured", ""),
            "thinking_overridden": bool(
                getattr(llm, "last_thinking_overridden", False)),
            "input_tokens": getattr(llm, "last_input_tokens", 0),
            "output_tokens": getattr(llm, "last_output_tokens", 0),
            "cache_read_tokens": getattr(llm, "last_cache_read_tokens", 0),
            "cache_creation_tokens": getattr(
                llm, "last_cache_creation_tokens", 0),
        }
        if error:
            value["error"] = str(error)[:600]
        self._send(value)

    def reasoning(self, text):
        self._append("reasoning", text)

    def content(self, text):
        self._append("content", text)

    def notice(self, text):
        self.flush()
        self._send({"t": "notice", "d": str(text)[:2000]})

    def question(self, question):
        self.flush()
        value = {
            "t": "question",
            "header": str(question.get("header") or "Question")[:40],
            "question": str(question.get("question") or "")[:1000],
            "options": question.get("options") or [],
            "allow_custom": bool(question.get("allow_custom", True)),
        }
        self._send(value)

    def tool_start(self, name, args):
        self.flush()
        self._send({"t": "tool", "phase": "start", "name": name, "args": args})

    def tool_result(self, name, result):
        self.flush()
        output, _ = _truncate(result.output, 2048)
        error, _ = _truncate(result.error, 512)
        self._send({
            "t": "tool", "phase": "result", "name": name,
            "ok": bool(result.ok), "output": output, "error": error,
            "elapsed_ms": result.elapsed_ms,
        })

    def response(self, explanation, has_code, streamed):
        self.flush()
        if not streamed and explanation:
            text = explanation
            self.size += len(text)
            while text:
                chunk = text[:2048]
                text = text[2048:]
                self._send({"t": "content", "d": chunk})
        self._send({
            "t": "response", "text": "",
            "has_code": bool(has_code),
            "streamed": bool(streamed),
        })

    def code(self, source, auto, safe, timeout_s=None, background=False,
             runnable=True):
        self.flush()
        self._send({
            "t": "code", "source": source or "", "chars": len(source or ""),
            "auto": bool(auto), "safe": bool(safe),
            "timeout_s": timeout_s, "background": bool(background),
            "runnable": bool(runnable),
        })

    def skill(self, proposal):
        self.flush()
        self._send({
            "t": "skill", "name": proposal.get("name", ""),
            "description": proposal.get("description", ""),
            "body": proposal.get("body", ""),
        })

    def execution(self, result, auto=False):
        self.flush()
        self._send({
            "t": "execution", "ok": bool(result.ok),
            "timed_out": bool(getattr(result, "timed_out", False)),
            "cancelled": bool(getattr(result, "cancelled", False)),
            "output": result.output or "", "error": result.error or "",
            "elapsed_ms": result.elapsed_ms, "auto": bool(auto),
            "recovered": bool(getattr(self.app.agent, "recovered_execution", False)),
        })

    def feedback(self, turn):
        self.flush()
        self._send({"t": "feedback", "turn": turn})

    def background(self, job, phase="queued"):
        self.flush()
        self._send({
            "t": "background", "phase": job.get("phase", phase),
            "id": job.get("id", 0),
            "auto": bool(job.get("auto")),
            "recovered": bool(job.get("recovered")),
            "timeout_s": job.get("timeout"),
            "source_chars": int(job.get("source_chars", 0) or 0),
            "task": str(job.get("task") or "")[:200],
            "note": str(job.get("note") or "")[:200],
        })

    def done(self, pending, turns, user_index=None):
        self.flush()
        self._send({
            "t": "done", "pending": pending, "turns": turns,
            "user_index": user_index,
        })

    def error(self, message, code="internal"):
        self.flush()
        # Tool-limit reports include a bounded list of completed tool calls;
        # keep enough room for it without allowing unbounded model errors.
        self._send({"t": "error", "code": code, "message": str(message)[:4000]})


class WebApp:
    def __init__(self, app, auth):
        self.app = app
        self.auth = auth

    def body_limit(self):
        # File writes are JSON-escaped and read into RAM. Workspace storage
        # itself has no quota; this is only a per-request transport bound.
        return FILE_BODY_LIMIT

    def request_timeout(self):
        try:
            value = int(self.app.config.get("web_request_timeout_s", 30))
        except (TypeError, ValueError):
            value = 30
        return max(1, min(value, 120))

    def _start_stream(self, writer):
        try:
            return writer.start_stream()
        except BaseException:
            self.app.end_operation()
            raise

    def tick(self):
        self.app.tick()

    def queue_notice(self, text):
        self.app.queue_notice(text)

    def _status(self):
        try:
            return self.app.network.status()
        except Exception:
            return {"mode": "off", "sta_ip": "", "ap_ip": "", "ap_active": False,
                    "ap_ssid": "", "sta_connected": False, "connected": False}

    def _allowed_hosts(self):
        hosts = ["127.0.0.1", "localhost"]
        status = self._status()
        for key in ("sta_ip", "ap_ip"):
            value = status.get(key)
            if value and value not in hosts:
                hosts.append(value)
        return hosts

    def _validate(self, req):
        host = req.host_name()
        if not host or host not in self._allowed_hosts():
            raise _error("Unexpected Host header", 421, "invalid")
        if req.method == "POST":
            if req.header("x-harness") != "1":
                raise _error("Missing X-Harness header", 403, "invalid")
            origin = req.header("origin")
            if origin and origin != ("http://" + req.host):
                raise _error("Origin mismatch", 403, "invalid")
            content_type = req.header("content-type", "").lower()
            if "application/json" not in content_type:
                raise _error("Expected application/json", 415, "invalid")

    def _json(self, req, limit=None):
        if limit is None:
            limit = int(self.app.config.get("web_body_limit", 32768))
        if len(req.body) > limit:
            raise _error("Request body is too large", 413, "invalid")
        try:
            value = json.loads(req.body.decode("utf-8"))
        except (ValueError, UnicodeError):
            raise _error("Invalid JSON body", 400, "invalid")
        if not isinstance(value, dict):
            raise _error("JSON body must be an object", 400, "invalid")
        return value

    def _token(self, req):
        return parse_cookie(req.header("cookie"))

    def _require(self, req):
        token = self._token(req)
        if not token or not self.auth.valid(token):
            raise _error("Authentication required", 401, "auth")
        return token

    def _is_ap_peer(self, req):
        if not self.app.config.get("web_setup_ap_only", True):
            return True
        if req.peer_ip in ("127.0.0.1", "::1"):
            return True
        status = self._status()
        if not status.get("ap_active"):
            return False
        ap_ip = status.get("ap_ip") or "192.168.4.1"
        prefix = ap_ip.rsplit(".", 1)[0] + "."
        return req.peer_ip.startswith(prefix)

    def _cookie(self, token):
        return cookie_header(token, int(self.app.config.get("web_session_ttl_s", 43200)))

    def _setup_view(self):
        status = self._status()
        reset_note = ""
        note_fn = getattr(self.app, "reset_note", None)
        if note_fn is not None:
            try:
                reset_note = note_fn()
            except Exception:
                reset_note = ""
        return {
            "setup_required": not self.auth.configured(),
            "mode": status.get("mode", "off"),
            "ap_active": bool(status.get("ap_active")),
            "ap_ssid": status.get("ap_ssid", ""),
            "ap_ip": status.get("ap_ip", "192.168.4.1"),
            "ap_off_in_s": status.get("ap_off_in_s", 0),
            "sta_ip": status.get("sta_ip", ""),
            "port": int(self.app.config.get("web_port", 80)),
            "version": __version__,
            "last_reset": getattr(self.app, "reset_info", None),
            "reset_note": reset_note,
        }

    def _pending_view(self):
        agent = self.app.agent
        # Capture references once instead of asking for a kind and then reading
        # it again. A concurrent serial discard may make this snapshot stale,
        # but it can no longer turn a routine status poll into an exception.
        source = agent.pending_source
        skill = agent.pending_skill
        if source is not None:
            return {
                "kind": "code", "code": source,
                "safe": auto_source_is_safe(source),
                "timeout_s": agent.pending_timeout
                if agent.pending_timeout is not None
                else self.app.config.get("code_timeout_s", 20),
                "skill": None,
            }
        if skill is not None:
            return {
                "kind": "skill", "code": None, "safe": None,
                "skill": skill,
            }
        return {
            "kind": "none", "code": None, "safe": None,
            "skill": None,
        }

    @staticmethod
    def _empty_live():
        return {
            "id": 0, "active": False, "chars": 0,
            "reasoning_chars": 0, "truncated": False, "turns": 0,
        }

    def _live_status(self):
        view = getattr(self.app, "live_status", None)
        if view is None:
            return self._empty_live()
        try:
            return view()
        except Exception:
            return self._empty_live()

    def _live_view(self):
        view = getattr(self.app, "live_view", None)
        if view is None:
            value = self._empty_live()
            value.update({"content": "", "reasoning": "",
                          "started_ms": 0, "finished_ms": 0})
            return value
        try:
            return view()
        except Exception:
            value = self._empty_live()
            value.update({"content": "", "reasoning": "",
                          "started_ms": 0, "finished_ms": 0})
            return value

    def _status_view(self):
        status = self._status()
        agent = self.app.agent
        try:
            usage = agent.context_usage()
        except Exception:
            usage = {"messages": len(agent.history), "chars": 0,
                     "estimated_tokens": 0, "percent": 0}
        pending = self._pending_view()
        try:
            heap = gc.mem_free()
        except AttributeError:
            heap = None
        flash_free = None
        flash_total = None
        statvfs = getattr(os, "statvfs", None)
        if statvfs is not None:
            try:
                stats = statvfs("/")
                block = stats[0]
                flash_total = block * stats[2]
                flash_free = block * stats[3]
            except (OSError, IndexError, TypeError):
                pass
        return {
            "ok": True,
            "setup_required": not self.auth.configured(),
            "version": __version__,
            "mode": status.get("mode", "off"),
            "sta_ip": status.get("sta_ip", ""),
            "sta_ssid": status.get("sta_ssid", ""),
            "ap_active": bool(status.get("ap_active")),
            "ap_ip": status.get("ap_ip", ""),
            "ap_ssid": status.get("ap_ssid", ""),
            "ap_off_in_s": status.get("ap_off_in_s", 0),
            "connecting": bool(status.get("connecting")),
            "wifi_error": status.get("last_error", ""),
            "wifi_configured": bool(self.app.config.secret("wifi_ssid")),
            "heap_free": heap,
            "flash_free": flash_free,
            "flash_total": flash_total,
            "history": {
                "messages": usage.get("messages", 0),
                "chars": usage.get("chars", 0),
                "estimated_tokens": usage.get("estimated_tokens", 0),
                "percent": usage.get("percent", 0),
                "summary_chars": len(getattr(agent, "summary", "") or ""),
                "trimmed_messages": usage.get("trimmed_messages", 0),
                "omitted_messages": usage.get("omitted_messages", 0),
            },
            "pending": pending,
            "pending_block": (
                self.app.pending_block_reason()
                if getattr(self.app, "pending_block_reason", None) is not None
                else ""),
            "question": getattr(agent, "pending_question", None),
            "background": self.app.background_view(),
            "backgrounds": self.app.background_views(result_limit=4096),
            "background_records": (
                len(self.app.backgrounds.snapshot())
                if getattr(self.app, "backgrounds", None) is not None else 0),
            "background_limit": (
                self.app.backgrounds.max_records
                if getattr(self.app, "backgrounds", None) is not None else 0),
            "background_active": bool(self.app.background_active()),
            "schedules": (
                self.app.schedule_views()
                if getattr(self.app, "schedule_views", None) is not None
                else []
            ),
            "schedule_seq": int(getattr(self.app, "schedule_seq", 0) or 0),
            "auto": {
                "run": bool(self.app.config.get("auto_run", False)),
                "feedback": bool(self.app.config.get("auto_feedback", True)),
                "background": bool(
                    self.app.config.get("background_execution", True)),
                "continue_seq": int(
                    getattr(self.app, "auto_continue_seq", 0)),
            },
            "live": self._live_status(),
            "model": {
                "provider": normalize_api_provider(
                    self.app.config.get("api_provider", "openai")
                ),
                "base_url": self.app.config.get("base_url", ""),
                "model": self.app.config.get("model", ""),
                "api_key_set": bool(self.app.config.secret("api_key")),
                "usage": {
                    "input_tokens": getattr(self.app.llm, "last_input_tokens", 0),
                    "output_tokens": getattr(self.app.llm, "last_output_tokens", 0),
                    "cache_read_tokens": getattr(
                        self.app.llm, "last_cache_read_tokens", 0),
                    "cache_creation_tokens": getattr(
                        self.app.llm, "last_cache_creation_tokens", 0),
                },
            },
            "thinking": {
                "level": self.app.config.get("thinking_level", "high"),
                "show": bool(self.app.config.get("show_thinking", False)),
                # What the most recent request actually sent, and whether an
                # internal override (compaction summary) changed it.
                "effective": getattr(
                    self.app.llm, "last_thinking_level", ""),
                "configured": getattr(
                    self.app.llm, "last_thinking_configured", ""),
                "overridden": bool(
                    getattr(self.app.llm, "last_thinking_overridden", False)),
                "last_reasoning_chars": getattr(
                    self.app.llm, "last_reasoning_chars", 0),
            },
            "mcp": {
                "enabled": bool(self.app.config.get("mcp_enabled", True)),
                "servers": len(
                    self.app.mcp_store.load()
                    if getattr(self.app, "mcp_store", None) is not None else []
                ),
                "tools": len(getattr(getattr(self.app, "mcp", None), "tools", [])),
            },
            "sessions": self.auth.session_count(),
            "busy": self.app.is_busy(),
            "turn_busy": (
                self.app.is_turn_busy()
                if getattr(self.app, "is_turn_busy", None) is not None
                else self.app.is_busy()
            ),
            "busy_source": self.app.busy_source,
            "web_stack_kb": int(
                getattr(getattr(self.app, "web", None), "stack_kb", 0) or 0),
            "config_pending": bool(
                getattr(self.app, "pending_config", None) is not None),
        }

    def _config_view(self, config=None):
        config = config or self.app.config
        status = self._status()
        ca_file = config.get("ca_file") or ""
        try:
            os.stat(ca_file)
            ca_present = True
        except (OSError, TypeError, ValueError):
            ca_present = False
        try:
            usage = self.app.agent.context_usage()
        except Exception:
            usage = {"messages": 0, "chars": 0}
        return {
            "ok": True,
            "config_pending": bool(
                getattr(self.app, "pending_config", None) is not None),
            "wifi_ssid": config.secret("wifi_ssid"),
            "wifi_password_set": bool(config.secret("wifi_password")),
            "api_provider": normalize_api_provider(
                config.get("api_provider", "openai")
            ),
            "base_url": config.get("base_url", ""),
            "model": config.get("model", ""),
            "api_key_set": bool(config.secret("api_key")),
            "search_enabled": bool(config.get("search_enabled", True)),
            "search_provider": config.get("search_provider", "auto"),
            "search_provider_effective": _search_status(
                self.app, "effective", "bing"),
            "search_provider_fallback": _search_status(
                self.app, "fallback", False),
            "search_bing_url": config.get("search_bing_url", ""),
            "ntp_server": config.get("ntp_server", "pool.ntp.org"),
            "ntp_sync_interval_s": config.get(
                "ntp_sync_interval_s", 21600),
            "timezone_offset_minutes": config.get(
                "timezone_offset_minutes", 480),
            "http_tool_enabled": bool(
                config.get("http_tool_enabled", True)),
            "http_tool_allow_http": bool(
                config.get("http_tool_allow_http", False)),
            "mcp_enabled": bool(config.get("mcp_enabled", True)),
            "persist_conversation": bool(
                config.get("persist_conversation", True)),
            "ca_file": config.get("ca_file", "/ca.pem"),
            "ca_present": ca_present,
            "tls_verify": bool(config.get("tls_verify", True)),
            "thinking_level": config.get("thinking_level", "high"),
            "show_thinking": bool(config.get("show_thinking", False)),
            "auto_run": bool(config.get("auto_run", False)),
            "auto_feedback": bool(config.get("auto_feedback", True)),
            "native_tools": bool(config.get("native_tools", True)),
            "prompt_cache": bool(config.get("prompt_cache", True)),
            "background_execution": bool(
                config.get("background_execution", True)),
            "background_max_jobs": int(
                config.get("background_max_jobs", 4)),
            "schedule_max_tasks": int(
                config.get("schedule_max_tasks", 8)),
            "schedule_min_interval_s": int(
                config.get("schedule_min_interval_s", 30)),
            "web_port": config.get("web_port", 80),
            "web_enabled": bool(config.get("web_enabled", True)),
            "web_password_set": self.auth.configured(),
            "ap_ssid": status.get("ap_ssid", ""),
            "ap_password_set": bool(config.secret("ap_password")),
            "mode": status.get("mode", "off"),
            "sta_ip": status.get("sta_ip", ""),
            "ap_ip": status.get("ap_ip", ""),
            "ap_active": bool(status.get("ap_active")),
            "history": {"messages": usage.get("messages", 0), "chars": usage.get("chars", 0)},
            "max_tokens": config.get("max_tokens", 32768),
            "context_tokens": config.get("context_tokens", 200000),
            "auto_compact": bool(config.get("auto_compact", True)),
            "auto_compact_tokens": config.get(
                "auto_compact_tokens", 150000),
            "max_turns": config.get("max_turns", 64),
            "max_tool_calls": config.get("max_tool_calls", 128),
            "input_limit": config.get("input_limit", 2000),
            "stream_header_timeout": config.get("stream_header_timeout", 300),
            "stream_idle_timeout": config.get("stream_idle_timeout", 300),
            "stream_event_idle_timeout": config.get(
                "stream_event_idle_timeout", 300
            ),
            "stream_first_token_timeout": config.get(
                "stream_first_token_timeout", 600
            ),
            "request_timeout": config.get("request_timeout", 120),
            "api_retries": config.get("api_retries", 3),
            "api_retry_base_ms": config.get("api_retry_base_ms", 1000),
            "api_retry_max_ms": config.get("api_retry_max_ms", 30000),
            "api_retry_after_max_ms": config.get(
                "api_retry_after_max_ms", 300000
            ),
            "api_retry_jitter_pct": config.get("api_retry_jitter_pct", 25),
            "tts_enabled": bool(config.get("tts_enabled", False)),
            "tts_url": config.get("tts_url", ""),
            "tts_voice_id": config.get("tts_voice_id", "stella"),
            "tts_filter_markdown": config.get(
                "tts_filter_markdown", True) is not False,
            "tts_normalize_text": config.get(
                "tts_normalize_text", True) is not False,
            "tts_timeout_s": config.get("tts_timeout_s", 120),
            "tts_max_chars": config.get("tts_max_chars", 300),
            "tts_max_duration_s": config.get("tts_max_duration_s", 120),
            "tts_volume": config.get("tts_volume", 80),
            "i2s_bclk_pin": config.get("i2s_bclk_pin", -1),
            "i2s_lrc_pin": config.get("i2s_lrc_pin", -1),
            "i2s_dout_pin": config.get("i2s_dout_pin", -1),
            "i2s_gain_pin": config.get("i2s_gain_pin", -1),
            "i2s_sd_pin": config.get("i2s_sd_pin", -1),
            "i2s_sd_active_low": config.get(
                "i2s_sd_active_low", False) is True,
            "i2s_gain_mode": config.get("i2s_gain_mode", "high"),
            "tts_api_key_set": bool(config.secret("tts_api_key")),
            "tts_available": _tts_available(config),
        }

    def _history_view(self, limit):
        messages = list(self.app.agent.history)
        limit = max(1, min(limit, int(self.app.config.get("web_history_limit", 200))))
        selected = messages[-limit:]
        window_start = len(messages) - len(selected)
        total_limit = max(0, int(self.app.config.get("web_history_chars", 131072)))
        newest_first = []
        total = 0
        truncated = len(messages) > len(selected)
        # Spend the bounded response budget on the newest messages first, then
        # restore chronological order for the browser.
        for offset in range(len(selected) - 1, -1, -1):
            message = selected[offset]
            kind = message_kind(message)
            # Tool/execution observations are also capped in the live stream
            # at 2048 characters. Keeping the same cap here leaves room for
            # assistant reasoning; otherwise a tool-heavy turn can spend the
            # whole history budget on outputs and drop every thinking bubble.
            content_limit = 2048 if kind == "observation" else 8192
            content, cut = _truncate(message.get("content", ""), content_limit)
            if total + len(content) > total_limit:
                truncated = True
                if newest_first:
                    break
                content, cut = _truncate(content, total_limit)
                if not content:
                    break
            role = message.get("role", "")
            reasoning = ""
            if role == "assistant":
                raw_reasoning = message.get("reasoning", "")
                if isinstance(raw_reasoning, str):
                    reasoning = raw_reasoning[:4096]
                    room = total_limit - total - len(content)
                    if room <= 0:
                        reasoning = ""
                    elif len(reasoning) > room:
                        reasoning = reasoning[:room]
            total += len(content) + len(reasoning)
            truncated = truncated or cut
            newest_first.append({
                "role": role, "content": content,
                "reasoning": reasoning,
                "truncated": cut,
                "index": window_start + offset,
                "kind": kind,
            })
            if total >= total_limit:
                truncated = truncated or len(newest_first) < len(selected)
                break
        newest_first.reverse()
        return {
            "ok": True,
            "messages": newest_first,
            "chars": total,
            "truncated": truncated,
            "start_index": (
                newest_first[0]["index"] if newest_first else len(messages)),
            "total_messages": len(messages),
            "shown_messages": len(newest_first),
            "summary_chars": len(getattr(self.app.agent, "summary", "")),
        }

    def _send_static(self, req, writer, name, content_type):
        """Stream a static UI asset from flash without caching its text in RAM.

        Each file gets a small validator from version/size/mtime. Browsers
        revalidate with If-None-Match and receive an empty 304 after the first
        load, avoiding repeated flash reads and Wi-Fi transfers; changed assets
        get a new validator and are sent immediately on the next page load.
        """
        target = _asset_path(name)
        try:
            stat = os.stat(target)
            etag = '"%s-%s-%s"' % (__version__, stat[6], stat[8])
        except (OSError, IndexError):
            raise _error("Static asset unavailable", 500, "internal")
        extra = (("ETag", etag),)
        if req.header("if-none-match") == etag:
            not_modified = getattr(writer, "send_not_modified", None)
            if not_modified is not None:
                try:
                    not_modified(extra=extra)
                    return
                except OSError:
                    if getattr(writer, "headers_sent", False):
                        raise
                    raise _error("Static asset unavailable", 500, "internal")
        sender = getattr(writer, "send_file", None)
        if sender is not None:
            try:
                sender(target, content_type, extra=extra,
                       cache_control="no-cache")
                return
            except OSError:
                if getattr(writer, "headers_sent", False):
                    raise
                raise _error("Static asset unavailable", 500, "internal")
        try:
            with open(target, "rb") as stream:
                body = stream.read().decode("utf-8")
        except OSError:
            raise _error("Static asset unavailable", 500, "internal")
        # Test writers without the streaming API still get the full body.
        try:
            writer.send_response(200, body, content_type, extra=extra)
        except TypeError:
            writer.send_response(200, body, content_type)

    def handle(self, req, writer):
        try:
            self._validate(req)
            path = req.path
            if req.method == "GET" and path in ("/", "/app.css", "/app.js", "/favicon.ico"):
                if path == "/":
                    self._send_static(req, writer, "webui_index.html",
                                      "text/html; charset=utf-8")
                elif path == "/app.css":
                    self._send_static(req, writer, "webui_app.css",
                                      "text/css; charset=utf-8")
                elif path == "/app.js":
                    self._send_static(req, writer, "webui_app.js",
                                      "application/javascript; charset=utf-8")
                else:
                    writer.send_response(204, b"", "text/plain")
                return
            if path == "/api/setup":
                if req.method == "GET":
                    writer.send_json(200, self._setup_view())
                    return
                # Password hashing (10k SHA-256 rounds) must not run on the
                # HTTP accept thread.
                self._detach_json(writer, lambda: self._setup(req, writer))
                return
            if path == "/api/login" and req.method == "POST":
                self._login(req, writer)
                return
            if not path.startswith("/api/"):
                raise _error("Not found", 404, "invalid")
            token = self._require(req)
            if path == "/api/logout" and req.method == "POST":
                self.auth.logout(token)
                writer.send_json(200, {"ok": True}, extra=[("Set-Cookie", expired_cookie_header())])
                return
            if path == "/api/status" and req.method == "GET":
                writer.send_json(200, self._status_view())
                return
            if path == "/api/live" and req.method == "GET":
                writer.send_json(200, self._live_view())
                return
            if path == "/api/history" and req.method == "GET":
                try:
                    limit = int(req.query.get("limit", self.app.config.get("web_history_limit", 50)))
                except ValueError:
                    limit = 50
                writer.send_json(200, self._history_view(limit))
                return
            if path == "/api/config":
                if req.method == "GET":
                    writer.send_json(200, self._config_view(
                        getattr(self.app, "pending_config", None)
                        or self.app.config))
                else:
                    body = self._json(req)
                    if body.get("web_password"):
                        # Checking the current password and hashing the new one
                        # are deliberately detached from the accept thread.
                        self._detach_json(
                            writer,
                            lambda: self._update_config(
                                req, writer, token, body=body))
                    else:
                        self._update_config(req, writer, token, body=body)
                return
            if path == "/api/config/ca" and req.method == "POST":
                self._update_ca(req, writer)
                return
            if path == "/api/mcp":
                if req.method == "GET":
                    writer.send_json(200, self._mcp_view())
                else:
                    # merge/reload can fetch remote metadata; keep the accept
                    # loop free for status and stop requests.
                    self._detach_json(
                        writer, lambda: self._update_mcp(req, writer))
                return
            if path == "/api/mcp/refresh" and req.method == "POST":
                self._detach_json(
                    writer, lambda: self._refresh_mcp(writer))
                return
            if path == "/api/auto" and req.method == "POST":
                self._update_auto(req, writer)
                return
            if path == "/api/rewind" and req.method == "POST":
                # Rewind can rewrite the full conversation base snapshot.
                self._detach_json(writer, lambda: self._rewind(req, writer))
                return
            if path == "/api/stop" and req.method == "POST":
                self._stop_turn(req, writer)
                return
            if path == "/api/chat" and req.method == "POST":
                self._chat(req, writer)
                return
            if path == "/api/run" and req.method == "POST":
                self._run(req, writer)
                return
            if path == "/api/continue" and req.method == "POST":
                self._continue(req, writer)
                return
            if path == "/api/background/discard" and req.method == "POST":
                self._discard_background(req, writer)
                return
            if path == "/api/background/stop" and req.method == "POST":
                self._stop_background(req, writer)
                return
            if path == "/api/schedules":
                if req.method == "GET":
                    self._schedules_view(req, writer)
                else:
                    self._update_schedules(req, writer)
                return
            if path == "/api/skills" and req.method == "GET":
                self._skills_view(req, writer)
                return
            if path == "/api/files" and req.method == "GET":
                writer.send_json(200, self._files_view(
                    req.query.get("path", "/")))
                return
            if path == "/api/files/read" and req.method == "GET":
                self._file_read(req, writer)
                return
            if path == "/api/files/download" and req.method == "GET":
                self._file_download(req, writer)
                return
            if path == "/api/files/write" and req.method == "POST":
                self._file_write(req, writer)
                return
            if path == "/api/files/upload" and req.method == "POST":
                self._file_upload(req, writer)
                return
            if path == "/api/files/mkdir" and req.method == "POST":
                self._file_mkdir(req, writer)
                return
            if path == "/api/files/rename" and req.method == "POST":
                self._file_rename(req, writer)
                return
            if path == "/api/files/delete" and req.method == "POST":
                self._file_delete(req, writer)
                return
            if path == "/api/discard" and req.method == "POST":
                self._discard(writer)
                return
            if path == "/api/save-skill" and req.method == "POST":
                self._save_skill(writer)
                return
            if path == "/api/command" and req.method == "POST":
                self._command(req, writer)
                return
            if path == "/api/wifi/connect" and req.method == "POST":
                self._wifi(req, writer)
                return
            if path == "/api/test" and req.method == "POST":
                # A model API test can take as long as a normal request.
                self._detach_json(writer, lambda: self._test(req, writer))
                return
            if path == "/api/factory-reset" and req.method == "POST":
                self._detach_json(
                    writer, lambda: self._factory_reset(req, writer))
                return
            raise _error("Not found", 404, "invalid")
        except WebAuthError as exc:
            raise WebError(str(exc), exc.status, exc.code,
                           getattr(exc, "retry_after", None))

    def _login(self, req, writer):
        body = self._json(req)
        password = body.get("password", "")
        if not isinstance(password, str):
            raise _error("Password must be text", 400, "invalid")
        lock = getattr(self.auth, "login_lock", None)
        if lock is not None and not lock.acquire(False):
            raise _error(
                "A login attempt is already in progress", 429, "rate_limited")

        def run():
            try:
                token = self.auth.login(password, req.peer_ip)
                status = self._status()
                writer.send_json(200, {
                    "ok": True, "setup_required": False,
                    "mode": status.get("mode", "off"),
                    "ip": status.get("sta_ip", ""),
                    "version": __version__,
                }, extra=[("Set-Cookie", self._cookie(token))])
            finally:
                if lock is not None:
                    try:
                        lock.release()
                    except Exception:
                        pass

        started = self._detach_json(writer, run)
        # _detach() returns False only when the worker could not be started;
        # in that case run() never executed and still owns the lock.
        if started is False and lock is not None:
            try:
                lock.release()
            except Exception:
                pass

    def _setup(self, req, writer):
        if self.auth.configured():
            raise _error("Setup is already complete", 409, "invalid")
        if not self._is_ap_peer(req):
            raise _error("Connect to the setup AP first", 403, "invalid")
        body = self._json(req)
        password = body.get("password", "")
        confirm = body.get("confirm", "")
        if not isinstance(password, str):
            raise _error("Password must be text", 400, "invalid")
        if password != confirm:
            raise _error("Passwords do not match", 400, "invalid")
        ssid = str(body.get("wifi_ssid", "") or "").strip()
        wifi_password = str(body.get("wifi_password", "") or "")
        provider = normalize_api_provider(body.get("api_provider", "openai"), "")
        if not provider:
            raise _error("API provider must be openai or anthropic", 400, "invalid")
        base_url = str(body.get("base_url", "") or "").strip()
        if not base_url:
            base_url = default_base_url(provider)
        model = str(body.get("model", "") or "").strip()
        api_key = str(body.get("api_key", "") or "")
        if len(ssid) > 32:
            raise _error("Wi-Fi SSID is too long", 400, "invalid")
        if len(wifi_password) > 63:
            raise _error("Wi-Fi password is too long", 400, "invalid")
        if base_url and not (
                base_url.startswith("http://") or base_url.startswith("https://")):
            raise _error("base_url must start with http:// or https://", 400, "invalid")
        self.auth.lock_password()
        try:
            salt, digest = self.auth.password_credentials(password)
            if not self.app.begin_operation("web-setup"):
                raise _error("Device is busy", 409, "busy")
            if self.auth.configured():
                self.app.end_operation()
                raise _error("Setup is already complete", 409, "invalid")
            values = dict(self.app.config.values)
            secrets = dict(self.app.config.secrets)
            try:
                try:
                    self.app.config.set_secret("web_password_salt", salt, save=False)
                    self.app.config.set_secret("web_password_hash", digest, save=False)
                    if ssid:
                        self.app.config.set_secret("wifi_ssid", ssid, save=False)
                        self.app.config.set_secret("wifi_password", wifi_password, save=False)
                    self.app.config.set("api_provider", provider, save=False)
                    if base_url:
                        self.app.config.set("base_url", base_url.rstrip("/"), save=False)
                    if model:
                        self.app.config.set("model", model, save=False)
                    if api_key:
                        self.app.config.set_secret("api_key", api_key, save=False)
                    self.app.config.save_all()
                    self.app.reload_llm()
                except Exception:
                    self.app.config.values = values
                    self.app.config.secrets = secrets
                    try:
                        # save_all() may already have written one or both files
                        # before a later step (reload_llm) failed; restore disk
                        # as well as RAM so setup is atomic.
                        self.app.config.save_all()
                    except Exception:
                        pass
                    raise
                token = self.auth._password_saved_locked()
                if ssid:
                    self.app.pending_wifi = (ssid, wifi_password)
                status = self._status()
                writer.send_json(200, {
                    "ok": True,
                    "setup_required": False,
                    "wifi_connecting": bool(ssid),
                    "mode": status.get("mode", "off"),
                    "ip": status.get("sta_ip", ""),
                    "version": __version__,
                }, extra=[("Set-Cookie", self._cookie(token))])
            finally:
                self.app.end_operation()
        finally:
            self.auth.unlock_password()

    def _update_config(self, req, writer, token, body=None):
        if body is None:
            body = self._json(req)
        if "wifi_ssid" in body or "wifi_password" in body:
            raise _error("Use /api/wifi/connect for Wi-Fi changes", 400, "invalid")
        busy = bool(getattr(self.app, "turn_active", False))
        if self.app.is_turn_busy() and not busy:
            # Another exclusive operation (compaction, /test, a serial config
            # command, ...) owns the shared HTTP client/session. Do not apply
            # settings live or start a draft under it.
            raise _error("Device is busy", 409, "busy")
        new_password = body.get("web_password")
        if busy and new_password:
            raise _error(
                "The web password can only be changed when the device is idle",
                409, "busy")
        acquired = False
        if not busy:
            if not self.app.begin_operation("web-config"):
                raise _error("Device is busy", 409, "busy")
            acquired = True
        token_out = token
        password_locked = False
        try:
            pending = getattr(self.app, "pending_config", None)
            if busy and pending is not None:
                draft = pending.clone()
            else:
                draft = ConfigDraft.from_config(self.app.config)
            if "api_provider" in body:
                provider = normalize_api_provider(body["api_provider"], "")
                if not provider:
                    raise _error("API provider must be openai or anthropic", 400, "invalid")
                previous = normalize_api_provider(
                    draft.get("api_provider", "openai")
                )
                draft.set("api_provider", provider, save=False)
                if provider != previous:
                    draft.model_changed = True
                    known = (
                        default_base_url("openai"),
                        default_base_url("anthropic"),
                        "https://api.openai.com",
                        "https://api.anthropic.com",
                        "https://api.deepseek.com",
                        "https://api.deepseek.com/v1",
                    )
                    known = tuple(item.rstrip("/") for item in known)
                    current_base = str(
                        draft.get("base_url") or ""
                    ).rstrip("/")
                    if "base_url" not in body and current_base in known:
                        draft.set(
                            "base_url", default_base_url(provider), save=False
                        )
            for key in ("base_url", "model", "ca_file", "ntp_server",
                        "search_bing_url"):
                if key in body:
                    raw_value = body[key]
                    value = str(raw_value if raw_value is not None else "").strip()
                    if key in ("base_url", "search_bing_url") and value and not (
                            value.startswith("http://") or value.startswith("https://")):
                        raise _error("%s must start with http:// or https://" % key)
                    if key == "ntp_server" and not value:
                        raise _error("ntp_server cannot be empty", 400, "invalid")
                    if key == "ca_file":
                        try:
                            value = validate_ca_path(value)
                        except ConfigError:
                            raise _error(
                                "CA path must be an absolute .pem path outside "
                                "/workspace", 400, "invalid")
                    if key in ("base_url", "model", "ca_file"):
                        draft.model_changed = True
                    draft.set(key, value, save=False)
            if "search_provider" in body:
                provider = str(body["search_provider"] or "auto").strip().lower()
                if provider not in SEARCH_PROVIDERS:
                    raise _error(
                        "search_provider must be auto or bing",
                        400, "invalid",
                    )
                draft.set("search_provider", provider, save=False)
            if "tls_verify" in body:
                draft.set(
                    "tls_verify", _boolean(body, "tls_verify"), save=False
                )
                draft.model_changed = True
            if "thinking_level" in body:
                level = normalize_thinking_level(body["thinking_level"])
                if level is None:
                    raise _error("Invalid thinking level", 400, "invalid")
                draft.set("thinking_level", level, save=False)
            if "show_thinking" in body:
                draft.set(
                    "show_thinking", _boolean(body, "show_thinking"), save=False
                )
            for key in ("temperature", "max_tokens"):
                if key in body:
                    try:
                        value = float(body[key]) if key == "temperature" else int(body[key])
                    except (TypeError, ValueError):
                        raise _error("Invalid %s" % key, 400, "invalid")
                    if key == "temperature" and (value < 0 or value > 2):
                        raise _error("Invalid temperature", 400, "invalid")
                    if key == "max_tokens" and (
                            value < 1 or value > 200000):
                        raise _error("Invalid max_tokens", 400, "invalid")
                    draft.set(key, value, save=False)
            if "context_tokens" in body or "auto_compact_tokens" in body:
                try:
                    context_limit = int(body.get(
                        "context_tokens",
                        draft.get("context_tokens", 200000)))
                    compact_limit = int(body.get(
                        "auto_compact_tokens",
                        draft.get("auto_compact_tokens", 150000)))
                except (TypeError, ValueError):
                    raise _error(
                        "Invalid context token setting", 400, "invalid")
                if context_limit < 1024 or context_limit > 2000000:
                    raise _error(
                        "context_tokens must be 1024-2000000",
                        400, "invalid")
                if compact_limit < 1024 or compact_limit >= context_limit:
                    raise _error(
                        "auto_compact_tokens must be at least 1024 and below "
                        "context_tokens", 400, "invalid")
                if "context_tokens" in body:
                    draft.set(
                        "context_tokens", context_limit, save=False)
                if "auto_compact_tokens" in body:
                    draft.set(
                        "auto_compact_tokens", compact_limit, save=False)
            if "auto_compact" in body:
                draft.set(
                    "auto_compact", _boolean(body, "auto_compact"), save=False)
            timeout_fields = (
                ("max_turns", 1, 128),
                ("max_tool_calls", 1, 128),
                ("stream_header_timeout", 1, 3600),
                ("stream_idle_timeout", 1, 3600),
                ("stream_event_idle_timeout", 0, 3600),
                ("stream_first_token_timeout", 0, 3600),
                ("web_history_limit", 1, 200),
                ("web_history_chars", 1024, 262144),
                ("request_timeout", 1, 3600),
                ("api_retries", 0, 10),
                ("api_retry_base_ms", 0, 300000),
                ("api_retry_max_ms", 0, 300000),
                ("api_retry_after_max_ms", 0, 3600000),
                ("api_retry_jitter_pct", 0, 100),
                ("ntp_sync_interval_s", 0, 86400),
                ("timezone_offset_minutes", -720, 840),
            )
            for key, minimum, maximum in timeout_fields:
                if key in body:
                    try:
                        value = int(body[key])
                    except (TypeError, ValueError):
                        raise _error("Invalid %s" % key, 400, "invalid")
                    if value < minimum or value > maximum:
                        raise _error("Invalid %s" % key, 400, "invalid")
                    if (key == "timezone_offset_minutes"
                            and value != draft.get(key, 480)):
                        draft.timezone_changed = True
                    draft.set(key, value, save=False)
            if "native_tools" in body:
                draft.set(
                    "native_tools", _boolean(body, "native_tools"), save=False
                )
                draft.agent_cache_reset = True
            if "prompt_cache" in body:
                draft.set(
                    "prompt_cache", _boolean(body, "prompt_cache"), save=False
                )
            if "search_enabled" in body:
                draft.set(
                    "search_enabled", _boolean(body, "search_enabled"), save=False
                )
            if "http_tool_enabled" in body:
                draft.set(
                    "http_tool_enabled",
                    _boolean(body, "http_tool_enabled"), save=False,
                )
            if "http_tool_allow_http" in body:
                draft.set(
                    "http_tool_allow_http",
                    _boolean(body, "http_tool_allow_http"), save=False,
                )
            if "persist_conversation" in body:
                draft.set(
                    "persist_conversation",
                    _boolean(body, "persist_conversation"), save=False,
                )
            if "background_execution" in body:
                draft.set(
                    "background_execution",
                    _boolean(body, "background_execution"), save=False,
                )
            if "background_max_jobs" in body:
                try:
                    count = int(body["background_max_jobs"])
                except (TypeError, ValueError):
                    raise _error("Invalid background_max_jobs", 400, "invalid")
                if count < 1 or count > 4:
                    raise _error("background_max_jobs must be 1-4",
                                 400, "invalid")
                draft.set(
                    "background_max_jobs", count, save=False)
            if "mcp_enabled" in body:
                enabled = _boolean(body, "mcp_enabled")
                if enabled != bool(draft.get("mcp_enabled", True)):
                    draft.mcp_changed = True
                draft.set("mcp_enabled", enabled, save=False)
            if "web_port" in body:
                try:
                    port = int(body["web_port"])
                except (TypeError, ValueError):
                    raise _error("Invalid web port", 400, "invalid")
                if port < 1 or port > 65535:
                    raise _error("Invalid web port", 400, "invalid")
                draft.set("web_port", port, save=False)
                draft.restart_required = True
            if "web_enabled" in body:
                draft.set(
                    "web_enabled", _boolean(body, "web_enabled"), save=False
                )
                draft.restart_required = True
            if _boolean(body, "api_key_clear", False):
                draft.set_secret("api_key", "", save=False)
                draft.model_changed = True
            elif body.get("api_key"):
                draft.set_secret(
                    "api_key", str(body["api_key"] or ""), save=False)
                draft.model_changed = True
            if "tts_enabled" in body:
                draft.set(
                    "tts_enabled", _boolean(body, "tts_enabled"), save=False)
            if "tts_filter_markdown" in body:
                draft.set(
                    "tts_filter_markdown",
                    _boolean(body, "tts_filter_markdown"), save=False)
            if "tts_normalize_text" in body:
                draft.set(
                    "tts_normalize_text",
                    _boolean(body, "tts_normalize_text"), save=False)
            if "i2s_sd_active_low" in body:
                draft.set(
                    "i2s_sd_active_low",
                    _boolean(body, "i2s_sd_active_low"), save=False)
            if "i2s_gain_mode" in body:
                gain_mode = normalize_i2s_gain_mode(
                    body["i2s_gain_mode"], "")
                if not gain_mode:
                    raise _error(
                        "i2s_gain_mode must be high, float or low",
                        400, "invalid")
                draft.set("i2s_gain_mode", gain_mode, save=False)
            if "tts_url" in body:
                value = str(body["tts_url"] or "").strip()
                if value:
                    try:
                        value = validate_tts_url(value)
                    except ConfigError as exc:
                        raise _error(str(exc), 400, "invalid")
                draft.set("tts_url", value, save=False)
            if "tts_voice_id" in body:
                voice = normalize_tts_voice(body["tts_voice_id"], "")
                if not voice:
                    raise _error(
                        "tts_voice_id must be stella or tide", 400, "invalid")
                draft.set("tts_voice_id", voice, save=False)
            for key, minimum, maximum in (
                    ("tts_timeout_s", 1, 1800),
                    ("tts_max_chars", 1, 10000),
                    ("tts_max_duration_s", 1, 1800),
                    ("tts_volume", 0, 100)):
                if key not in body:
                    continue
                raw = body[key]
                if isinstance(raw, bool):
                    raise _error("Invalid %s" % key, 400, "invalid")
                try:
                    value = int(raw)
                except (TypeError, ValueError, OverflowError):
                    raise _error("Invalid %s" % key, 400, "invalid")
                if value < minimum or value > maximum:
                    raise _error("Invalid %s" % key, 400, "invalid")
                draft.set(key, value, save=False)
            for key in ("i2s_bclk_pin", "i2s_lrc_pin", "i2s_dout_pin",
                        "i2s_gain_pin", "i2s_sd_pin"):
                if key not in body:
                    continue
                try:
                    pin = validate_i2s_pin(body[key], key)
                except ConfigError as exc:
                    raise _error(str(exc), 400, "invalid")
                draft.set(key, pin, save=False)
            try:
                validate_i2s_pins(
                    draft.get("i2s_bclk_pin", -1),
                    draft.get("i2s_lrc_pin", -1),
                    draft.get("i2s_dout_pin", -1),
                    draft.get("i2s_gain_pin", -1),
                    draft.get("i2s_sd_pin", -1),
                    require=False,
                )
            except ConfigError as exc:
                raise _error(str(exc), 400, "invalid")
            if _boolean(body, "tts_api_key_clear", False):
                draft.set_secret("tts_api_key", "", save=False)
            elif body.get("tts_api_key"):
                raw_key = body["tts_api_key"]
                if not isinstance(raw_key, str):
                    raise _error(
                        "tts_api_key must be text", 400, "invalid")
                key = raw_key.strip()
                if len(key) > 512:
                    raise _error("tts_api_key is too long", 400, "invalid")
                draft.set_secret("tts_api_key", key, save=False)
            if draft.get("tts_enabled", False):
                from .speech import SpeechError, require_tts_settings
                try:
                    require_tts_settings(draft)
                except SpeechError as exc:
                    raise _error(
                        "TTS settings incomplete: %s" % exc, 400, "invalid")
            if body.get("ap_password"):
                ap_password = str(body["ap_password"] or "")
                if len(ap_password) < 8 or len(ap_password) > 63:
                    raise _error("AP password must be 8-63 characters", 400, "invalid")
                draft.set_secret("ap_password", ap_password, save=False)
            if new_password:
                if not isinstance(new_password, str):
                    raise _error("New password must be text", 400, "invalid")
                # Hold the credential lock across verification, the config
                # write and session rotation so a concurrent login cannot
                # create a session from the old password.
                self.auth.lock_password()
                password_locked = True
                if not body.get("current_password") or not self.auth.verify(
                        str(body.get("current_password") or "")):
                    raise _error("Current password is incorrect", 401, "auth")
                if new_password != body.get("confirm_password"):
                    raise _error("New passwords do not match", 400, "invalid")
                salt, digest = self.auth.password_credentials(new_password)
                draft.set_secret("web_password_salt", salt, save=False)
                draft.set_secret("web_password_hash", digest, save=False)
            if busy:
                deferred = self.app.stage_config(draft)
            else:
                self.app.apply_config_draft(draft)
                deferred = False
            if new_password:
                token_out = self.auth._password_saved_locked()
            writer.send_json(200, {
                "ok": True, "deferred": bool(deferred),
                "relogin_required": False,
                "restart_required": bool(draft.restart_required),
                "config": self._config_view(
                    getattr(self.app, "pending_config", None)
                    if deferred else self.app.config),
            }, extra=[("Set-Cookie", self._cookie(token_out))])
        finally:
            if acquired:
                self.app.end_operation()
            if password_locked:
                self.auth.unlock_password()

    def _update_ca(self, req, writer):
        body = self._json(req, limit=65536)
        pem = body.get("pem", "")
        if not isinstance(pem, str) or len(pem) > 65536:
            raise _error("CA PEM is too large", 413, "invalid")
        if ("-----BEGIN CERTIFICATE-----" not in pem
                or "-----END CERTIFICATE-----" not in pem):
            raise _error("Invalid PEM certificate", 400, "invalid")
        try:
            ca_file = validate_ca_path(
                self.app.config.get("ca_file", "/ca.pem"))
        except ConfigError:
            raise _error("Unsafe CA path", 400, "invalid")
        if not self.app.begin_operation("web-ca"):
            raise _error("Device is busy", 409, "busy")
        try:
            write_text(ca_file, pem)
            self.app.http.close()
            writer.send_json(200, {"ok": True, "ca_file": ca_file, "chars": len(pem)})
        finally:
            self.app.end_operation()

    def _update_auto(self, req, writer):
        body = self._json(req)
        run = _boolean(body, "auto_run", False)
        feedback = _boolean(body, "auto_feedback", True)
        if run and body.get("confirm") is not True:
            raise _error("Auto mode requires confirm=true", 400, "invalid")
        if not self.app.begin_operation("web-auto"):
            raise _error("Device is busy", 409, "busy")
        old_run = self.app.config.get("auto_run", False)
        old_feedback = self.app.config.get("auto_feedback", True)
        try:
            self.app.config.set("auto_run", run, save=False)
            self.app.config.set("auto_feedback", feedback, save=False)
            try:
                self.app.config.save()
            except Exception:
                self.app.config.set("auto_run", old_run, save=False)
                self.app.config.set("auto_feedback", old_feedback, save=False)
                raise
            writer.send_json(200, {
                "ok": True, "auto_run": run,
                "auto_feedback": feedback,
                "warning": "Auto mode executes generated code with full device permissions."
                if run else "",
            })
        finally:
            self.app.end_operation()

    def _mcp_view(self):
        manager = getattr(self.app, "mcp", None)
        if manager is None:
            return {
                "ok": True, "enabled": False, "loaded": False,
                "servers": [], "tools": 0, "tool_names": [], "errors": {},
            }
        status = manager.status()
        status["ok"] = True
        return status

    def _update_mcp(self, req, writer):
        body = self._json(req, limit=65536)
        servers = body.get("servers")
        if not isinstance(servers, list):
            raise _error("servers must be a list", 400, "invalid")
        if (any(isinstance(item, dict) and item.get("auto") for item in servers)
                and body.get("confirm") is not True):
            raise _error("MCP auto mode requires confirm=true", 400, "invalid")
        store = getattr(self.app, "mcp_store", None)
        manager = getattr(self.app, "mcp", None)
        if store is None or manager is None:
            raise _error("MCP is unavailable", 503, "internal")
        if not self.app.begin_operation("web-mcp"):
            raise _error("Device is busy", 409, "busy")
        try:
            validated = store.merge(servers)
            manager.reload()
            writer.send_json(200, {
                "ok": True,
                "servers": store.public(validated),
                "refresh_required": True,
            })
        except Exception as exc:
            raise _error(str(exc), 400, "invalid")
        finally:
            self.app.end_operation()

    def _refresh_mcp(self, writer):
        manager = getattr(self.app, "mcp", None)
        if manager is None:
            raise _error("MCP is unavailable", 503, "internal")
        if not self.app.begin_operation("web-mcp-refresh"):
            raise _error("Device is busy", 409, "busy")
        try:
            status = manager.refresh()
            status["ok"] = True
            writer.send_json(200, status)
        except Exception as exc:
            raise _error("MCP refresh failed: %s" % exc, 500, "internal")
        finally:
            self.app.end_operation()

    def _factory_reset(self, req, writer):
        body = self._json(req)
        if body.get("confirm") is not True:
            raise _error("Factory reset requires confirm=true", 400, "invalid")
        password = body.get("password", "")
        if not isinstance(password, str) or not password:
            raise _error("Current password is required", 400, "invalid")
        self.auth.lock_password()
        try:
            valid = self.auth.verify(password)
        finally:
            self.auth.unlock_password()
        if not valid:
            raise _error("Current password is incorrect", 401, "auth")
        if self.app.background_active():
            raise _error(
                "Stop background jobs before factory reset", 409, "background")
        if not self.app.begin_operation("web-factory-reset"):
            raise _error("Device is busy", 409, "busy")
        try:
            deleted = self.app.run_on_main(self.app.factory_reset_data)
            try:
                writer.send_json(200, {
                    "ok": True, "deleted": deleted, "reboot": True,
                    "message": "User data deleted; the device is rebooting.",
                })
            finally:
                self.app.request_reboot()
        finally:
            self.app.end_operation()

    def _discard(self, writer):
        if not self.app.begin_operation("web-discard"):
            raise _error("Device is busy", 409, "busy")
        try:
            agent = self.app.agent
            had = agent.has_pending()
            had_background = False
            if not had and not self.app.background_active():
                try:
                    had_background = self.app.discard_background(record=True)
                except Exception:
                    # Multiple finished jobs require an explicit id; the
                    # dedicated background cards handle that path.
                    had_background = False
            agent.discard()
            writer.send_json(200, {
                "ok": True, "had_pending": had,
                "had_background": bool(had_background),
            })
        finally:
            self.app.end_operation()

    def _save_skill(self, writer):
        if not self.app.begin_operation("web-save-skill"):
            raise _error("Device is busy", 409, "busy")
        try:
            metadata = self.app.agent.commit_pending_skill()
            writer.send_json(200, {
                "ok": True, "name": metadata.get("name", ""),
                "chars": metadata.get("chars", 0),
            })
        except Exception as exc:
            raise _error(str(exc), 400, "invalid")
        finally:
            self.app.end_operation()

    def _command_rejection(self, line):
        """Return a reason when a serial command has no safe one-shot web form.

        All non-interactive commands are accepted here, including file writes,
        search/HTTP calls and /run or /workspace run (confirmed by the command
        sink and executed through the main-thread handoff). Commands that need
        readline input or reboot the board must use their dedicated web action
        (or the serial console), because a one-shot web request cannot supply
        a second prompt or survive a reboot.
        """
        parts = line.split()
        if not parts:
            return "Command is empty"
        command = parts[0].lower()
        args = parts[1:]
        known = (
            "/help", "/status", "/history", "/context", "/summary", "/anchor", "/code",
            "/discard", "/undo", "/rewind", "/skills", "/skill-show",
            "/skill-delete", "/thinking", "/auto", "/native", "/search",
            "/test", "/compact", "/clear", "/memory", "/workspace",
            "/mcp", "/http", "/background", "/bg", "/schedule", "/web",
            "/setup", "/wifi", "/model", "/ca", "/repl", "/factory-reset",
            "/run", "/continue",
        )
        if command not in known:
            return "Unknown command. Type /help for the command list."
        if command in ("/setup", "/wifi", "/model", "/ca"):
            return (
                "Use the web settings form for %s; this command needs "
                "interactive input" % command
            )
        if command == "/repl":
            return (
                "Use the serial console for /repl; it restarts the device into "
                "maintenance mode"
            )
        if command == "/factory-reset":
            return (
                "Use the web factory-reset form; it requires the admin password"
            )
        if command == "/web" and args:
            return "Use the web settings form to reset the admin password"
        return ""

    def _command_allowed(self, line):
        return not self._command_rejection(line)

    @staticmethod
    def _command_needs_confirmation(line):
        parts = line.split()
        if not parts:
            return False
        command = parts[0].lower()
        args = [part.lower() for part in parts[1:]]
        if command == "/auto":
            return (
                (len(args) == 1 and args[0] == "on")
                or (len(args) == 2 and args[0] == "run" and args[1] == "on")
            )
        if command == "/mcp" and len(args) >= 3:
            return args[0] == "auto" and args[2] == "on"
        return False

    @staticmethod
    def _command_operation_source(line):
        parts = line.split()
        command = parts[0].lower() if parts else ""
        args = [part.lower() for part in parts[1:]]
        if command == "/run":
            return "web-run"
        if command == "/continue":
            return "web-continue"
        if command == "/compact":
            # Compaction only summarizes the oldest messages and is safe while
            # a background job runs; rewind/clear are guarded separately.
            return "web-compact"
        if command == "/workspace" and args and args[0] == "run":
            return "web-run"
        return "web-command"

    @staticmethod
    def _command_is_long(line):
        """True for commands that may block the HTTP accept thread.

        Model turns, generated-code runs, network tests/fetches and MCP
        refreshes must run on a detached worker; status/stop keep being served
        by the accept loop. Short local commands stay synchronous.
        """
        parts = line.split()
        command = parts[0].lower() if parts else ""
        args = [part.lower() for part in parts[1:]]
        if command in ("/test", "/search", "/http", "/run", "/continue",
                       "/undo", "/rewind"):
            return True
        if command == "/workspace" and args and args[0] == "run":
            return True
        if command == "/mcp":
            return bool(args) and args[0] not in ("list", "status")
        return False

    @staticmethod
    def _command_is_turn(line):
        """True for commands that own a conversation/code-execution turn."""
        parts = line.split()
        command = parts[0].lower() if parts else ""
        args = [part.lower() for part in parts[1:]]
        if command in ("/run", "/continue"):
            return True
        return command == "/workspace" and bool(args) and args[0] == "run"

    def _command(self, req, writer):
        body = self._json(req)
        line = str(body.get("line") or "").strip()
        confirm = _boolean(body, "confirm", False)
        if not line.startswith("/"):
            raise _error("Command must start with /", 400, "invalid")
        if len(line) > int(self.app.config.get("web_command_limit", 4096)):
            raise _error("Command is too long", 413, "invalid")
        parts = line.split()
        if parts and parts[0].lower() == "/compact" and len(parts) > 1:
            raise _error("Usage: /compact", 400, "invalid")
        rejection = self._command_rejection(line)
        if rejection:
            raise _error(rejection, 400, "invalid")
        if self._command_needs_confirmation(line) and not confirm:
            raise _error(
                "This command changes a risky setting; confirm it in the web UI",
                400, "confirm")
        if line.strip().lower() == "/compact":
            # Compaction performs one or more model requests and can take
            # tens of seconds. Detach it so status/settings reads keep being
            # served; the worker still hands the actual work to the serial
            # main thread, which owns the shared HTTP client and watchdog.
            self._detach(
                writer,
                lambda: self._compact_worker(
                    line, writer, confirm,
                    int(self.app.config.get("web_output_limit", 16384))))
            return
        if self._command_is_long(line):
            # /continue, /run, /test, /search, /http and workspace/MCP
            # operations can block for seconds to minutes. Keep the accept
            # loop free so /api/stop and status polling remain reachable.
            self._detach(
                writer,
                lambda: self._command_worker(
                    line, writer, confirm,
                    int(self.app.config.get("web_output_limit", 16384))))
            return
        sink = CommandCaptureSink(
            int(self.app.config.get("web_output_limit", 16384)),
            confirmed=confirm,
        )
        exclusive = self.app.is_exclusive_command(line)
        acquired = False
        if exclusive:
            acquired = self.app.begin_operation(
                self._command_operation_source(line))
            if not acquired:
                raise _error("Device is busy", 409, "busy")
        self.app.ui.bind(sink)
        try:
            self.app.command(line)
        except WebCommandConfirm as exc:
            writer.send_json(400, {"ok": False, "error": str(exc),
                                   "code": "confirm",
                                   "output": sink.getvalue()})
            return
        except WebCommandInteractive as exc:
            writer.send_json(400, {"ok": False, "error": str(exc),
                                   "code": "interactive",
                                   "output": sink.getvalue()})
            return
        except Exception as exc:
            writer.send_json(200, {"ok": False, "error": str(exc),
                                   "output": sink.getvalue()})
            return
        finally:
            self.app.ui.unbind()
            if acquired:
                self.app.end_operation()
        writer.send_json(200, {"ok": True, "output": sink.getvalue(),
                               "truncated": sink.closed})

    def _compact_worker(self, line, writer, confirm, output_limit):
        sink = CommandCaptureSink(output_limit, confirmed=confirm)
        acquired = False
        try:
            if not self.app.begin_operation("web-compact"):
                self._send_turn_error(
                    writer, WebError("Device is busy", 409, "busy"))
                return
            acquired = True
            self.app.ui.bind(sink)
            try:
                try:
                    # The main thread owns the shared HTTP client/session and
                    # keeps the watchdog fed during the summary requests.
                    self.app.run_on_main(
                        lambda: self.app.command(line), sink=sink)
                except WebCommandConfirm as exc:
                    writer.send_json(400, {
                        "ok": False, "error": str(exc), "code": "confirm",
                        "output": sink.getvalue()})
                    return
                except WebCommandInteractive as exc:
                    writer.send_json(400, {
                        "ok": False, "error": str(exc), "code": "interactive",
                        "output": sink.getvalue()})
                    return
                except Exception as exc:
                    writer.send_json(200, {
                        "ok": False, "error": str(exc),
                        "output": sink.getvalue()})
                    return
                writer.send_json(200, {
                    "ok": True, "output": sink.getvalue(),
                    "truncated": sink.closed})
            finally:
                self.app.ui.unbind()
        except BaseException as exc:
            self._send_turn_error(writer, exc)
        finally:
            if acquired:
                self.app.end_operation()

    def _command_worker(self, line, writer, confirm, output_limit):
        """Run a long /api/command outside the HTTP accept thread."""
        sink = CommandCaptureSink(output_limit, confirmed=confirm)
        acquired = False
        try:
            source = self._command_operation_source(line)
            if not self.app.begin_operation(
                    source, turn=self._command_is_turn(line)):
                self._send_turn_error(
                    writer, WebError("Device is busy", 409, "busy"))
                return
            acquired = True
            self.app.ui.bind(sink)
            try:
                try:
                    self.app.command(line)
                except WebCommandConfirm as exc:
                    writer.send_json(400, {
                        "ok": False, "error": str(exc), "code": "confirm",
                        "output": sink.getvalue()})
                    return
                except WebCommandInteractive as exc:
                    writer.send_json(400, {
                        "ok": False, "error": str(exc), "code": "interactive",
                        "output": sink.getvalue()})
                    return
                except Exception as exc:
                    writer.send_json(200, {
                        "ok": False, "error": str(exc),
                        "output": sink.getvalue()})
                    return
                writer.send_json(200, {
                    "ok": True, "output": sink.getvalue(),
                    "truncated": sink.closed})
            finally:
                self.app.ui.unbind()
        except BaseException as exc:
            self._send_turn_error(writer, exc)
        finally:
            if acquired:
                self.app.end_operation()

    def _detach_json(self, writer, work):
        """Detach a JSON handler and convert WebError to a JSON response."""
        def run():
            try:
                work()
            except WebAuthError as exc:
                self._send_turn_error(writer, exc)
            except WebError as exc:
                self._send_turn_error(writer, exc)
            except BaseException as exc:
                self._send_turn_error(
                    writer, WebError(str(exc), 500, "internal"))
        return self._detach(writer, run)

    def _wifi(self, req, writer):
        body = self._json(req)
        ssid = str(body.get("ssid", "") or "").strip()
        if not ssid:
            raise _error("Wi-Fi SSID cannot be empty", 400, "invalid")
        if len(ssid) > 32:
            raise _error("Wi-Fi SSID is too long", 400, "invalid")
        password = str(body.get("password", "") or "")
        clear_password = _boolean(body, "clear_password", False)
        if password == "-" or clear_password:
            password = ""
        elif not password:
            if self.app.config.secret("wifi_ssid") == ssid:
                password = self.app.config.secret("wifi_password")
            else:
                password = ""
        if len(password) > 64:
            raise _error("Wi-Fi password is too long", 400, "invalid")
        if not self.app.begin_operation("web-wifi"):
            raise _error("Device is busy", 409, "busy")
        try:
            try:
                self.app.start_setup_ap()
            except Exception as exc:
                raise _error("Could not start recovery AP: %s" % exc, 503, "internal")
            self.app.config.set_secret("wifi_ssid", ssid, save=False)
            self.app.config.set_secret("wifi_password", password, save=False)
            self.app.config.save_secrets()
            self.app.http.close()
            self.app.pending_wifi = (ssid, password)
            status = self._status()
            writer.send_json(200, {
                "ok": True, "connecting": True,
                "ap_ssid": status.get("ap_ssid", ""),
                "ap_ip": status.get("ap_ip", ""),
            })
        finally:
            self.app.end_operation()

    def _test(self, req, writer):
        body = self._json(req)
        kind = body.get("kind", "wifi")
        if kind not in ("wifi", "api"):
            raise _error("Invalid test kind", 400, "invalid")
        if not self.app.begin_operation("web-test"):
            raise _error("Device is busy", 409, "busy")
        try:
            try:
                if kind == "wifi":
                    self.app.prepare_network()
                    result = {"ok": True}
                else:
                    self.app.prepare_cloud()
                    messages = [{"role": "user", "content": "Reply with OK only."}]
                    if self.app.config.get("stream", True):
                        response = self.app.agent._retry_api_call(
                            "Test API request",
                            lambda: self.app.llm.complete_stream(messages),
                        )
                    else:
                        response = self.app.agent._retry_api_call(
                            "Test API request",
                            lambda: self.app.llm.complete(messages),
                        )
                    result = {
                        "ok": True, "chars": len(response or ""),
                        "streamed": bool(getattr(self.app.llm, "last_streamed", False)),
                    }
            except Exception as exc:
                raise _error("Test failed: %s" % exc, 503, "internal")
            writer.send_json(200, result)
        finally:
            self.app.end_operation()

    def _rewind(self, req, writer):
        body = self._json(req)
        agent = self.app.agent
        if self.app.background_active():
            job = self.app.background_view()
            raise _error(
                "Background job #%s is still running; stop and discard it "
                "before rewinding" % job.get("id", "?"),
                409, "background")
        ready = self.app.background_ready_jobs()
        if ready and body.get("confirm_background") is not True:
            ids = ", ".join("#%s" % job.get("id", "?") for job in ready)
            raise _error(
                "Rewind will discard finished background result(s) %s; "
                "confirm to continue" % ids,
                409, "background_confirm")
        if not self.app.begin_operation("web-rewind"):
            raise _error("Device is busy", 409, "busy")
        try:
            # A job may have finished between the check above and acquiring
            # the operation. Re-check so a ready result is never discarded
            # without the explicit confirmation.
            ready = self.app.background_ready_jobs()
            if ready and body.get("confirm_background") is not True:
                ids = ", ".join("#%s" % job.get("id", "?") for job in ready)
                raise _error(
                    "Rewind will discard finished background result(s) %s; "
                    "confirm to continue" % ids,
                    409, "background_confirm")
            try:
                if "index" in body:
                    index = body["index"]
                    if (not isinstance(index, int)
                            or isinstance(index, bool)):
                        raise _error(
                            "index must be an integer", 400, "invalid")
                    removed = self._rewind_on_main(agent, index)
                else:
                    count = body.get("count", 1)
                    if (not isinstance(count, int)
                            or isinstance(count, bool) or count < 1):
                        raise _error(
                            "count must be a positive integer",
                            400, "invalid")
                    index = agent.find_user_index(count)
                    removed = self._rewind_on_main(agent, index)
                # Discard ready results only after the context actually
                # shrank. A rejected index or rewind_to() error must not
                # destroy those results while leaving history unchanged.
                self.app.discard_all_backgrounds(record=False)
            except AgentError as exc:
                raise _error(str(exc), 409, "rewind")
            writer.send_json(200, {
                "ok": True, "index": index, "removed": removed,
                "remaining": len(agent.history),
            })
        finally:
            self.app.end_operation()

    def _rewind_on_main(self, agent, index):
        """Persist the rewind on the main thread.

        The base snapshot rewrite can take tens of seconds at the upper
        conversation size. Running it on the detached rewind worker would
        make ConversationStore's per-chunk feed a no-op; the serial main
        thread is the only thread allowed to feed the watchdog and owns the
        feed callback used by the JSON writer.
        """
        runner = getattr(self.app, "run_on_main", None)
        rewind = lambda: agent.rewind_to(index)
        if runner is None:
            return rewind()
        return runner(rewind)

    def _stop_turn(self, req, writer):
        """Ask a main-thread turn (serial/AUTO/schedule) to stop.

        The browser's own /api/chat stream is stopped by aborting its request;
        this endpoint covers turns the page is only observing, so the chat
        stop button also works after a refresh or during an AUTO continuation.
        """
        requested = self.app.request_turn_stop()
        writer.send_json(200, {
            "ok": True,
            "stop_requested": bool(requested),
            "busy_source": self.app.busy_source,
            "message": (
                "Stop requested; the device applies it at the next network "
                "checkpoint."
                if requested else "No stoppable agent turn is running."
            ),
        })

    def _stop_background(self, req, writer):
        body = self._json(req)
        job_id = body.get("id")
        discard = _boolean(body, "discard", False)
        if not self.app.background_active():
            writer.send_json(200, {
                "ok": True, "stop_requested": False, "count": 0,
                "message": "No background execution is running.",
            })
            return
        if job_id is not None:
            job = self.app.background_get(job_id)
            if job is None:
                raise _error("No background job #%s" % job_id,
                             404, "background")
            if job.get("phase") not in ("queued", "running"):
                writer.send_json(200, {
                    "ok": True, "stop_requested": False, "count": 0,
                    "message": "Background job #%s already finished." % job_id,
                })
                return
        requested = self.app.stop_background(
            "requested from web", job_id=job_id, discard=discard)
        writer.send_json(200, {
            "ok": True, "stop_requested": bool(requested),
            "discard": bool(discard),
            "count": int(requested or 0),
            "message": (
                "Stop%s requested; it is applied at the next cooperative "
                "checkpoint.%s" % (
                    " and discard" if discard else "",
                    " The result will be dropped." if discard else "")
                if requested else "Could not request a stop."),
        })

    def _schedules_view(self, req, writer):
        if getattr(self.app, "schedule_full_views", None) is None:
            raise _error("Scheduled tasks are unavailable", 503, "internal")
        raw_id = req.query.get("id")
        if raw_id is not None and raw_id != "":
            try:
                task_id = int(raw_id)
            except (TypeError, ValueError):
                raise _error("id must be an integer", 400, "invalid")
            view = self.app.schedule_view(task_id, full=True)
            if view is None:
                raise _error("No scheduled task #%s" % task_id,
                             404, "schedule")
            writer.send_json(200, {"ok": True, "tasks": [view]})
            return
        try:
            max_tasks = int(self.app.config.get("schedule_max_tasks", 8))
        except (TypeError, ValueError):
            max_tasks = 8
        try:
            min_interval = int(
                self.app.config.get("schedule_min_interval_s", 30))
        except (TypeError, ValueError):
            min_interval = 30
        writer.send_json(200, {
            "ok": True,
            "tasks": self.app.schedule_full_views(),
            "max_tasks": max_tasks,
            "min_interval_s": min_interval,
            "auto_run": bool(self.app.config.get("auto_run", False)),
        })

    def _update_schedules(self, req, writer):
        body = self._json(req)
        action = str(body.get("action", "create") or "create").lower()
        raw_id = body.get("id")
        task_id = None
        if raw_id is not None and raw_id != "":
            try:
                task_id = int(raw_id)
            except (TypeError, ValueError):
                raise _error("id must be an integer", 400, "invalid")
        if action not in (
                "create", "update", "delete", "enable", "disable", "run"):
            raise _error(
                "action must be create, update, delete, enable, disable or run",
                400, "invalid")
        if action != "create" and task_id is None:
            raise _error("id is required for action=%s" % action,
                         400, "invalid")
        fields = {}
        for key in ("name", "type", "prompt", "source", "when",
                    "delay_s", "at", "every_s", "timeout", "enabled"):
            if key in body:
                fields[key] = body[key]
        task_type = str(fields.get("type", "") or "").strip().lower()
        target_type = task_type
        if action == "update" and not target_type:
            existing = self.app.schedule_view(task_id)
            target_type = (
                existing.get("type", "prompt") if existing is not None
                else "prompt")
        wants_code = (
            target_type == "code"
            and (action == "create"
                 or "source" in fields
                 or any(key in fields for key in (
                     "when", "delay_s", "at", "every_s", "timeout")))
        )
        if (action in ("create", "update") and wants_code
                and not _boolean(body, "confirm", False)):
            raise _error(
                "Scheduled code runs with full device permissions; confirm it "
                "in the web UI", 400, "confirm")
        try:
            if action == "create":
                task = self.app.create_schedule(fields)
                message = "Scheduled task #%s created." % task.get("id", "?")
            elif action == "update":
                task = self.app.update_schedule(task_id, fields)
                message = "Scheduled task #%s updated." % task.get("id", "?")
            elif action == "delete":
                task = self.app.delete_schedule(task_id)
                message = "Scheduled task #%s deleted." % task.get("id", "?")
            elif action in ("enable", "disable"):
                task = self.app.set_schedule_enabled(
                    task_id, action == "enable")
                message = "Scheduled task #%s %s." % (
                    task.get("id", "?"),
                    "enabled" if action == "enable" else "disabled")
            else:
                task = self.app.request_schedule_run(task_id)
                message = (
                    "Scheduled task #%s queued; it runs when the device is "
                    "idle." % task.get("id", "?"))
        except Exception as exc:
            raise _error(str(exc), 400, "schedule")
        response = {
            "ok": True,
            "message": message,
            "tasks": (
                self.app.schedule_views()
                if getattr(self.app, "schedule_views", None) is not None
                else []
            ),
        }
        if action != "delete" and self.app.schedule_view(
                task.get("id"), full=True) is not None:
            response["task"] = self.app.schedule_view(
                task.get("id"), full=True)
        writer.send_json(200, response)

    def _skills_view(self, req, writer):
        store = getattr(self.app, "skills", None)
        if store is None:
            raise _error("Skills are unavailable", 503, "internal")
        name = req.query.get("name")
        if name:
            try:
                bundle = store.read_bundle(
                    name, limit=int(self.app.config.get(
                        "skill_char_limit", 16384)))
            except Exception as exc:
                raise _error(str(exc), 404, "skills")
            bundle["ok"] = True
            writer.send_json(200, bundle)
            return
        try:
            limit = int(self.app.config.get("skill_list_limit", 50))
        except (TypeError, ValueError):
            limit = 50
        writer.send_json(200, {
            "ok": True,
            "skills": store.list(limit=limit),
            "limit": limit,
        })

    @staticmethod
    def _file_path(raw, allow_root=False):
        if raw is None:
            raw = ""
        if not isinstance(raw, str):
            raise _error("path must be text", 400, "invalid")
        raw = raw.strip()
        if not raw:
            raw = "/"
        if not raw.startswith("/"):
            raw = "/" + raw
        parts = []
        for part in raw.split("/"):
            if part in ("", "."):
                continue
            if part == ".." or "\\" in part:
                raise _error(
                    "File path may not traverse outside the device VFS",
                    400, "invalid")
            if len(part) > 64:
                raise _error("File path component is too long",
                             400, "invalid")
            for char in part:
                code = ord(char)
                if code < 32 or code == 127:
                    raise _error(
                        "File path contains a control character",
                        400, "invalid")
            parts.append(part)
        path = "/" + "/".join(parts)
        if path == "/" and not allow_root:
            raise _error("The VFS root is a directory", 400, "invalid")
        return path

    @staticmethod
    def _file_name(raw):
        if not isinstance(raw, str):
            raise _error("name must be text", 400, "invalid")
        name = raw.strip()
        if not name or name in (".", "..") or "/" in name or "\\" in name:
            raise _error("Invalid file name", 400, "invalid")
        if len(name) > 64:
            raise _error("File name is too long", 400, "invalid")
        for char in name:
            code = ord(char)
            if code < 32 or code == 127:
                raise _error("File name contains a control character",
                             400, "invalid")
        return name

    def _file_os_path(self, path):
        """Map a device VFS path to the host path used by unit tests.

        On the device Config.root is "/", so the mapping is a no-op. Host
        tests use a temporary root; without this mapping the file manager
        would read the developer's real filesystem.
        """
        root = getattr(self.app.config, "root", "/") or "/"
        if root in ("", "/"):
            return path
        return root.rstrip("/") + path

    def _file_exists(self, path):
        try:
            os.stat(self._file_os_path(path))
            return True
        except OSError:
            return False

    def _file_is_dir(self, path):
        try:
            os.listdir(self._file_os_path(path))
            return True
        except OSError:
            return False

    @staticmethod
    def _file_secret(path):
        # FAT/FATFS lookups are case-insensitive, so compare the normalized
        # path in lower case as well. Match root-level names and their
        # suffixes (for example secrets.json.tmp), because an interrupted
        # atomic write must not expose the same secrets through a temp file.
        lowered = path.lower()
        if not lowered.startswith("/"):
            return False
        name = lowered[1:]
        if "/" in name:
            return False
        for sensitive in FILE_SENSITIVE_NAMES:
            if name == sensitive or name.startswith(sensitive + "."):
                return True
        return False

    @staticmethod
    def _file_protected_container(path):
        return path.lower() in ("/workspace", "/workspace/tmp")

    @staticmethod
    def _file_mutable(path):
        path = path.lower()
        if path in ("/workspace", "/workspace/tmp"):
            return False
        return path.startswith("/workspace/")

    @staticmethod
    def _file_edit_limit():
        # The browser textarea and one JSON response are bounded by RAM, not
        # by a workspace storage quota.
        return FILE_MAX_BYTES

    def _file_entry(self, path, name):
        try:
            size = os.stat(self._file_os_path(path))[6]
        except OSError:
            return None
        is_dir = self._file_is_dir(path)
        if is_dir:
            size = 0
        mutable = self._file_mutable(path)
        return {
            "name": name,
            "path": path,
            "kind": "dir" if is_dir else "file",
            "size": size,
            "writable": mutable,
            "editable": bool(
                mutable and not is_dir and size <= FILE_MAX_BYTES),
            "sensitive": self._file_secret(path),
            # /workspace and /workspace/tmp are containers rather than system
            # files; they cannot be renamed or deleted, but should not be
            # labelled as firmware/system content.
            "protected": bool(
                not mutable
                and not self._file_protected_container(path)),
        }

    def _file_state(self, path):
        try:
            size = os.stat(self._file_os_path(path))[6]
        except OSError:
            raise _error("File not found: %s" % path, 404, "files")
        is_dir = self._file_is_dir(path)
        return {
            "path": path,
            "kind": "dir" if is_dir else "file",
            "size": 0 if is_dir else size,
            "writable": self._file_mutable(path),
            "sensitive": self._file_secret(path),
        }

    def _files_view(self, raw_path):
        path = self._file_path(raw_path, allow_root=True)
        if not self._file_is_dir(path):
            raise _error("Not a directory: %s" % path, 400, "files")
        try:
            names = os.listdir(self._file_os_path(path))
        except OSError:
            raise _error("Cannot list %s" % path, 404, "files")
        entries = []
        for name in names[:FILE_LIST_LIMIT]:
            child = ("/" + name) if path == "/" else (path + "/" + name)
            entry = self._file_entry(child, name)
            if entry is not None:
                entries.append(entry)
        entries.sort(key=lambda item: (
            0 if item["kind"] == "dir" else 1, item["name"]))
        parent = ""
        if path != "/":
            parent = path.rsplit("/", 1)[0] or "/"
        return {
            "ok": True,
            "path": path,
            "parent": parent,
            "entries": entries,
            "writable": bool(
                path == "/workspace" or path.startswith("/workspace/")),
            "truncated": len(names) > FILE_LIST_LIMIT,
        }

    def _read_file_text(self, path):
        try:
            data = read_text(self._file_os_path(path))
        except OSError:
            raise _error("File not found: %s" % path, 404, "files")
        except (UnicodeError, ValueError):
            raise _error("File is not UTF-8 text: %s" % path,
                         400, "files")
        if "\x00" in data:
            raise _error("Binary files cannot be edited: %s" % path,
                         400, "files")
        return data

    def _file_read(self, req, writer):
        path = self._file_path(req.query.get("path", ""))
        if self._file_secret(path):
            raise _error("Sensitive files cannot be read here",
                         403, "files")
        state = self._file_state(path)
        if state["kind"] == "dir":
            raise _error("Cannot read a directory", 400, "files")
        limit = self._file_edit_limit()
        if state["size"] > limit:
            # Check the stat size before read_text(); otherwise a large
            # conversation snapshot or workspace file is allocated in full
            # only to be cut to the editor limit.
            raise _error("File is too large to edit", 413, "files")
        text = self._read_file_text(path)
        truncated = len(text) > limit
        writer.send_json(200, {
            "ok": True,
            "path": path,
            "text": text[:limit],
            "chars": len(text),
            "limit": limit,
            "truncated": truncated,
            "writable": state["writable"],
            "editable": bool(
                state["writable"] and not truncated),
        })

    def _file_download(self, req, writer):
        path = self._file_path(req.query.get("path", ""))
        if self._file_secret(path):
            raise _error("Sensitive files cannot be downloaded",
                         403, "files")
        state = self._file_state(path)
        if state["kind"] == "dir":
            raise _error("Cannot download a directory", 400, "files")
        if state["size"] > FILE_MAX_BYTES:
            raise _error("File is too large to download", 413, "files")
        try:
            with open(self._file_os_path(path), "rb") as handle:
                data = handle.read()
        except OSError:
            raise _error("File not found: %s" % path, 404, "files")
        name = path.rsplit("/", 1)[-1]
        safe = []
        for char in name:
            code = ord(char)
            safe.append(char if 32 <= code < 127 and char != '"' else "_")
        name = "".join(safe)
        writer.send_response(
            200, data, "application/octet-stream",
            extra=[("Content-Disposition",
                    'attachment; filename="%s"' % name)])

    def _file_write(self, req, writer):
        body = self._json(req, limit=self.body_limit())
        path = self._file_path(body.get("path", ""))
        if self._file_secret(path):
            raise _error("Sensitive files cannot be written here",
                         403, "files")
        if not self._file_mutable(path):
            raise _error("Only files under /workspace can be modified",
                         403, "files")
        content = body.get("content")
        if not isinstance(content, str):
            raise _error("content must be text", 400, "invalid")
        if "\x00" in content:
            raise _error("Binary content is not supported", 400, "invalid")
        try:
            result = self.app.workspace.write(path, content)
        except Exception as exc:
            raise _error(str(exc), 400, "files")
        writer.send_json(200, {
            "ok": True, "path": result["path"],
            "chars": result["chars"],
        })

    def _file_upload(self, req, writer):
        body = self._json(req, limit=self.body_limit())
        path = self._file_path(body.get("path", ""))
        if self._file_secret(path):
            raise _error("Sensitive files cannot be written here",
                         403, "files")
        if not self._file_mutable(path):
            raise _error("Only files under /workspace can be uploaded",
                         403, "files")
        content = body.get("content")
        if not isinstance(content, str):
            raise _error("content must be text", 400, "invalid")
        if "\x00" in content:
            raise _error("Only UTF-8 text files can be uploaded",
                         400, "files")
        overwrite = _boolean(body, "overwrite", False)
        try:
            result = self.app.workspace.write(
                path, content, overwrite=overwrite)
        except Exception as exc:
            raise _error(str(exc), 400, "files")
        writer.send_json(200, {
            "ok": True, "path": result["path"],
            "chars": result["chars"],
        })

    def _file_mkdir(self, req, writer):
        body = self._json(req)
        path = self._file_path(body.get("path", ""))
        if not path.startswith("/workspace/"):
            raise _error("Only /workspace directories can be created",
                         403, "files")
        if self._file_exists(path):
            raise _error("Path already exists: %s" % path, 409, "files")
        try:
            result = self.app.workspace.mkdir(path)
        except Exception as exc:
            raise _error(str(exc), 400, "files")
        writer.send_json(200, {"ok": True, "path": result["path"]})

    def _file_rename(self, req, writer):
        body = self._json(req)
        path = self._file_path(body.get("path", ""))
        if not self._file_mutable(path):
            raise _error("Only files under /workspace can be renamed",
                         403, "files")
        name = self._file_name(body.get("name", ""))
        parent = path.rsplit("/", 1)[0] or "/"
        new_path = (parent.rstrip("/") + "/" + name) if parent != "/" \
            else "/" + name
        if new_path == path:
            writer.send_json(200, {"ok": True, "path": path})
            return
        if not new_path.startswith("/workspace/"):
            raise _error("Only files under /workspace can be renamed",
                         403, "files")
        try:
            os.stat(self._file_os_path(path))
        except OSError:
            raise _error("File not found: %s" % path, 404, "files")
        try:
            os.stat(self._file_os_path(new_path))
            exists = True
        except OSError:
            exists = False
        if exists:
            raise _error("Path already exists: %s" % new_path,
                         409, "files")
        try:
            os.rename(self._file_os_path(path),
                      self._file_os_path(new_path))
        except OSError as exc:
            raise _error("Rename failed: %s" % exc, 400, "files")
        writer.send_json(200, {"ok": True, "path": new_path})

    def _file_delete(self, req, writer):
        body = self._json(req)
        path = self._file_path(body.get("path", ""))
        if not self._file_mutable(path):
            raise _error("Only files under /workspace can be deleted",
                         403, "files")
        if self._file_is_dir(path):
            actual = self._file_os_path(path)
            try:
                names = os.listdir(actual)
            except OSError:
                raise _error("Directory not found: %s" % path,
                             404, "files")
            if names:
                raise _error("Directory is not empty", 409, "files")
            try:
                os.rmdir(actual)
            except OSError as exc:
                raise _error("Delete failed: %s" % exc, 400, "files")
        else:
            try:
                os.remove(self._file_os_path(path))
            except OSError:
                raise _error("File not found: %s" % path, 404, "files")
        writer.send_json(200, {"ok": True, "path": path})

    def _discard_background(self, req, writer):
        body = self._json(req)
        job_id = body.get("id")
        all_finished = bool(body.get("all"))
        if not self.app.begin_operation("web-background-discard"):
            raise _error("Device is busy", 409, "busy")
        try:
            try:
                if all_finished:
                    count = self.app.discard_all_backgrounds(record=True)
                    writer.send_json(200, {
                        "ok": True, "discarded": count,
                    })
                    return
                discarded = self.app.discard_background(
                    record=True, job_id=job_id)
                writer.send_json(200, {
                    "ok": True, "discarded": bool(discarded),
                })
            except Exception as exc:
                raise _error(str(exc), 409, "background")
        finally:
            self.app.end_operation()

    def _detach(self, writer, work):
        """Run a long turn outside the accept loop.

        The web server thread must return to accept() while a model turn is
        streaming. Ownership of the socket moves to the worker, which closes
        it when the turn ends.
        """
        writer.detached = True
        starter = getattr(self.app, "start_web_turn", None)
        if starter is None:
            try:
                work()
            except BaseException:
                raise
            finally:
                try:
                    writer.close()
                except Exception:
                    pass
            return True
        try:
            starter(work, writer)
            return True
        except Exception as exc:
            writer.detached = False
            self._send_turn_error(
                writer,
                WebError(
                    "The device could not start a turn thread (%s); retry "
                    "when memory is available." % exc,
                    503,
                    "thread",
                ),
            )
            return False

    @staticmethod
    def _send_turn_error(writer, exc):
        if getattr(writer, "headers_sent", False) or getattr(
                writer, "closed", False):
            return
        status = getattr(exc, "status", 503)
        code = getattr(exc, "code", "internal")
        message = str(exc) or "Internal error"
        retry = getattr(exc, "retry_after", None)
        extra = [("Retry-After", str(retry))] if retry else None
        try:
            writer.send_json(status, {
                "ok": False, "error": message, "code": code,
            }, extra=extra)
        except Exception:
            pass

    def _turn_worker(self, writer, sink, source, prepare, body, error_code):
        acquired = False
        started = False
        try:
            if not self.app.begin_operation(source, turn=True):
                self._send_turn_error(
                    writer, WebError("Device is busy", 409, "busy"))
                return
            acquired = True
            try:
                prepare()
            except BaseException as exc:
                self._send_turn_error(writer, exc)
                return
            if not writer.start_stream():
                return
            started = True
            self.app.ui.bind(sink)
            try:
                sink.start()
                if sink.closed:
                    return
                body()
            finally:
                self.app.ui.unbind()
        except LLMStreamCancelled:
            pass
        except BaseException as exc:
            try:
                if started:
                    sink.error(self.app.agent.error_report(exc), error_code)
                else:
                    self._send_turn_error(writer, exc)
            except LLMStreamCancelled:
                pass
            except Exception:
                pass
        finally:
            try:
                sink.stop()
            except Exception:
                pass
            if acquired:
                try:
                    self.app.end_operation()
                except Exception:
                    pass

    def _continue(self, req, writer):
        body = self._json(req)
        agent = self.app.agent
        if agent.has_pending():
            raise _error(
                "Resolve the pending code or skill before continuing the "
                "background task",
                409, "pending",
            )
        if getattr(agent, "pending_question", None) is not None:
            raise _error(
                "Answer or discard the pending question before continuing "
                "the background task",
                409, "pending",
            )
        job_id = body.get("id")
        if job_id is not None:
            job = self.app.background_get(job_id)
        else:
            ready = self.app.background_ready_jobs()
            job = ready[0] if ready else None
        if job is None:
            raise _error("No background result to continue",
                         409, "background")
        if job.get("phase") != "ready":
            raise _error("Background job #%s is not finished (phase=%s)" % (
                job.get("id", "?"), job.get("phase", "?")),
                         409, "background")
        if self.app.is_turn_busy():
            raise _error("Device is busy", 409, "busy")
        sink = WebTurnSink(writer, self.app)
        selected = {"job": job}

        def prepare():
            current = (
                self.app.background_get(job_id) if job_id is not None
                else (self.app.background_ready_jobs() or [None])[0])
            if current is None:
                raise WebError("No background result to continue",
                               409, "background")
            if current.get("phase") != "ready":
                raise WebError(
                    "Background job #%s is not finished (phase=%s)" % (
                        current.get("id", "?"), current.get("phase", "?")),
                    409, "background")
            if agent.has_pending():
                raise WebError(
                    "Resolve the pending code or skill before continuing the "
                    "background task", 409, "pending")
            if getattr(agent, "pending_question", None) is not None:
                raise WebError(
                    "Answer or discard the pending question before continuing "
                    "the background task", 409, "pending")
            selected["job"] = current

        def body():
            try:
                job = self.app.take_background_result(selected["job"].get("id"))
            except Exception as exc:
                sink.error(str(exc), "background")
                return
            result = job.get("result")
            if result is None:
                sink.error("The background result is unavailable",
                           "background")
                return
            auto = bool(job.get("auto"))
            sink.execution(result, auto)
            if job.get("recovered"):
                sink.notice(
                    "Recovered code executed; automatic feedback is skipped.")
                sink.done(agent.pending_kind(), agent.turns)
                return
            if not self.app.config.get("auto_feedback", True):
                sink.notice(
                    "Automatic feedback is disabled; send a message to "
                    "continue the conversation.")
                sink.done(agent.pending_kind(), agent.turns)
                return
            if not agent.can_continue():
                sink.notice(
                    "Maximum automatic feedback turns reached. "
                    "Raise max_turns in settings or use /auto turns N.")
                sink.done(agent.pending_kind(), agent.turns)
                return
            try:
                self.app.prepare_cloud()
            except Exception as exc:
                sink.notice("Automatic feedback skipped: %s" % exc)
                sink.done(agent.pending_kind(), agent.turns)
                return
            sink.feedback(agent.turns + 1)
            try:
                explanation, has_code = agent.continue_feedback()
            except LLMStreamCancelled:
                raise
            except BaseException as exc:
                sink.error(
                    "Automatic feedback failed: %s. Send a new message to continue."
                    % agent.error_report(exc),
                    "model",
                )
                return
            if self._respond(sink, explanation, has_code, auto) is True:
                self._execute_loop(sink, auto)
            sink.done(agent.pending_kind(), agent.turns)

        self._detach(
            writer,
            lambda: self._turn_worker(
                writer, sink, "web-continue", prepare, body, "internal"))

    def _chat(self, req, writer):
        body = self._json(req)
        text = str(body.get("text") or body.get("message") or "").strip()
        agent = self.app.agent
        if not text:
            raise _error("Message is empty", 400, "invalid")
        if len(text) > int(self.app.config.get("input_limit", 2000)):
            raise _error("Message exceeds input_limit", 413, "invalid")
        if agent.has_pending():
            raise _error("Pending item must be run, saved or discarded first",
                         409, "pending")
        if self.app.is_turn_busy():
            raise _error("Device is busy", 409, "busy")
        sink = WebTurnSink(writer, self.app)

        def prepare():
            if agent.has_pending():
                raise WebError(
                    "Pending item must be run, saved or discarded first",
                    409, "pending")
            try:
                self.app.prepare_for_new_turn()
            except Exception as exc:
                raise WebError(str(exc), 409, "background")
            try:
                self.app.prepare_cloud()
            except Exception as exc:
                raise WebError(
                    "Preparation failed: %s" % exc, 503, "internal")

        def body():
            explanation, has_code = agent.ask(text)
            auto = bool(self.app.config.get("auto_run", False))
            if self._respond(sink, explanation, has_code, auto) is True:
                self._execute_loop(sink, auto)
            sink.done(
                agent.pending_kind(), agent.turns,
                getattr(agent, "last_user_index", None))

        self._detach(
            writer,
            lambda: self._turn_worker(
                writer, sink, "web-chat", prepare, body, "model"))

    def _run(self, req, writer):
        body = self._json(req)
        agent = self.app.agent
        if agent.pending_source is None:
            raise _error("No pending code", 409, "invalid")
        background_enabled = bool(
            self.app.config.get("background_execution", True))
        mode = str(body.get("mode", "") or "").lower()
        if not mode:
            mode = "background" if background_enabled else "foreground"
        if mode not in ("background", "foreground"):
            raise _error("mode must be background or foreground",
                         400, "invalid")
        if mode == "background" and not background_enabled:
            raise _error("Background execution is disabled",
                         409, "background")
        note = str(body.get("note", "") or "")[:200]
        if mode == "foreground" and self.app.is_turn_busy():
            raise _error("Device is busy", 409, "busy")
        sink = WebTurnSink(writer, self.app)

        def body():
            if mode == "background":
                try:
                    job = self.app.start_background(
                        auto=False, driver="web", note=note)
                except Exception as exc:
                    sink.error(
                        "Could not start background execution: %s" % exc,
                        "background",
                    )
                    return
                sink.background(job, phase=job.get("phase", "queued"))
            else:
                self._execute_loop(sink, False)
            sink.done(agent.pending_kind(), agent.turns)

        if mode == "background":
            # Starting a detached job returns immediately; no worker thread is
            # needed and the connection can stay on the accept thread.
            if not self.app.begin_operation("web-run"):
                raise _error("Device is busy", 409, "busy")
            if not self._start_stream(writer):
                self.app.end_operation()
                return
            self.app.ui.bind(sink)
            try:
                sink.start()
                body()
            except LLMStreamCancelled:
                pass
            except BaseException as exc:
                try:
                    sink.error(agent.error_report(exc), "internal")
                except LLMStreamCancelled:
                    pass
            finally:
                self.app.ui.unbind()
                self.app.end_operation()
                sink.stop()
                writer.close()
            return

        self._detach(
            writer,
            lambda: self._turn_worker(
                writer, sink, "web-run", lambda: None, body, "internal"))

    def _respond(self, sink, explanation, has_code, auto):
        sink.response(explanation, has_code, bool(self.app.agent.last_streamed))
        agent = self.app.agent
        question = getattr(agent, "pending_question", None)
        if question is not None:
            sink.question(question)
            return False
        if agent.pending_skill is not None:
            sink.skill(agent.pending_skill)
            return False
        if not has_code or agent.pending_source is None:
            return False
        source = agent.pending_source
        safe = auto_source_is_safe(source)
        timeout = agent.pending_timeout
        if timeout is None:
            timeout = self.app.config.get("code_timeout_s", 20)
        if auto and safe:
            # A normal python block is foreground work even in AUTO mode: the
            # prompt tells the model to use __background action=start only when
            # the user explicitly asks for a background job. The one exception
            # is an explicit timeout=0/infinite block, which can only run in
            # the background.
            if timeout == 0:
                if self.app.config.get("background_execution", True):
                    try:
                        job = self.app.start_background(auto=True, driver="web")
                    except Exception as exc:
                        sink.notice(
                            "Background start failed (%s); the code remains "
                            "pending for manual review." % exc)
                        sink.code(source, False, safe, timeout)
                        return False
                    sink.code(source, True, True, timeout, background=True)
                    sink.background(job, phase=job.get("phase", "queued"))
                    return "background"
                sink.code(source, False, True, timeout)
                sink.notice(
                    "timeout=0 requires background execution; the code remains "
                    "pending for manual review.")
                return False
            sink.code(source, True, True, timeout)
            return True
        sink.code(source, False, safe, timeout)
        return False

    def _execute_loop(self, sink, auto):
        agent = self.app.agent
        while True:
            if sink.closed:
                return
            try:
                result = self.app.run_on_main(
                    lambda: agent.execute_pending(self.app.executor),
                    hold_feed=True,
                )
            except BaseException as exc:
                sink.error(
                    "Execution handoff failed: %s"
                    % agent.error_report(exc), "internal")
                return
            sink.execution(result, auto)
            if (getattr(result, "timed_out", False)
                    or getattr(result, "cancelled", False)):
                effects = agent.turn_effects_summary()
                if effects:
                    sink.notice(
                        "Execution was interrupted; side effects this turn:\n"
                        + effects)
            if getattr(result, "cancelled", False):
                # A stopped execution is a deliberate user action; never start
                # an automatic feedback turn for it.
                try:
                    self.app.stop_requested = False
                except Exception:
                    pass
                return
            if getattr(self.app, "stop_requested", False):
                return
            if agent.recovered_execution:
                sink.notice("Recovered code executed; automatic feedback is skipped.")
                return
            if not self.app.config.get("auto_feedback", True):
                return
            if not agent.can_continue():
                message = (
                    "Maximum automatic feedback turns reached. "
                    "Raise max_turns in settings or use /auto turns N.")
                effects = agent.turn_effects_summary()
                if effects:
                    message += "\nSide effects this turn:\n" + effects
                sink.notice(message)
                return
            if sink.closed:
                return
            try:
                self.app.prepare_cloud()
            except Exception as exc:
                sink.notice("Automatic feedback skipped: %s" % exc)
                return
            sink.feedback(agent.turns + 1)
            try:
                explanation, has_code = agent.continue_feedback()
            except BaseException as exc:
                sink.error(
                    "Automatic feedback failed: %s. Send a new message to continue."
                    % agent.error_report(exc),
                    "model",
                )
                return
            if self._respond(sink, explanation, has_code, auto) is not True:
                return
