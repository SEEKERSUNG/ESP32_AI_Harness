import gc
import json
import os
import select
import sys
import time

try:
    import _thread
except ImportError:
    _thread = None

from . import __version__, clock
from .agent import (
    Agent,
    AgentError,
    SEARCH_PROVIDERS,
    auto_source_is_safe,
    format_question,
    message_kind,
)
from .background import BackgroundPool
from .clock import TimeSync
from .config import Config, ConfigError, join_path, validate_ca_path, write_text
from .conversation import BackgroundStore, ConversationStore
from .device import Board, Network
from .executor import ExecutionResult, Executor, warm_viper_compiler
from .http_client import HttpClient
from .llm import (
    LLMStreamCancelled,
    create_llm,
    default_base_url,
    normalize_api_provider,
    normalize_thinking_level,
)
from .mcp import MCPManager, MCPStore
from .memory import MemoryStore
from .migration import migrate_legacy_skills
from .recovery import Recovery, Supervisor
from .schedule import ScheduleStore, Scheduler
from .skills import SkillStore
from .threads import start_thread
from .workspace import Workspace, WorkspaceError


PROMPT = "esp32> "


HELP = """Commands:
  /help                 Show this help
  /setup                Configure Wi-Fi and model interactively
  /status               Show redacted device and agent status
  /repl                 Reset into maintenance REPL for deployment
  /wifi                 Configure and test Wi-Fi
  /model                Configure OpenAI-compatible or Anthropic API
  /thinking [level]     Show/set thinking: disable, low, high, max (saved)
  /thinking show on|off Show/hide reasoning text (default: on)
  /auto [on|off]        Auto-run generated code and auto-feedback
  /auto turns N         Set maximum automatic feedback turns (1-128)
  /native [on|off]      Show/configure native function calling
  /ca                   Paste and save the API CA certificate
  /test                 Test Wi-Fi, NTP and TLS settings
  /test api             Send a small model API request
  /clear                Clear conversation and pending code
  /undo [N]             Rewind the Nth newest user message and all later replies
  /rewind [N]           Alias for /undo
  /history              Show bounded conversation history
  /context              Show estimated context usage and compaction settings
  /compact              Summarize older context now and keep recent messages
  /anchor [reset|set T] Show/reset the original request anchor
  /summary              Show the current conversation summary
  /memory               Show always-loaded MEMORY.md
  /memory append <text> Append a line to MEMORY.md
  /memory delete <text> Delete matching MEMORY.md lines (confirm)
  /memory replace <text> [=> <new>] Replace the matching text in MEMORY.md
  /memory clear         Reset MEMORY.md after confirmation
  /search <query>       Search the web (auto/bing provider)
  /search provider ...  Set search provider: auto or bing
  /search on|off        Enable or disable web search
  /http get <url>       Fetch a public HTTPS URL (text)
  /http head <url>      Fetch response headers only
  /http download <url> [path]  Download to /workspace
  /mcp                  Show/configure MCP servers and remote tools
  /code                 Show pending generated code
  /run                  Confirm and run pending code in the foreground
  /run bg [note]        Run pending code in a background job
  /continue [id]        Resume the conversation after a background result
  /background           List background jobs (ids, notes, elapsed time)
  /background status ID Show one job including output tail
  /background stop [ID] Request a cooperative stop (all jobs without ID)
  /background stopdiscard [ID] Stop and drop the result (all jobs without ID)
  /background note ID TEXT  Set a job's short note
  /background discard ID|all Discard one or all finished results
  /schedule             List scheduled tasks
  /schedule status ID   Show one task
  /schedule run ID      Queue a task when the device is idle
  /schedule enable ID   Enable a task
  /schedule disable ID  Disable a task
  /schedule delete ID   Delete a task after confirmation
  /discard [ID]         Discard pending code/skill or a background result
  /skills               List saved skill packages
  /skill-show <name>    Show a skill's SKILL.md
  /skill-delete <name>  Delete a skill package after confirmation
  /workspace            Show workspace and tmp contents
  /workspace list [path] List workspace files
  /workspace read <path> Show a workspace file
  /workspace run [bg [timeout]] <path>  Run a workspace .py after confirmation
  /workspace clean      Clear /workspace/tmp
  /web                  Show web console status and URLs
  /web reset-password   Reset web admin password and start setup AP
  /factory-reset        Delete all user data and reboot (type RESET)

Anything not starting with '/' is sent as a task to the local agent.
Ctrl-C cancels the current serial input. Secrets are never printed.
"""


def _thread_id():
    return _thread.get_ident() if _thread is not None else 0


def _sleep_ms(value):
    if hasattr(time, "sleep_ms"):
        time.sleep_ms(value)
    else:
        time.sleep(value / 1000.0)


def _ticks_ms():
    return time.ticks_ms() if hasattr(time, "ticks_ms") else int(time.monotonic() * 1000)


def _ticks_add(value, delta):
    return time.ticks_add(value, delta) if hasattr(time, "ticks_add") else value + delta


def _ticks_diff(now, then):
    return time.ticks_diff(now, then) if hasattr(time, "ticks_diff") else now - then


FACTORY_RESET_FILES = (
    "config.json", "secrets.json", "MEMORY.md",
    "recovery.json", "recovery.py", "mcp.json",
    "config.json.tmp", "secrets.json.tmp", "mcp.json.tmp",
    "config.json.bak", "secrets.json.bak", "mcp.json.bak",
    "config.json.bad", "secrets.json.bad", "mcp.json.bad",
    "maintenance.flag",
)

FACTORY_RESET_DIRS = ("skills", "tools", "workspace", "state")


def _remove_file(path):
    try:
        os.remove(path)
        return True
    except OSError:
        return False


def _remove_tree(path):
    try:
        names = os.listdir(path)
    except OSError:
        return False
    removed = False
    for name in names:
        child = path + "/" + name
        if _remove_file(child):
            removed = True
            continue
        if _remove_tree(child):
            removed = True
        try:
            os.rmdir(child)
            removed = True
        except OSError:
            pass
    try:
        os.rmdir(path)
        removed = True
    except OSError:
        pass
    return removed


def factory_reset_files(root="/"):
    """Delete user-defined files and return the paths that were removed."""
    removed = []
    for name in FACTORY_RESET_FILES:
        if _remove_file(join_path(root, name)):
            removed.append("/" + name)
    for name in FACTORY_RESET_DIRS:
        if _remove_tree(join_path(root, name)):
            removed.append("/" + name)
    return removed


class UIRouter:
    def __init__(self, serial):
        self.serial = serial
        self.sinks = {}

    def bind(self, sink):
        self.sinks[_thread_id()] = sink

    def unbind(self):
        self.sinks.pop(_thread_id(), None)

    def sink(self):
        return self.sinks.get(_thread_id())

    def current(self):
        return self.sink() or self.serial

    def write(self, text):
        return self.current().write(text)

    def line(self, text=""):
        return self.current().line(text)

    def readline(self, prompt="", secret=False):
        return self.current().readline(prompt, secret)

    def ask_yes_no(self, prompt, default=False):
        return self.current().ask_yes_no(prompt, default)


class SerialUI:
    def __init__(self, feed=None):
        self.feed = feed or (lambda: None)
        self.poll = select.poll()
        # TextIOWrapper applies universal-newline translation, which turns both
        # CRLF and LFCR into LF-LF on the device. Read the raw buffer instead so
        # the complementary terminator can be recognized.
        stream = getattr(sys.stdin, "buffer", sys.stdin)
        try:
            self.poll.register(stream, select.POLLIN)
        except OSError:
            stream = sys.stdin
            self.poll.register(stream, select.POLLIN)
        self.stdin = stream
        self.skip_terminator = 0
        self.utf8_pending = bytearray()
        self.utf8_needed = 0
        # A list, not bytearray: MicroPython bytearray has no pop(index).
        self.pending_input = []

    def has_pending_line(self):
        """True when a complete command is already buffered for readline().

        The AUTO background continuation runs from the idle hook. If the user
        has just pressed Enter on a command, let readline consume it first so
        an explicit /background discard or /continue cannot be preempted.
        """
        for code in getattr(self, "pending_input", ()):
            if code in (10, 13):
                return True
        return False

    def has_pending_input(self):
        """True when any serial input is waiting, including a partial line.

        Network maintenance runs from idle() inside readline(). A reconnect
        must not freeze a command the user is already typing, so check the
        OS buffer before starting it. poll(0) does not consume the bytes.
        """
        if getattr(self, "pending_input", None):
            return True
        poll = getattr(self, "poll", None)
        if poll is None:
            return False
        try:
            return bool(poll.poll(0))
        except (OSError, AttributeError):
            return False

    def check_cancel(self):
        """Consume available serial bytes and turn Ctrl-C into cancellation.

        The model request runs while readline() is not active, so the normal
        REPL interrupt path is unavailable. Other typed bytes are buffered for
        the next readline() instead of being lost.
        """
        while len(self.pending_input) < 256 and self.poll.poll(0):
            raw = self.stdin.read(1)
            if not raw:
                return
            code = raw[0] if isinstance(raw, bytes) else ord(raw)
            if code == 3:
                self.write("^C\n")
                raise LLMStreamCancelled()
            self.pending_input.append(code)

    def readline(self, prompt="", secret=False):
        self.write(prompt)
        chars = []
        stream = getattr(self, "stdin", None)
        if stream is None:
            stream = getattr(sys.stdin, "buffer", sys.stdin)
        self.utf8_pending = bytearray()
        self.utf8_needed = 0
        while True:
            self.feed()
            if self.pending_input:
                code = self.pending_input.pop(0)
            else:
                if not self.poll.poll(100):
                    continue
                raw = stream.read(1)
                if not raw:
                    continue
                code = raw[0] if isinstance(raw, bytes) else ord(raw)
            if self.skip_terminator:
                expected = self.skip_terminator
                self.skip_terminator = 0
                if code == expected:
                    continue
            if code in (13, 10):
                # Only swallow the complementary character of CRLF/LFCR. Two
                # consecutive LF or CR characters represent a real empty line.
                self._flush_invalid_utf8(chars, secret)
                self.skip_terminator = 10 if code == 13 else 13
                self.utf8_pending = bytearray()
                self.utf8_needed = 0
                self.write("\n")
                return "".join(chars)
            if code == 3:
                self.write("^C\n")
                raise KeyboardInterrupt()
            if code in (8, 127):
                self.utf8_pending = bytearray()
                self.utf8_needed = 0
                if chars:
                    chars.pop()
                    if not secret:
                        self.write("\b \b")
                continue
            if code <= 0x7F:
                self._flush_invalid_utf8(chars, secret)
                if code == 9:
                    # Keep Tab; it is useful for indentation in pasted code.
                    self._append_char("\t", chars, secret)
                elif code >= 0x20:
                    self._append_char(chr(code), chars, secret)
                continue
            if code > 0xFF:
                self._flush_invalid_utf8(chars, secret)
                self._append_char(chr(code), chars, secret)
                continue
            if not self.utf8_pending:
                if 0xC2 <= code <= 0xDF:
                    self.utf8_needed = 2
                elif 0xE0 <= code <= 0xEF:
                    self.utf8_needed = 3
                elif 0xF0 <= code <= 0xF4:
                    self.utf8_needed = 4
                else:
                    # A stray continuation or invalid lead byte: make the
                    # loss visible instead of silently dropping the input.
                    self._append_char("�", chars, secret)
                    continue
            self.utf8_pending.append(code)
            if len(self.utf8_pending) == self.utf8_needed:
                try:
                    decoded = bytes(self.utf8_pending).decode()
                except ValueError:
                    decoded = "�"
                self.utf8_pending = bytearray()
                self.utf8_needed = 0
                if decoded:
                    self._append_char(decoded, chars, secret)

    def _flush_invalid_utf8(self, chars, secret):
        if self.utf8_pending:
            self.utf8_pending = bytearray()
            self.utf8_needed = 0
            self._append_char("�", chars, secret)

    def _append_char(self, char, chars, secret):
        chars.append(char)
        if not secret:
            self.write(char)

    def ask_yes_no(self, prompt, default=False):
        suffix = " [Y/n] " if default else " [y/N] "
        answer = self.readline(prompt + suffix).strip().lower()
        if not answer:
            return default
        return answer in ("y", "yes")

    @staticmethod
    def write(text):
        sys.stdout.write(text)
        try:
            sys.stdout.flush()
        except AttributeError:
            pass

    @staticmethod
    def line(text=""):
        SerialUI.write(str(text) + "\n")


def command_is_exclusive(line):
    parts = line.split()
    if not parts:
        return False
    command = parts[0].lower()
    args = parts[1:]
    read_only = (
        "/help", "/status", "/history", "/context", "/summary",
        "/skills", "/skill-show",
    )
    if command in read_only:
        return False
    if command == "/memory":
        return bool(args)
    if command == "/anchor":
        return bool(args)
    if command == "/auto":
        return bool(args)
    if command == "/thinking":
        return bool(args)
    if command == "/workspace":
        return bool(args) and args[0].lower() not in ("list", "read", "stat")
    if command == "/web":
        return bool(args)
    if command == "/mcp":
        return bool(args) and args[0].lower() not in ("list", "status")
    if command in ("/background", "/bg"):
        return bool(args) and args[0].lower() not in (
            "list", "ls", "status", "show")
    if command == "/schedule":
        return bool(args) and args[0].lower() not in (
            "list", "ls", "status", "show")
    return True


class LiveTurn:
    """Bounded copy of the model output produced by AUTO continuation.

    The web request that carried the original chat is not open while the
    device main thread auto-continues a background result. This buffer lets
    the browser poll the same reasoning/content chunks instead of waiting for
    the final history entry to appear.
    """

    def __init__(self, limit=16384):
        self.limit = max(1024, int(limit))
        self.id = 0
        self.active = False
        self.content = ""
        self.reasoning = ""
        self.started_ms = 0
        self.finished_ms = 0
        self.truncated = False
        self.turns = 0
        self.separate_turn = False
        self.events = []
        self.events_dropped = 0

    def begin(self, separate_turn=False):
        self.id += 1
        self.active = True
        self.content = ""
        self.reasoning = ""
        self.started_ms = _ticks_ms()
        self.finished_ms = 0
        self.truncated = False
        self.turns = 0
        self.separate_turn = bool(separate_turn)
        self.events = []
        self.events_dropped = 0

    def next_turn(self):
        if not self.active:
            return
        self.turns += 1
        # Give the browser a turn boundary without injecting separator text
        # into the model content. The event carries the current content and
        # reasoning offsets so live rendering can split replies correctly.
        self.add_event({"t": "model_start"})

    def _append(self, current, text):
        if not self.active or not text:
            return current
        text = str(text)
        remaining = self.limit - len(current)
        if remaining <= 0:
            self.truncated = True
            return current
        if len(text) > remaining:
            text = text[:remaining]
            self.truncated = True
        return current + text

    def append_content(self, text):
        self.content = self._append(self.content, text)

    def append_reasoning(self, text):
        self.reasoning = self._append(self.reasoning, text)

    def add_event(self, event):
        if not self.active:
            return
        payload = dict(event)
        payload["c"] = len(self.content)
        payload["r"] = len(self.reasoning)
        if len(self.events) >= 24:
            self.events.pop(0)
            self.events_dropped += 1
        self.events.append(payload)

    def finish(self):
        if not self.active:
            return
        self.active = False
        self.finished_ms = _ticks_ms()

    def summary(self):
        return {
            "id": self.id,
            "active": self.active,
            "chars": len(self.content),
            "reasoning_chars": len(self.reasoning),
            "truncated": self.truncated,
            "turns": self.turns,
            "separate_turn": bool(self.separate_turn),
        }

    def view(self):
        value = self.summary()
        value.update({
            "content": self.content,
            "reasoning": self.reasoning,
            "started_ms": self.started_ms,
            "finished_ms": self.finished_ms,
            "events": list(self.events),
            "event_base": self.events_dropped,
        })
        return value


class Application:
    def __init__(self, root="/", config=None, network=None, http=None, supervisor=None):
        self.main_thread_id = _thread_id()
        self.turn_lock = _thread.allocate_lock() if _thread is not None else None
        self.config_lock = _thread.allocate_lock() if _thread is not None else None
        self.main_lock = _thread.allocate_lock() if _thread is not None else None
        self.main_request = None
        self.execution_active = False
        self.backgrounds = None
        self.busy_source = ""
        self.turn_active = False
        # Settings saved while a turn is running are staged here and applied
        # atomically when that turn ends.
        self.pending_config = None
        # Web stop requests reach both main-thread turns (serial/AUTO/schedule)
        # and the detached web turn worker. The HTTP client checks this flag at
        # each receive iteration through check_cancel().
        self.stop_requested = False
        self._at_prompt = False
        self._auto_continue_running = False
        self._auto_continue_retry_at = 0
        self.auto_continue_seq = 0
        self._network_ready = False
        self._network_service_at = None
        self.pending_wifi = None
        self.web = None
        self.web_app = None
        self.web_auth = None
        self.web_error = ""
        self._notices = []
        self.reboot_at = 0
        self.config = config or Config(root)
        try:
            live_limit = int(self.config.get("web_output_limit", 16384))
        except (TypeError, ValueError):
            live_limit = 16384
        self.live = LiveTurn(live_limit)
        self.reset_info = self._read_reset_cause()
        self.background_store = BackgroundStore(root, self.config)
        self.schedule_store = ScheduleStore(root, self.config)
        self.schedules = Scheduler(self.config, self.schedule_store)
        self.schedule_seq = 0
        self._schedule_running = False
        self.supervisor = supervisor or Supervisor(self.config.get("watchdog_ms"))
        self._serial_ui = SerialUI(self.idle)
        self.ui = UIRouter(self._serial_ui)
        self.board = Board()
        self.network = network or Network(
            self.feed,
            txpower=self.config.get("wifi_txpower_dbm", 10),
        )
        self.network.feed = self.feed
        self.time_sync = TimeSync(self.config, self.network)
        self.http = http or HttpClient(self.feed)
        self.http.feed = self.feed
        self.http.cancel_check = self.check_cancel
        self.http.trace = self.http_trace
        self.llm = create_llm(self.config, self.http)
        self.skills = SkillStore(root)
        self.workspace = Workspace(root, self.config)
        self.memory = MemoryStore(root, self.config)
        self.migrated = migrate_legacy_skills(root, self.skills)
        self.recovery = Recovery(root)
        self.conversation = ConversationStore(
            root, self.config, feed=self.feed)
        self.mcp_store = MCPStore(root, self.config)
        self.mcp = MCPManager(self.config, self.http, self.mcp_store)
        self.mcp.on_confirm = self.confirm_mcp_call
        # ``device`` is injected as a global; keep an import alias too so
        # generated code that writes ``import device`` still works.
        try:
            sys.modules["device"] = self.board
        except Exception:
            pass
        self.executor = Executor(
            self.board,
            self.config.get("output_limit"),
            self.recovery,
            timeout_s=self.config.get("code_timeout_s", 20),
            max_timeout_s=self.config.get("code_timeout_max_s", 300),
            feed=self.feed_execution,
            # A web stop request also reaches cooperative foreground code
            # started by serial, AUTO, a scheduled task or a detached web turn
            # worker.
            cancel_check=lambda: bool(getattr(self, "stop_requested", False)),
        )
        self.executor.main_runner = self
        self.backgrounds = BackgroundPool(
            self.config, self.background_store,
            self._execute_background_job, notify=self.queue_notice,
        )
        self.agent = Agent(
            self.config, self.llm, self.board,
            skills=self.skills, workspace=self.workspace, memory=self.memory,
            executor=self.executor, http=self.http,
            conversation=self.conversation, mcp=self.mcp,
        )
        self.agent.on_model_start = self.show_model_start
        self.agent.on_model_result = self.show_model_result
        self.agent.on_reasoning = self.show_reasoning_chunk
        self.agent.on_content = self.show_content_chunk
        self.agent.on_notice = self.show_notice
        self.agent.on_tool_start = self.show_tool_start
        self.agent.on_tool_result = self.show_tool_result
        self.agent.on_workspace_run_confirm = self.confirm_workspace_run
        self._thinking_stream_open = False
        self._content_stream_open = False
        self._reasoning_stream_chars = 0
        self._reasoning_stream_truncated = False
        # Burn the spurious first viper-emission failure at boot instead of
        # on the user's first generated script.
        warm_viper_compiler()

    @staticmethod
    def _read_reset_cause():
        try:
            import machine
            value = machine.reset_cause()
        except Exception:
            return None
        names = {}
        for name in dir(machine):
            if not name.endswith("_RESET"):
                continue
            try:
                names[getattr(machine, name)] = name
            except Exception:
                pass
        return {"code": value, "name": names.get(value, "UNKNOWN")}

    def reset_note(self):
        info = getattr(self, "reset_info", None)
        if not info:
            return ""
        name = info.get("name", "UNKNOWN")
        if name == "WDT_RESET":
            return (
                "设备上次因看门狗复位（WDT_RESET），网页会话只保存在内存中，"
                "所以需要重新登录。常见原因是生成代码长时间阻塞、没有调用 "
                "__harness_check()，或长任务超过 watchdog_ms。"
            )
        if name == "BROWNOUT_RESET":
            return (
                "设备上次因供电不足复位（BROWNOUT_RESET）。请检查 USB/电源、"
                "背光和外设负载。"
            )
        if name in ("PWRON_RESET", "HARD_RESET"):
            return ""
        return "上次复位原因: %s (%s)。" % (name, info.get("code", "?"))

    def feed(self):
        if self.execution_active:
            return
        if _thread is not None and _thread.get_ident() != self.main_thread_id:
            return
        self.supervisor.feed()

    def feed_execution(self):
        """Feed the watchdog from cooperative execution hooks only.

        A tight loop that never calls a hook still starves the watchdog, so the
        hardware reset remains the last-resort safety net.
        """
        if self.on_main_thread():
            self.supervisor.feed()

    def reload_llm(self):
        """Rebuild the model client after provider or model changes."""
        self.http.close()
        self.llm = create_llm(self.config, self.http)
        if getattr(self, "agent", None) is not None:
            self.agent.llm = self.llm
        return self.llm

    def check_cancel(self):
        """Check the active serial or web client for a cancel request."""
        if getattr(self, "stop_requested", False):
            self.stop_requested = False
            raise LLMStreamCancelled()
        if self.on_main_thread():
            self._serial_ui.check_cancel()
            return
        sink = self.ui.sink()
        check = getattr(sink, "check_cancel", None) if sink is not None else None
        if check is not None:
            check()

    def live_view(self):
        return self.live.view()

    def live_status(self):
        return self.live.summary()

    def idle(self):
        self.pump_main_request()
        self.drain_notices()
        self.feed()
        serial = getattr(self, "_serial_ui", None)
        serial_pending = False
        if serial is not None:
            for name in ("has_pending_line", "has_pending_input"):
                check = getattr(serial, name, None)
                if check is None:
                    continue
                try:
                    if check():
                        serial_pending = True
                        break
                except Exception:
                    pass
        if getattr(self, "_at_prompt", False) and not serial_pending:
            self.service_schedules()
            self.auto_continue_background()
        self._service_reboot()
        # Network maintenance must run on the serial main thread. Driving it
        # from the web accept thread blocked HTTP during a reconnect and
        # disappeared entirely when web_enabled=false.
        self.service_network()

    def auto_continue_background(self):
        """Continue ready background results in AUTO mode without a prompt.

        The web card is only a view. AUTO mode must keep working when the
        browser tab is closed or hidden, so the device main thread owns this
        continuation. Manual mode (or auto_feedback off) keeps the explicit
        continue/discard controls.
        """
        if not self.config.get("auto_run", False):
            return None
        if not self.config.get("auto_feedback", True):
            return None
        if self.backgrounds is None:
            return None
        if getattr(self, "_auto_continue_running", False):
            return None
        if getattr(self, "_schedule_running", False):
            return None
        if _ticks_diff(
                _ticks_ms(), getattr(self, "_auto_continue_retry_at", 0)) < 0:
            return None
        agent = self.agent
        ready = [job for job in self.backgrounds.ready_jobs()
                 if not job.get("recovered")]
        if not ready:
            return None
        reason = self.pending_block_reason()
        if reason:
            self.note_pending_block(
                "background result #%s" % ready[0].get("id", "?"), reason)
            return None
        self._pending_block_key = ""
        job = ready[0]
        prompt_visible = bool(getattr(self, "_at_prompt", False))
        self._auto_continue_running = True
        try:
            try:
                self.prepare_cloud()
            except Exception as exc:
                self._auto_continue_retry_at = _ticks_add(_ticks_ms(), 15000)
                self.queue_notice(
                    "AUTO background continue delayed: %s" % exc)
                return None
            if not self.begin_operation("auto-continue", turn=True):
                self._auto_continue_retry_at = _ticks_add(_ticks_ms(), 1000)
                return None
            try:
                if prompt_visible:
                    self.ui.write("\n")
                self.ui.line(
                    "AUTO: continuing background result #%s automatically."
                    % job.get("id", "?"))
                self.live.begin(separate_turn=True)
                self.live.add_event({
                    "t": "notice",
                    "d": "后台任务 #%s 已返回，开始新的回复。"
                         % job.get("id", "?"),
                })
                try:
                    self.continue_background(job.get("id"))
                finally:
                    self.live.finish()
            except LLMStreamCancelled:
                self.ui.line("Automatic background continue cancelled.")
            except Exception as exc:
                self.queue_notice(
                    "AUTO background continue failed: %s" % exc)
            finally:
                self.end_operation()
                self.auto_continue_seq = (
                    getattr(self, "auto_continue_seq", 0) + 1)
                if prompt_visible:
                    self.drain_notices()
                    self.ui.write(PROMPT)
        finally:
            self._auto_continue_running = False
        return job

    # -- scheduled tasks -------------------------------------------------
    def _schedule_epoch(self):
        value = clock.snapshot(self.config)
        if not value.get("valid"):
            raise RuntimeError(
                "RTC time is not valid; connect Wi-Fi and synchronize NTP "
                "before using scheduled tasks")
        return value["epoch"]

    def _schedule_epoch_or(self, fallback):
        try:
            return self._schedule_epoch()
        except Exception:
            return fallback

    def service_schedules(self):
        """Run one due scheduled task on the serial main thread.

        Prompt tasks execute a normal agent turn (generated code still follows
        AUTO/confirmation rules). Code tasks start stored source as a
        background job. Recurring tasks are advanced only after a run, so a
        reboot during a run retries instead of silently skipping it.
        """
        if not self.on_main_thread():
            return None
        if getattr(self, "_schedule_running", False):
            return None
        if getattr(self, "_auto_continue_running", False):
            return None
        scheduler = getattr(self, "schedules", None)
        if scheduler is None:
            return None
        if self.is_turn_busy():
            return None
        candidates = getattr(scheduler, "has_due_candidates", None)
        if candidates is not None:
            try:
                if not candidates():
                    return None
            except Exception:
                pass
        agent = self.agent
        try:
            value = clock.snapshot(self.config)
        except Exception:
            return None
        if not value.get("valid"):
            # A task set from a valid clock must not fire after a reset that
            # left the RTC at its 2000-01-01 default.
            return None
        task = scheduler.due(value["epoch"])
        if task is None:
            return None
        reason = self.pending_block_reason()
        if reason:
            context = "scheduled task #%s" % task.get("id", "?")
            due_tasks = getattr(scheduler, "due_tasks", None)
            if due_tasks is not None:
                try:
                    waiting = len(due_tasks(value["epoch"])) - 1
                except Exception:
                    waiting = 0
                if waiting > 0:
                    context += " and %s other due task(s)" % waiting
            self.note_pending_block(context, reason)
            return None
        self._pending_block_key = ""

        self._schedule_running = True
        prompt_visible = bool(getattr(self, "_at_prompt", False))
        try:
            if task.get("type") == "code":
                started = scheduler.begin_run(task["id"], value["epoch"])
                if started is None:
                    return None
                try:
                    self._require_background_execution()
                    note = "Scheduled #%s: %s" % (
                        started.get("id", "?"), started.get("name", ""))
                    job = self._create_background_job(
                        started.get("source"), started.get("timeout"),
                        auto=bool(self.config.get("auto_run", False)),
                        driver="schedule", note=note)
                    scheduler.finish_run(
                        started["id"], True, "background job #%s" % job.get(
                            "id", "?"),
                        self._schedule_epoch_or(value["epoch"]))
                    self.queue_notice(
                        "Scheduled task #%s started background job #%s."
                        % (started.get("id", "?"), job.get("id", "?")))
                except Exception as exc:
                    scheduler.finish_run(
                        started["id"], False, str(exc),
                        self._schedule_epoch_or(value["epoch"]))
                    self.queue_notice(
                        "Scheduled task #%s failed to start: %s"
                        % (started.get("id", "?"), exc))
                finally:
                    self.schedule_seq = int(
                        getattr(self, "schedule_seq", 0) or 0) + 1
                    if prompt_visible:
                        self.drain_notices()
                        self.ui.write(PROMPT)
                return started

            if not self.begin_operation("schedule", turn=True):
                return None
            try:
                started = scheduler.begin_run(task["id"], value["epoch"])
                if started is None:
                    return None
                task = started
                if prompt_visible:
                    self.ui.write("\n")
                self.ui.line(
                    "Scheduled task #%s (%s) is running."
                    % (task.get("id", "?"), task.get("name", "")))
                try:
                    self.prepare_for_new_turn()
                    self.prepare_cloud()
                    self.live.begin(separate_turn=True)
                    self.live.add_event({
                        "t": "notice",
                        "d": "定时任务 #%s「%s」开始执行。"
                             % (task.get("id", "?"), task.get("name", "")),
                    })
                    try:
                        explanation, has_code = agent.ask(
                            self._scheduled_prompt(task))
                        auto = bool(
                            has_code and self.config.get("auto_run", False))
                        if auto and not auto_source_is_safe(
                                agent.pending_source):
                            self.ui.line(
                                "Auto-run blocked: scheduled code contains an "
                                "obvious indefinite loop; review it and use "
                                "/run if intended.")
                            auto = False
                        self.show_response(explanation, has_code, auto=auto)
                        if auto:
                            self.run_pending(auto=True)
                            result = getattr(self.agent, "last_result", None)
                            if (result is not None
                                    and getattr(result, "cancelled", False)):
                                # A web stop cancelled cooperative execution;
                                # record the scheduled run as cancelled rather
                                # than successful.
                                raise LLMStreamCancelled()
                    finally:
                        self.live.finish()
                except LLMStreamCancelled:
                    scheduler.finish_run(
                        task["id"], False, "cancelled by user",
                        self._schedule_epoch_or(value["epoch"]))
                    self.ui.line(
                        "Scheduled task #%s cancelled."
                        % task.get("id", "?"))
                    return task
                scheduler.finish_run(
                    task["id"], True, "",
                    self._schedule_epoch_or(value["epoch"]))
                return task
            except Exception as exc:
                try:
                    scheduler.finish_run(
                        task["id"], False, str(exc),
                        self._schedule_epoch_or(value["epoch"]))
                except Exception:
                    pass
                self.queue_notice(
                    "Scheduled task #%s failed: %s"
                    % (task.get("id", "?"), exc))
                return task
            finally:
                self.end_operation()
                self.schedule_seq = int(
                    getattr(self, "schedule_seq", 0) or 0) + 1
                if prompt_visible:
                    self.drain_notices()
                    self.ui.write(PROMPT)
        except Exception as exc:
            self.queue_notice("Scheduled task error: %s" % exc)
            return task
        finally:
            self._schedule_running = False

    @staticmethod
    def _scheduled_prompt(task):
        return "[定时任务 #%s「%s」] %s" % (
            task.get("id", "?"), task.get("name", ""),
            task.get("prompt", ""))

    def schedule_views(self):
        scheduler = getattr(self, "schedules", None)
        if scheduler is None:
            return []
        return scheduler.views()

    def schedule_full_views(self):
        scheduler = getattr(self, "schedules", None)
        if scheduler is None:
            return []
        return [
            scheduler.view(task.get("id"), full=True)
            for task in scheduler.snapshot()
        ]

    def schedule_view(self, task_id, full=False):
        scheduler = getattr(self, "schedules", None)
        if scheduler is None:
            return None
        return scheduler.view(task_id, full=full)

    def schedule_text(self, task_id, full=False):
        scheduler = getattr(self, "schedules", None)
        if scheduler is None:
            return None
        return scheduler.format_task(task_id, full=full)

    def schedule_summary_lines(self):
        scheduler = getattr(self, "schedules", None)
        if scheduler is None:
            return ["No scheduled tasks."]
        return scheduler.summary_lines()

    def create_schedule(self, fields):
        return self.schedules.create(fields, self._schedule_epoch())

    def update_schedule(self, task_id, fields):
        return self.schedules.update(task_id, fields, self._schedule_epoch())

    def delete_schedule(self, task_id):
        return self.schedules.delete(task_id)

    def set_schedule_enabled(self, task_id, enabled):
        return self.schedules.set_enabled(task_id, enabled)

    def request_schedule_run(self, task_id):
        return self.schedules.request_run(task_id, self._schedule_epoch())

    def rebase_schedules(self):
        try:
            return self.schedules.rebase_timezone(self._schedule_epoch())
        except Exception:
            return False

    def restore_schedules(self):
        scheduler = getattr(self, "schedules", None)
        if scheduler is None:
            return 0
        try:
            restored = scheduler.restore()
        except Exception as exc:
            self.queue_notice("Scheduled task restore failed: %s" % exc)
            return 0
        return len(restored or [])

    def set_clock_time(self, epoch):
        clock.write_rtc(epoch)
        self.time_sync.retry_at = 0
        return clock.snapshot(self.config)

    def set_timezone_offset(self, minutes):
        offset = int(minutes)
        if offset < clock.MIN_OFFSET_MINUTES or offset > clock.MAX_OFFSET_MINUTES:
            raise RuntimeError(
                "timezone offset must be between %s and %s minutes"
                % (clock.MIN_OFFSET_MINUTES, clock.MAX_OFFSET_MINUTES))
        self.config.set("timezone_offset_minutes", offset)
        self.rebase_schedules()
        return clock.snapshot(self.config)

    def request_reboot(self, delay_ms=1000):
        """Schedule a main-thread reboot after the web response is sent."""
        self.reboot_at = _ticks_add(_ticks_ms(), max(0, int(delay_ms)))

    def _service_reboot(self):
        if not self.reboot_at:
            return
        if _ticks_diff(_ticks_ms(), self.reboot_at) < 0:
            return
        self.reboot_at = 0
        self.ui.line("Rebooting...")
        self.supervisor.feed()
        import machine
        machine.reset()

    def factory_reset_data(self):
        """Delete user-defined data. This must run on the serial main thread."""
        if not self.on_main_thread():
            raise RuntimeError("Factory reset must run on the serial main thread")
        removed = factory_reset_files(self.config.root)
        self.config.reset_memory()
        self.pending_wifi = None
        if self.web_auth is not None:
            self.web_auth.clear_sessions()
        self.agent.clear()
        if self.backgrounds is not None:
            self.backgrounds.clear()
        else:
            try:
                self.background_store.clear()
            except Exception:
                pass
        if getattr(self, "schedules", None) is not None:
            self.schedules.clear()
        self.schedule_seq = 0
        self.mcp.reload()
        return removed

    def on_main_thread(self):
        return _thread is None or _thread.get_ident() == self.main_thread_id

    def is_exclusive_command(self, line):
        return command_is_exclusive(line)

    def _run_with_sink(self, func, sink):
        """Run func with a UI sink bound on the current thread."""
        if sink is None:
            return func()
        previous = self.ui.sink()
        self.ui.bind(sink)
        try:
            return func()
        finally:
            self.ui.unbind()
            if previous is not None:
                self.ui.bind(previous)

    def run_on_main(self, func, sink=None, hold_feed=False):
        """Run func on the serial main thread.

        ``hold_feed`` is for generated-code execution: it suppresses the
        normal ``feed()`` path so only the executor's cooperative hooks feed
        the watchdog. Compaction and other bounded maintenance handoffs leave
        it false; otherwise a multi-chunk summary request can outlive the
        watchdog while every HTTP receive feed call is ignored.
        """
        if self.on_main_thread():
            return self._run_with_sink(func, sink)
        if self.main_lock is None:
            return self._run_with_sink(func, sink)
        self.main_lock.acquire()
        if self.main_request is not None:
            self.main_lock.release()
            raise RuntimeError("Another main-thread execution is already waiting")
        request = {
            "func": func, "sink": sink, "hold_feed": bool(hold_feed),
            "started": False, "done": False,
            "result": None, "error": None,
        }
        self.main_request = request
        self.main_lock.release()
        started_at = time.ticks_ms() if hasattr(time, "ticks_ms") else int(time.monotonic() * 1000)
        while True:
            self.main_lock.acquire()
            done = request["done"]
            started = request["started"]
            self.main_lock.release()
            if done:
                break
            if not started:
                now = time.ticks_ms() if hasattr(time, "ticks_ms") else int(time.monotonic() * 1000)
                elapsed = time.ticks_diff(now, started_at) if hasattr(time, "ticks_diff") else now - started_at
                if elapsed > 10000:
                    cancelled = False
                    self.main_lock.acquire()
                    if self.main_request is request and not request["started"]:
                        self.main_request = None
                        cancelled = True
                    self.main_lock.release()
                    if cancelled:
                        raise RuntimeError("Main thread did not accept execution")
            _sleep_ms(20)
        if request["error"] is not None:
            raise request["error"]
        return request["result"]

    def start_web_turn(self, work, writer):
        """Run a web turn on its own thread and close its writer when done.

        The web server thread must return to accept() while a model turn is
        streaming; otherwise every other console request queues behind the
        turn. If a worker thread cannot be created (fragmented internal heap),
        raise so the request can return a retryable 503; never run the full
        turn synchronously on the accept thread.
        """
        def entry():
            try:
                work()
            except BaseException as exc:
                try:
                    self.queue_notice("Web turn failed: %s" % exc)
                except Exception:
                    pass
            finally:
                try:
                    writer.close()
                except Exception:
                    pass

        try:
            stack_kb = int(self.config.get("web_turn_thread_stack_kb", 32))
        except (TypeError, ValueError):
            stack_kb = 32
        stack_kb = max(16, min(64, stack_kb))
        sizes = [stack_kb]
        for value in (24, 16):
            if value < stack_kb and value not in sizes:
                sizes.append(value)
        try:
            start_thread(entry, sizes)
        except Exception as exc:
            # Do not run a full model turn on the HTTP accept thread: a long
            # turn would block status, stop and every other browser request.
            # Report a retryable 503 instead.
            raise RuntimeError(
                "Could not start a web turn thread: %s" % exc)

    @property
    def background(self):
        """Compatibility view: the active/ready job the UI should focus on."""
        pool = getattr(self, "backgrounds", None)
        if pool is None:
            return None
        return pool.primary()

    @property
    def background_seq(self):
        pool = getattr(self, "backgrounds", None)
        return pool.seq if pool is not None else 0

    def background_active(self):
        pool = getattr(self, "backgrounds", None)
        return bool(pool is not None and pool.has_active())

    def context_edit_blocker(self):
        """Why an explicit rewind/undo/clear must wait, or an empty string."""
        if not self.background_active():
            return ""
        job = self.background_view()
        return (
            "Background job #%s is still running; stop and discard it before "
            "changing the conversation context (/background stopdiscard)."
            % job.get("id", "?"))

    def _execute_background_job(self, job):
        """Run one job on its worker thread with isolated output."""
        executor = Executor(
            self.board,
            self.config.get("output_limit"),
            # A single recovery marker cannot represent concurrent jobs.
            # Background sources are shown in the conversation and their
            # bounded results are persisted instead of auto-running on boot.
            None,
            timeout_s=self.config.get("code_timeout_s", 20),
            max_timeout_s=self.config.get("code_timeout_max_s", 300),
            feed=self.feed_execution,
            cancel_check=lambda: bool(job.get("stop_requested")),
            isolated_output=True,
        )
        return executor.execute(
            job["source"], timeout_s=job.get("timeout"))

    def _release_before_worker_start(self):
        http = getattr(self, "http", None)
        if http is not None:
            try:
                http.close()
            except Exception:
                pass
        try:
            gc.collect()
        except Exception:
            pass

    def _require_background_execution(self):
        if not self.config.get("background_execution", True):
            raise RuntimeError("Background execution is disabled")
        if self.backgrounds is None:
            raise RuntimeError("Background execution is unavailable")

    @staticmethod
    def _background_task_text(agent):
        """Best available description of the user task for a background job.

        ``Agent.ask()`` clears ``last_user_index`` while ``_request()`` runs
        and only fills it in after the model turn returns. A background job
        started by a tool inside that turn therefore has no index yet, but
        ``last_task`` already holds the current user text. Fall back to the
        newest real user message for continuation/recovered calls.
        """
        try:
            index = getattr(agent, "last_user_index", None)
            history = list(getattr(agent, "history", []) or [])
            if index is not None and 0 <= index < len(history):
                message = history[index]
                if isinstance(message, dict):
                    text = str(message.get("content", "") or "")
                    if text.strip():
                        return " ".join(text.split())[:200]
        except Exception:
            pass
        try:
            text = str(getattr(agent, "last_task", "") or "")
        except Exception:
            text = ""
        if text.strip():
            return " ".join(text.split())[:200]
        try:
            for message in reversed(list(getattr(agent, "history", []) or [])):
                if (isinstance(message, dict)
                        and message_kind(message) == "user"):
                    text = str(message.get("content", "") or "")
                    if text.strip():
                        return " ".join(text.split())[:200]
        except Exception:
            pass
        return ""

    def _create_background_job(self, source, timeout, auto=False,
                               driver="agent", note="", recovered=False):
        agent = self.agent
        if source is None:
            raise RuntimeError("No source for background execution")
        if not isinstance(source, str):
            source = str(source)
        if not source:
            raise RuntimeError("No source for background execution")
        code_limit = int(self.config.get("code_limit", 12288) or 12288)
        if len(source) > code_limit:
            raise RuntimeError(
                "Source exceeds code_limit=%s" % code_limit)
        task = self._background_task_text(agent)
        try:
            turns = int(getattr(agent, "turns", 0) or 0)
        except (TypeError, ValueError):
            turns = 0
        # Worker stacks come from the ESP-IDF internal heap. A completed
        # model turn can leave a reusable TLS/socket connection holding a
        # large block; close it and collect before asking FreeRTOS for a
        # thread stack. The next model request reconnects on demand.
        self._release_before_worker_start()
        return self.backgrounds.create(
            source, timeout,
            auto=auto, driver=driver, task=task,
            note=note or task, turns=turns,
            recovered=recovered,
        )

    def start_background_source(self, source, timeout=None, auto=False,
                                driver="agent", note="", recovered=False):
        """Start AI/foreground supplied source as a detached job.

        Unlike start_background() this does not consume pending code. The
        Agent tool layer is responsible for requiring auto_run first.
        """
        self._require_background_execution()
        if source is None:
            raise RuntimeError("No source for background execution")
        if not isinstance(source, str):
            source = str(source)
        if auto and not self.config.get("auto_run", False):
            raise RuntimeError(
                "Automatic background start requires auto_run (AUTO mode)")
        effective_timeout = timeout
        if effective_timeout is None:
            effective_timeout = self.config.get("code_timeout_s", 20)
        try:
            effective_timeout = int(effective_timeout)
        except (TypeError, ValueError):
            effective_timeout = 0
        if (auto and effective_timeout != 0
                and not auto_source_is_safe(source)):
            raise RuntimeError(
                "Automatic background start rejected an obvious indefinite "
                "loop; pass timeout=0 for an intentional infinite job")
        return self._create_background_job(
            source, timeout, auto=auto, driver=driver, note=note,
            recovered=recovered)

    def start_background(self, auto=False, driver="web", note=""):
        """Move pending generated code into a detached worker thread."""
        self._require_background_execution()
        agent = self.agent
        source, timeout, recovered = agent.begin_execution()
        try:
            return self._create_background_job(
                source, timeout, auto=auto, driver=driver, note=note,
                recovered=recovered)
        except BaseException:
            agent.restore_pending_source(source, timeout, recovered)
            raise

    def stop_background(self, reason="", job_id=None, discard=False):
        """Request a cooperative stop of one or all background programs.

        ``discard=True`` also drops the eventual result: queued jobs are
        removed immediately and running jobs are removed when their worker
        reaches a cooperative checkpoint.
        """
        if self.backgrounds is None:
            return 0
        return self.backgrounds.stop(
            job_id=job_id, reason=reason, discard=discard)

    def _commit_background_result(self, job):
        result = job.get("result")
        if result is not None:
            # A job in memory has not been committed yet. Deduplication is
            # only needed on boot restore; skipping here could leave
            # last_result unset and break /api/continue.
            self.agent.record_execution_result(
                result, recovered=job.get("recovered", False),
                background=True, job_id=job.get("token") or job["id"],
                task=job.get("task", ""))
        if job.get("turns") is not None:
            try:
                self.agent.turns = int(job["turns"])
            except (TypeError, ValueError):
                pass

    def take_background_result(self, job_id=None):
        """Commit one finished background result into the conversation."""
        if self.backgrounds is None:
            raise RuntimeError("No completed background execution")
        return self.backgrounds.take(
            job_id, commit=self._commit_background_result)

    def discard_background(self, record=False, job_id=None):
        if self.backgrounds is None:
            return False
        removed = self.backgrounds.discard(job_id=job_id)
        self._record_discarded(removed, record)
        return bool(removed)

    def discard_all_backgrounds(self, record=False):
        if self.backgrounds is None:
            return 0
        removed = self.backgrounds.discard(all_finished=True)
        self._record_discarded(removed, record)
        return len(removed)

    def _record_discarded(self, removed, record):
        if not record or not removed:
            return
        if len(removed) == 1:
            text = (
                "Local harness event: the user discarded the completed "
                "background execution result without continuing.")
        else:
            text = (
                "Local harness event: the user discarded %s completed "
                "background results without continuing." % len(removed))
        self.agent.record_local_observation(text)

    def prepare_for_new_turn(self):
        """Commit ready jobs and clear error jobs before a new user turn."""
        if self.backgrounds is None:
            return None
        last = None
        for job in list(self.backgrounds.ready_jobs()):
            try:
                last = self.take_background_result(job["id"])
            except Exception as exc:
                self.queue_notice(
                    "Could not commit background job #%s: %s"
                    % (job.get("id", "?"), exc))
                break
        for job in list(self.backgrounds.error_jobs()):
            error = job.get("error") or "unknown error"
            try:
                self.backgrounds.discard(job_id=job.get("id"))
            except Exception:
                continue
            self.agent.record_local_observation(
                "Local harness event: background execution #%s failed: %s"
                % (job.get("id", "?"), str(error)[:500]))
            last = job
        return last

    def restore_background(self):
        if self.backgrounds is None:
            return None
        try:
            jobs = self.backgrounds.restore(
                committed=lambda token: self.agent.has_background_result(token))
        except Exception as exc:
            self.queue_notice("Background state restore failed: %s" % exc)
            return None
        return jobs[0] if jobs else None

    def background_view(self, job_id=None):
        if self.backgrounds is None:
            return {
                "active": False, "phase": "none", "id": 0, "token": "",
                "auto": False, "recovered": False, "driver": "",
                "source_chars": 0, "timeout_s": None,
                "task": "", "note": "", "turns": 0,
                "created_ms": 0, "started_ms": 0, "finished_ms": 0,
                "stop_requested": False, "stopped_by_request": False,
                "stop_reason": "",
                "elapsed_ms": 0, "error": "", "result": None,
            }
        return self.backgrounds.view(job_id)

    def background_views(self, result_limit=4096):
        if self.backgrounds is None:
            return []
        return self.backgrounds.views(result_limit=result_limit)

    def background_get(self, job_id=None):
        if self.backgrounds is None:
            return None
        return self.backgrounds.get(job_id)

    def background_ready_jobs(self):
        if self.backgrounds is None:
            return []
        return self.backgrounds.ready_jobs()

    def background_error_jobs(self):
        if self.backgrounds is None:
            return []
        return self.backgrounds.error_jobs()

    def set_background_note(self, job_id, text):
        if self.backgrounds is None:
            raise RuntimeError("Background execution is unavailable")
        return self.backgrounds.note(job_id, text)

    def refresh_background_limits(self):
        if self.backgrounds is not None:
            self.backgrounds.refresh_limits()

    def background_summary_lines(self, include_output=False):
        if self.backgrounds is None:
            return ["No background jobs."]
        return self.backgrounds.summary_lines(include_output=include_output)

    def pump_main_request(self):
        if self.main_lock is None:
            request = self.main_request
            self.main_request = None
        else:
            self.main_lock.acquire()
            request = self.main_request
            self.main_request = None
            if request is not None:
                request["started"] = True
            self.main_lock.release()
        if request is None:
            return
        result = None
        error = None
        self.execution_active = bool(request.get("hold_feed", False))
        try:
            result = self._run_with_sink(
                request["func"], request.get("sink"))
        except BaseException as exc:
            error = exc
        finally:
            self.execution_active = False
        if self.main_lock is None:
            request["result"] = result
            request["error"] = error
            request["done"] = True
        else:
            self.main_lock.acquire()
            request["result"] = result
            request["error"] = error
            request["done"] = True
            self.main_lock.release()

    def request_turn_stop(self):
        """Request cancellation of the active turn from the web console.

        Web turns now run on a detached worker thread, so the stop button can
        reach them through the same flag as serial, AUTO and scheduled turns.
        check_cancel() consumes it at the next network checkpoint; a browser
        that aborts its stream is still noticed through the stream sink.
        """
        if not self.is_turn_busy():
            return False
        self.stop_requested = True
        return True

    def begin_operation(self, source, turn=False):
        # Background jobs run on their own threads, so they no longer occupy
        # the main thread or the turn lock. New conversation turns and
        # foreground runs may proceed. Model/harness config changes are also
        # safe: jobs are already running code and only future model turns read
        # the new settings. Compaction is summary-preserving and may run while
        # a job is active; rewind/clear are guarded separately because they
        # delete context that a pending result may still reference. Wi-Fi, CA
        # and maintenance actions stay blocked.
        if self.background_active() and source not in (
                "web-chat", "web-run", "web-continue", "web-background-stop",
                "web-background-discard", "web-discard", "web-save-skill",
                "web-config", "web-compact", "auto-continue", "schedule",
                "serial"):
            return False
        if self.turn_lock is not None:
            if not self.turn_lock.acquire(False):
                return False
        # A previous turn may have staged settings. Apply them before this
        # operation starts reading the config; a new turn must never begin
        # with a half-visible draft still waiting for the old turn to end.
        try:
            self.apply_pending_config()
        except Exception as exc:
            self.queue_notice("Staged settings could not be applied: %s" % exc)
        # A stop request that was not consumed by the previous turn must not
        # cancel this new one.
        self.stop_requested = False
        self.busy_source = source
        self.turn_active = bool(turn)
        agent = getattr(self, "agent", None)
        if agent is not None:
            agent.unattended = source in ("schedule", "auto-continue")
            agent._unattended_ask_count = 0
        return True

    def end_operation(self):
        self.busy_source = ""
        self.turn_active = False
        agent = getattr(self, "agent", None)
        if agent is not None:
            agent.unattended = False
        if self.turn_lock is not None:
            self.turn_lock.release()
        # The turn lock is released first so a new turn can observe the final
        # busy state. begin_operation() also applies a pending draft, which
        # closes the small staging/apply race without leaving settings behind.
        try:
            self.apply_pending_config()
        except Exception as exc:
            self.queue_notice("Staged settings could not be applied: %s" % exc)

    def _config_guard(self):
        if self.config_lock is not None:
            self.config_lock.acquire()

    def _config_release(self):
        if self.config_lock is not None:
            self.config_lock.release()

    def apply_config_draft(self, draft):
        """Apply a settings draft immediately, atomically and persisted."""
        self._config_guard()
        try:
            self._apply_config_draft_locked(draft)
        finally:
            self._config_release()

    def stage_config(self, draft):
        """Stage settings while a turn runs, otherwise apply them now.

        Returns True when the draft is waiting for the turn to end.
        """
        self._config_guard()
        try:
            if self.turn_active:
                self.pending_config = draft
                return True
            self.pending_config = None
            self._apply_config_draft_locked(draft)
            return False
        finally:
            self._config_release()

    def apply_pending_config(self):
        """Apply a staged settings draft, if any. Safe to call repeatedly."""
        self._config_guard()
        try:
            draft = self.pending_config
            if draft is None:
                return False
            self.pending_config = None
            try:
                self._apply_config_draft_locked(draft)
            except Exception:
                # Keep the draft so a later begin_operation can retry after a
                # transient flash failure. The live dictionaries were restored
                # by _apply_config_draft_locked.
                self.pending_config = draft
                raise
            return True
        finally:
            self._config_release()

    def _apply_config_draft_locked(self, draft):
        old_values = self.config.values
        old_secrets = self.config.secrets
        self.config.values = draft.values
        self.config.secrets = draft.secrets
        try:
            self.config.save_all()
        except Exception:
            # The on-disk rollback happens inside save_all; restore the live
            # dictionaries too so the running process keeps the old settings.
            self.config.values = old_values
            self.config.secrets = old_secrets
            raise
        try:
            self.refresh_background_limits()
        except Exception as exc:
            self.queue_notice("Background limits refresh failed: %s" % exc)
        if draft.timezone_changed:
            try:
                self.rebase_schedules()
            except Exception as exc:
                self.queue_notice("Schedule rebase failed: %s" % exc)
        if draft.agent_cache_reset:
            try:
                self.agent._native_tools_failed = False
                self.agent._system_tokens = None
                self.agent._system_tokens_at = None
            except Exception:
                pass
        try:
            if draft.model_changed:
                self.reload_llm()
            else:
                self.http.close()
        except Exception as exc:
            self.queue_notice("Model client reload failed: %s" % exc)
        if draft.mcp_changed and getattr(self, "mcp", None) is not None:
            try:
                self.mcp.reload()
            except Exception as exc:
                self.queue_notice("MCP reload failed: %s" % exc)

    def unattended_turn(self):
        """True when the current turn has no serial user to answer prompts.

        AUTO background continuation and scheduled prompt tasks both run on
        the serial main thread while nobody is necessarily at the terminal.
        Keep the decision in one place so a new unattended mode cannot leave
        one confirmation path blocking the turn lock.
        """
        return bool(getattr(self, "_auto_continue_running", False)
                    or getattr(self, "_schedule_running", False))

    def pending_block_reason(self):
        """Return why a new unattended turn cannot start, or an empty string."""
        agent = getattr(self, "agent", None)
        if agent is None:
            return ""
        has_pending = getattr(agent, "has_pending", None)
        if has_pending is not None and has_pending():
            if getattr(agent, "pending_source", None) is not None:
                return "pending generated code"
            if getattr(agent, "pending_skill", None) is not None:
                return "pending skill proposal"
            return "pending item"
        if getattr(agent, "pending_question", None) is not None:
            return "pending question"
        return ""

    def note_pending_block(self, context, reason):
        """Emit one bounded notice per blocked scheduled/background item."""
        key = "%s|%s" % (context, reason)
        if getattr(self, "_pending_block_key", "") == key:
            return
        self._pending_block_key = key
        self.queue_notice(
            "Unattended scheduling paused: %s is waiting for %s. "
            "Resolve it from the web or serial console." % (context, reason))

    def is_turn_busy(self):
        if self.busy_source:
            return True
        if self.turn_lock is None:
            return False
        try:
            return self.turn_lock.locked()
        except AttributeError:
            return False

    def is_busy(self):
        return self.background_active() or self.is_turn_busy()

    def queue_notice(self, text):
        if len(self._notices) >= 20:
            self._notices.pop(0)
        self._notices.append(str(text))

    def drain_notices(self):
        while self._notices:
            self.ui.line(self._notices.pop(0))

    def run(self):
        recovered = self.recovery.consume()
        self.agent.restore_pending(recovered)
        restored = 0
        if self.config.get("persist_conversation", True):
            try:
                state = self.conversation.load()
                if state:
                    restored = self.agent.restore_conversation(state)
            except Exception as exc:
                self.ui.line("WARNING: conversation restore failed: %s" % exc)
            if self.conversation.last_error:
                self.ui.line(
                    "WARNING: saved conversation could not be read: %s"
                    % self.conversation.last_error
                )
        self.ui.line("\nESP32 Harness %s - local MicroPython agent" % __version__)
        for name, bad in getattr(self.config, "recovered", []):
            self.ui.line(
                "WARNING: %s was corrupt or not a JSON object; moved to %s "
                "and defaults are in use. Enter credentials with /setup."
                % (name, bad))
        reset_note = self.reset_note()
        if reset_note:
            self.ui.line("WARNING: " + reset_note)
        if self.migrated:
            self.ui.line("Migrated %s legacy skill record(s) to SKILL.md." % self.migrated)
        if restored:
            self.ui.line(
                "Restored %s message(s) and the saved summary from persistent context."
                % restored
            )
        restored_background = self.restore_background()
        if restored_background is not None:
            views = self.background_views()
            self.ui.line(
                "Restored %s background record(s), including job %s; "
                "AUTO mode continues ready results automatically, otherwise "
                "use /background and /continue or the web console to review."
                % (len(views), restored_background.get("id", "?")))
        restored_schedules = self.restore_schedules()
        if restored_schedules:
            self.ui.line(
                "Restored %s scheduled task(s); use /schedule or the web "
                "Tasks tab to review them." % restored_schedules)
        if recovered:
            self.ui.line("WARNING: previous generated code caused a reset. It is pending, NOT auto-run.")
        self.ui.line("Type /help for commands. Run /setup for first-time configuration.")
        self.boot_network()
        self.start_web()
        while True:
            try:
                self._at_prompt = True
                try:
                    line = self.ui.readline(PROMPT).strip()
                finally:
                    self._at_prompt = False
                if not line:
                    continue
                if line.startswith("/"):
                    exclusive = command_is_exclusive(line)
                    acquired = False
                    if exclusive:
                        if not self.begin_operation("serial"):
                            self.ui.line(
                                "Busy: a web operation is in progress; "
                                "read-only commands remain available."
                            )
                            continue
                        acquired = True
                    try:
                        self.command(line)
                    finally:
                        if acquired:
                            self.end_operation()
                else:
                    try:
                        self.handle_task(line)
                    except (KeyboardInterrupt, LLMStreamCancelled):
                        raise
                    except Exception as exc:
                        self.ui.line(
                            "Error: %s" % self.agent.error_report(exc))
            except KeyboardInterrupt:
                self.ui.line("Input cancelled.")
            except LLMStreamCancelled:
                self.ui.line("Request cancelled.")
            except Exception as exc:
                self.ui.line("Error: %s" % exc)

    def command(self, line):
        parts = line.split()
        command = parts[0].lower()
        args = parts[1:]
        if command == "/help":
            self.ui.line(HELP)
        elif command == "/setup":
            self.configure_wifi()
            self.configure_model()
            if self.config.get("tls_verify"):
                try:
                    os.stat(self.config.get("ca_file"))
                    ca_exists = True
                except OSError:
                    ca_exists = False
                if ca_exists:
                    self.ui.line("A CA bundle is already installed; most users should keep it and answer N.")
                prompt = "CA file exists; replace it?" if ca_exists else "Paste the API CA certificate now?"
                if self.ui.ask_yes_no(prompt, not ca_exists):
                    self.configure_ca()
            self.configure_web_password()
        elif command == "/status":
            self.show_status()
        elif command == "/repl":
            self.enter_maintenance()
        elif command == "/wifi":
            self.configure_wifi()
        elif command == "/model":
            self.configure_model()
        elif command == "/thinking":
            self.configure_thinking(args)
        elif command == "/auto":
            self.configure_auto(args)
        elif command == "/native":
            self.configure_native(args)
        elif command == "/ca":
            self.configure_ca()
        elif command == "/test":
            self.test(args)
        elif command in ("/undo", "/rewind"):
            self.rewind_command(args)
        elif command == "/clear":
            if self.background_active():
                self.ui.line(
                    "Cannot clear while background jobs are running; stop "
                    "them first with /background stop.")
                return
            self.discard_all_backgrounds(record=True)
            try:
                self.background_store.clear()
            except Exception:
                pass
            self.agent.clear()
            self.ui.line("Conversation cleared.")
        elif command == "/history":
            self.show_history()
        elif command == "/context":
            self.show_context()
        elif command == "/compact":
            if args:
                raise ValueError("Usage: /compact")
            if not self.agent.history:
                self.ui.line("Conversation is empty.")
            elif len(self.agent.history) <= 1:
                self.ui.line("Nothing to compact; history has only one message.")
            else:
                self.prepare_cloud()
                self.ui.line("Compacting older history...")
                if self.agent.compact(feed=self.feed):
                    self.show_context()
        elif command == "/summary":
            self.show_summary()
        elif command == "/anchor":
            self.configure_anchor(args)
        elif command == "/memory":
            self.memory_command(args)
        elif command == "/search":
            self.search_command(args)
        elif command == "/http":
            self.http_command(args)
        elif command == "/mcp":
            self.mcp_command(args)
        elif command == "/code":
            self.show_pending()
        elif command == "/run":
            background = False
            note = ""
            if args:
                if args[0].lower() != "bg":
                    raise ValueError("Usage: /run [bg [note]]")
                background = True
                note = " ".join(args[1:]).strip()
            self.run_pending(background=background, note=note)
        elif command == "/continue":
            if len(args) > 1:
                raise ValueError("Usage: /continue [job-id]")
            self.continue_background(args[0] if args else None)
        elif command in ("/background", "/bg"):
            self.background_command(args)
        elif command == "/schedule":
            self.schedule_command(args)
        elif command == "/discard":
            if len(args) > 1:
                raise ValueError("Usage: /discard [background-job-id]")
            job_id = args[0] if args else None
            had_pending = self.agent.has_pending()
            had_background = False
            try:
                if job_id is not None:
                    had_background = self.discard_background(
                        record=True, job_id=job_id)
                elif had_pending:
                    had_background = self.discard_background(record=True)
                else:
                    had_background = bool(
                        self.discard_all_backgrounds(record=True))
            except Exception as exc:
                self.ui.line(str(exc))
                return
            if job_id is None:
                self.agent.discard()
            self.ui.line(
                "Pending item discarded."
                if (had_pending or had_background)
                else "No pending code, skill, or background result.")
        elif command == "/skills":
            self.list_skills()
        elif command == "/skill-show":
            self.show_skill(self.require_name(args))
        elif command == "/skill-delete":
            self.delete_skill(self.require_name(args))
        elif command == "/workspace":
            self.workspace_command(args)
        elif command == "/web":
            self.web_command(args)
        elif command == "/factory-reset":
            self.factory_reset()
        else:
            self.ui.line("Unknown command. Type /help.")

    @staticmethod
    def require_name(args):
        if len(args) != 1:
            raise ValueError("Expected exactly one name")
        return args[0]

    def http_trace(self, message):
        if self.config.get("http_trace"):
            self.ui.line(message)

    def configure_thinking(self, args):
        display = "on" if self.config.get("show_thinking") else "off"
        if not args:
            self.ui.line("Thinking level: %s" % normalize_thinking_level(
                self.config.get("thinking_level"), "high"))
            self.ui.line("Thinking text display: %s" % display)
            self.ui.line("Options: disable, low, high, max")
            self.ui.line("Display: /thinking show on|off")
            self.ui.line("The level is saved and restored after a reboot.")
            return
        requested = args[0].lower()
        if requested in ("show", "display"):
            if len(args) == 1:
                self.ui.line("Thinking text display: %s" % display)
                self.ui.line("Usage: /thinking show on|off")
                return
            if len(args) != 2 or args[1].lower() not in ("on", "off"):
                raise ValueError("Usage: /thinking show on|off")
            enabled = args[1].lower() == "on"
            self.config.set("show_thinking", enabled)
            if enabled:
                self.ui.line("Thinking text display enabled.")
                self.ui.line("Reasoning text will be printed to the serial console.")
            else:
                self.ui.line("Thinking text display disabled.")
                self.ui.line("Reasoning text is hidden; the model result still reports its character count.")
            return
        if len(args) != 1:
            raise ValueError(
                "Usage: /thinking or /thinking <disable|low|high|max> "
                "or /thinking show on|off"
            )
        level = normalize_thinking_level(requested)
        if level is None:
            raise ValueError("Unknown thinking level: %s" % args[0])
        self.config.set("thinking_level", level)
        self.ui.line("Thinking level set to %s." % level)
        if level != "disabled":
            self.ui.line(
                "Reasoning text is %s and request timeout is extended."
                % ("printed" if display == "on" else "hidden")
            )

    def show_model_start(self):
        sink = self.ui.sink()
        if sink is not None:
            sink.model_start()
            return
        live = getattr(self, "live", None)
        if live is not None:
            live.next_turn()
        self._end_stream_sections()
        self._reasoning_stream_chars = 0
        self._reasoning_stream_truncated = False
        if not self.config.get("show_model_meta"):
            return
        self.ui.line("--- model request: thinking=%s stream=%s ---" % (
            self.config.get("thinking_level"), self.config.get("stream", True)))

    def show_reasoning_chunk(self, text):
        if not self.config.get("show_thinking") or not text:
            return
        sink = self.ui.sink()
        if sink is not None:
            sink.reasoning(text)
            return
        live = getattr(self, "live", None)
        if live is not None:
            live.append_reasoning(text)
        limit = self.config.get("thinking_print_limit", 8192)
        if self._reasoning_stream_chars >= limit:
            if not self._reasoning_stream_truncated:
                self.ui.line("\n...[thinking live output truncated]")
                self._reasoning_stream_truncated = True
            return
        if not self._thinking_stream_open:
            self.ui.line("--- thinking (stream) ---")
            self._thinking_stream_open = True
        remaining = limit - self._reasoning_stream_chars
        chunk = text[:remaining]
        if chunk:
            self.ui.write(chunk)
            self._reasoning_stream_chars += len(chunk)
        if len(text) > remaining and not self._reasoning_stream_truncated:
            self.ui.line("\n...[thinking live output truncated]")
            self._reasoning_stream_truncated = True

    def show_content_chunk(self, text):
        if not text:
            return
        sink = self.ui.sink()
        if sink is not None:
            sink.content(text)
            return
        live = getattr(self, "live", None)
        if live is not None:
            live.append_content(text)
        if self._thinking_stream_open:
            self.ui.line("")
            self.ui.line("--- end thinking ---")
            self._thinking_stream_open = False
        if not self._content_stream_open:
            self.ui.line("--- response (stream) ---")
            self._content_stream_open = True
        self.ui.write(text)

    def _end_stream_sections(self):
        if self._thinking_stream_open:
            self.ui.line("")
            self.ui.line("--- end thinking ---")
            self._thinking_stream_open = False
        if self._content_stream_open:
            self.ui.line("")
            self.ui.line("--- end response ---")
            self._content_stream_open = False

    def show_model_result(self, error):
        sink = self.ui.sink()
        if sink is not None:
            sink.model_result(error, self.llm)
            return
        self._end_stream_sections()
        if not self.config.get("show_model_meta") and not error:
            return
        reasoning = getattr(self.llm, "last_reasoning", "")
        reasoning_chars = getattr(self.llm, "last_reasoning_chars", len(reasoning))
        finish = getattr(self.llm, "last_finish_reason", None)
        elapsed = getattr(self.llm, "last_elapsed_ms", 0)
        content_chars = getattr(self.llm, "last_content_chars", 0)
        response_chars = getattr(self.llm, "last_response_chars", 0)
        timeout_ms = getattr(self.llm, "last_timeout_ms", 0)
        idle_timeout_ms = getattr(self.llm, "last_idle_timeout_ms", 0)
        event_timeout_ms = getattr(self.llm, "last_event_idle_timeout_ms", 0)
        headers_ms = getattr(self.llm, "last_headers_ms", 0)
        first_token_ms = getattr(self.llm, "last_first_token_ms", 0)
        token_count = getattr(self.llm, "last_token_count", 0)
        max_gap_ms = getattr(self.llm, "last_max_gap_ms", 0)
        tail_gap_ms = getattr(self.llm, "last_tail_gap_ms", 0)
        streamed = getattr(self.llm, "last_streamed", False)
        input_tokens = getattr(self.llm, "last_input_tokens", 0)
        output_tokens = getattr(self.llm, "last_output_tokens", 0)
        cache_read = getattr(self.llm, "last_cache_read_tokens", 0)
        cache_write = getattr(self.llm, "last_cache_creation_tokens", 0)
        status = "error" if error else "ok"
        self.ui.line("--- model result: status=%s stream=%s finish=%s elapsed=%sms "
                     "header_timeout=%sms idle=%sms event_idle=%sms | "
                     "headers=%sms first_token=%sms chunks=%s max_gap=%sms "
                     "tail_gap=%sms | reasoning=%s chars content=%s chars body=%s chars "
                     "| tokens in/out=%s/%s cache read/write=%s/%s ---" % (
                         status, streamed, finish, elapsed, timeout_ms,
                         idle_timeout_ms, event_timeout_ms,
                         headers_ms, first_token_ms, token_count, max_gap_ms,
                         tail_gap_ms, reasoning_chars, content_chars, response_chars,
                         input_tokens, output_tokens, cache_read, cache_write))
        if error:
            self.ui.line("model error: %s" % error)
        configured_level = getattr(self.llm, "last_thinking_configured", "")
        if getattr(self.llm, "last_thinking_overridden", False):
            self.ui.line(
                "thinking: configured=%s, this request used=%s"
                % (configured_level, getattr(
                    self.llm, "last_thinking_level", "disabled")))
        if (not error
                and getattr(self.llm, "last_thinking_level", "disabled")
                != "disabled"
                and reasoning_chars == 0
                and str(self.config.get("model", "")).lower().startswith(
                    "deepseek")):
            self.ui.line(
                "thinking: %s requested but the model returned no reasoning "
                "text; the provider may ignore thinking for this model."
                % getattr(self.llm, "last_thinking_level", ""))
        if self.config.get("show_thinking") and not streamed:
            self.ui.line("--- thinking ---")
            limit = self.config.get("thinking_print_limit")
            if reasoning:
                text = reasoning if len(reasoning) <= limit else reasoning[:limit] + "\n...[thinking truncated]"
                self.ui.line(text)
            else:
                self.ui.line("<empty>")
            self.ui.line("--- end thinking ---")

    def enter_maintenance(self):
        if self.background_active():
            self.ui.line(
                "Stop background jobs before entering maintenance mode.")
            return
        if not self.ui.ask_yes_no("Reset into maintenance REPL without starting the agent?", False):
            return
        write_text(join_path(self.config.root, "maintenance.flag"), "deployment\n")
        self.ui.line("Maintenance flag saved. Resetting; the app will stay stopped for deployment.")
        self.supervisor.feed()
        import machine
        machine.reset()

    def factory_reset(self):
        if self.background_active():
            self.ui.line(
                "Stop background jobs before resetting the device.")
            return
        self.ui.line("Factory reset deletes all user-defined data and reboots:")
        self.ui.line("  config.json, secrets.json, MEMORY.md, recovery files,")
        self.ui.line("  /skills, legacy /tools, /workspace and the conversation.")
        self.ui.line("Firmware, boot files and the public CA bundle are kept.")
        if not self.ui.ask_yes_no("Delete all user-defined data?", False):
            return
        if self.ui.readline("Type RESET to confirm: ").strip() != "RESET":
            self.ui.line("Factory reset cancelled.")
            return
        removed = self.factory_reset_data()
        self.ui.line("Deleted: %s" % (
            ", ".join(removed) if removed else "(no user files found)"))
        self.ui.line("Rebooting...")
        self.supervisor.feed()
        import machine
        machine.reset()

    def _ap_settings(self):
        ssid = self.network.ap_ssid(self.config.get("ap_ssid_prefix", "ESP32-Harness"))
        password = self.config.secret("ap_password")
        return ssid, password

    def start_setup_ap(self):
        status = self.network.status()
        if status.get("ap_active"):
            return status
        ssid, password = self._ap_settings()
        return self.network.start_ap(
            ssid, password, channel=self.config.get("ap_channel", 6)
        )

    def boot_network(self):
        if not self.config.get("web_enabled", True):
            self._network_ready = True
            return
        ssid = self.config.secret("wifi_ssid")
        password = self.config.secret("wifi_password")
        password_set = self.web_password_set()
        if not ssid:
            try:
                self.start_setup_ap()
            except Exception as exc:
                self.ui.line("AP start failed: %s" % exc)
            self._network_ready = True
            return
        if not password_set:
            try:
                self.start_setup_ap()
            except Exception as exc:
                self.ui.line("AP start failed: %s" % exc)
        boot_timeout = min(
            int(self.config.get("wifi_timeout", 25)),
            int(self.config.get("web_boot_timeout_s", 10)),
        )
        self.ui.line("Connecting to Wi-Fi '%s'..." % ssid)
        try:
            status = self.network.connect(
                ssid, password, timeout=boot_timeout, force=False,
                grace_ms=self.config.get("ap_grace_ms", 300000) if password_set else None,
            )
            self.ui.line("Wi-Fi connected: %s" % status.get("sta_ip", ""))
            self.time_sync.maybe_sync()
        except Exception as exc:
            self.ui.line("Wi-Fi connection failed: %s" % exc)
            if not self.network.status().get("ap_active"):
                try:
                    self.start_setup_ap()
                except Exception as ap_exc:
                    self.ui.line("AP start failed: %s" % ap_exc)
        self._network_ready = True

    def web_password_set(self):
        return bool(
            self.config.secret("web_password_hash")
            and self.config.secret("web_password_salt")
        )

    def _web_auth(self):
        if self.web_auth is None:
            from .webauth import WebAuth
            self.web_auth = WebAuth(self.config)
        return self.web_auth

    def start_web(self, force=False):
        if not force and not self.config.get("web_enabled", True):
            return False
        try:
            from .web import WebServer
            from .webapp import WebApp
            auth = self._web_auth()
            if self.web_app is None:
                self.web_app = WebApp(self, auth)
            if self.web is None:
                self.web = WebServer(
                    self.web_app,
                    port=int(self.config.get("web_port", 80)),
                )
            if not self.web.start():
                self.web_error = self.web.error or "web server did not start"
                self.ui.line("Web console failed to start: %s" % self.web_error)
                return False
            self.web_error = ""
            return True
        except Exception as exc:
            self.web_error = str(exc)
            self.ui.line("Web console unavailable: %s" % exc)
            return False

    def web_urls(self):
        status = self.network.status()
        port = int(self.config.get("web_port", 80))
        suffix = "" if port == 80 else ":%s" % port
        urls = []
        if status.get("sta_ip"):
            urls.append("http://%s%s/" % (status["sta_ip"], suffix))
        if status.get("ap_active") and status.get("ap_ip"):
            urls.append("http://%s%s/" % (status["ap_ip"], suffix))
        return urls

    def tick(self):
        """Compatibility hook for the web thread and host tests.

        The web server calls this after accept timeouts and requests, but
        network maintenance now runs from ``idle()`` on the serial main
        thread. Keeping this hook off the web thread means a blocking Wi-Fi
        reconnect can no longer freeze the HTTP accept loop.
        """
        if self.on_main_thread():
            self.service_network()

    def has_pending_serial_input(self):
        serial = getattr(self, "_serial_ui", None)
        check = getattr(serial, "has_pending_input", None)
        if check is None:
            return False
        try:
            return bool(check())
        except Exception:
            return False

    def service_network(self, force=False):
        if not getattr(self, "_network_ready", False):
            return
        if not self.on_main_thread():
            return
        now = _ticks_ms()
        last = getattr(self, "_network_service_at", None)
        if (not force and last is not None
                and _ticks_diff(now, last) < 1000):
            return
        self._network_service_at = now
        # A complete command or even a partial line already in the serial
        # buffer must be consumed before a reconnect can block readline().
        if not force and self.has_pending_serial_input():
            return
        try:
            if self.pending_wifi is not None and not self.is_busy():
                if self.begin_operation("wifi"):
                    ssid, password = self.pending_wifi
                    self.pending_wifi = None
                    try:
                        self.network.connect(
                            ssid, password,
                            timeout=self.config.get("wifi_timeout", 25),
                            force=True,
                            grace_ms=self.config.get("ap_grace_ms", 300000),
                        )
                    except Exception as exc:
                        self.queue_notice("Wi-Fi connection failed: %s" % exc)
                    finally:
                        self.end_operation()
            if (not self.is_busy()
                    and getattr(self, "main_request", None) is None
                    and self.config.get("ap_fallback_enabled", True)):
                if self.begin_operation("wifi-maintain"):
                    try:
                        # A handoff may have been queued without the turn
                        # lock (defensive: all current web callers hold it).
                        # Never start a blocking reconnect in front of it.
                        if getattr(self, "main_request", None) is not None:
                            return
                        ssid = self.config.secret("wifi_ssid")
                        password = self.config.secret("wifi_password")
                        ap_ssid, ap_password = self._ap_settings()
                        self.network.maintain(
                            ssid, password, ap_ssid, ap_password,
                            grace_ms=self.config.get("ap_grace_ms", 300000),
                            password_set=self.web_password_set(),
                            enabled=True,
                            lost_grace_ms=self.config.get(
                                "wifi_lost_grace_ms", 30000),
                            reconnect_interval=self.config.get(
                                "wifi_reconnect_interval", 60000),
                            # Keep this below run_on_main()'s 10-second
                            # acceptance window. The default is 5 seconds;
                            # disconnect/retry overhead is still bounded by
                            # the surrounding operation.
                            timeout=min(
                                int(self.config.get(
                                    "wifi_maintain_timeout_s", 5)),
                                int(self.config.get("wifi_timeout", 25)),
                                int(self.config.get(
                                    "web_boot_timeout_s", 10)),
                            ),
                            channel=self.config.get("ap_channel", 6),
                            # The recovery AP only serves the web console.
                            ap_enabled=bool(
                                self.config.get("web_enabled", True)),
                        )
                    finally:
                        self.end_operation()
            # NTP is a blocking network exchange. Hold the operation lock so
            # a web turn cannot start and then time out waiting for the main
            # thread to accept run_on_main(); it will get a clean busy 409.
            # begin_operation() also returns False while a background job is
            # active, deferring NTP instead of stretching the idle hook.
            if (not self.is_turn_busy()
                    and not self.has_pending_serial_input()):
                if self.begin_operation("ntp"):
                    try:
                        self.time_sync.maybe_sync()
                    finally:
                        self.end_operation()
        except Exception as exc:
            text = str(exc)
            last_error = getattr(self, "_network_service_error_at", None)
            if (last_error is None
                    or text != getattr(
                        self, "_network_service_error_text", "")
                    or _ticks_diff(now, last_error) >= 60000):
                self._network_service_error_at = now
                self._network_service_error_text = text
                self.queue_notice("Network maintenance failed: %s" % text)

    def show_web_status(self):
        status = self.network.status()
        self.ui.line("Web console: %s" % (
            "enabled" if self.config.get("web_enabled", True) else "disabled"))
        self.ui.line("  port: %s; server: %s" % (
            self.config.get("web_port", 80),
            "running" if self.web is not None and self.web.alive else "stopped"))
        if self.web_error:
            self.ui.line("  error: %s" % self.web_error)
        sta_text = status.get("sta_ip", "") or "-"
        if status.get("sta_ssid"):
            sta_text = "%s (%s)" % (sta_text, status["sta_ssid"])
        self.ui.line("  mode: %s; STA: %s; AP: %s" % (
            status.get("mode", "off"), sta_text,
            status.get("ap_ip", "") or "-"))
        for url in self.web_urls():
            self.ui.line("  URL: %s" % url)
        self.ui.line("  admin password: %s; AP password: %s; sessions: %s" % (
            "set" if self.web_password_set() else "not set",
            "set" if self.config.secret("ap_password") else "not set",
            self.web_auth.session_count() if self.web_auth is not None else 0))
        if status.get("ap_active") and status.get("ap_ssid"):
            self.ui.line("  AP SSID: %s" % status["ap_ssid"])
            remaining = int(status.get("ap_off_in_s") or 0)
            if remaining > 0:
                self.ui.line("  AP closes in: %s s" % remaining)

    def web_command(self, args):
        if not args:
            self.show_web_status()
            return
        if args[0].lower() != "reset-password":
            raise ValueError("Usage: /web or /web reset-password")
        if not self.ui.ask_yes_no(
                "Reset the web admin password and start the setup AP?", False):
            self.ui.line("Web password reset cancelled.")
            return
        self._web_auth().clear_password()
        if not self.config.get("web_enabled", True):
            self.config.set("web_enabled", True)
        self.start_web(force=True)
        try:
            self.start_setup_ap()
        except Exception as exc:
            self.ui.line("AP start failed: %s" % exc)
        self.ui.line("Web admin password cleared.")
        for url in self.web_urls():
            self.ui.line("Setup URL: %s" % url)
        if self.network.status().get("ap_ssid"):
            self.ui.line("AP SSID: %s" % self.network.status()["ap_ssid"])
            if self.config.secret("ap_password") == "esp32setup":
                self.ui.line("AP password: esp32setup (default)")
            else:
                self.ui.line("AP password: configured")

    def configure_web_password(self):
        if not self.config.get("web_enabled", True):
            return
        if self.web_password_set():
            return
        if not self.ui.ask_yes_no("Set a web admin password now?", True):
            return
        first = self.ui.readline("Web admin password (8-128 chars): ", secret=True)
        second = self.ui.readline("Repeat web admin password: ", secret=True)
        if first != second:
            self.ui.line("Passwords do not match; web password unchanged.")
            return
        try:
            self._web_auth().set_password(first)
            self.ui.line("Web admin password saved.")
        except Exception as exc:
            self.ui.line("Web password was not saved: %s" % exc)

    def prepare_network(self):
        self.config.validate_wifi()
        self.network.connect(
            self.config.secret("wifi_ssid"),
            self.config.secret("wifi_password"),
            self.config.get("wifi_timeout"),
            grace_ms=self.config.get("ap_grace_ms", 300000),
        )
        self.time_sync.maybe_sync()
        if self.config.get("tls_verify") and not self.network.time_is_valid():
            raise RuntimeError(
                "NTP synchronization failed: %s"
                % (self.time_sync.last_error or "RTC time is not valid"))

    def prepare_cloud(self):
        self.prepare_network()
        self.config.validate_model()

    def handle_task(self, text):
        if not self.begin_operation("serial", turn=True):
            self.ui.line(
                "Busy: a web operation is in progress; "
                "read-only commands remain available."
            )
            return
        try:
            self._handle_task(text)
        finally:
            self.end_operation()

    def _handle_task(self, text):
        self.prepare_for_new_turn()
        self.prepare_cloud()
        explanation, has_code = self.agent.ask(text)
        auto = bool(has_code and self.config.get("auto_run"))
        if auto and not auto_source_is_safe(self.agent.pending_source):
            self.ui.line(
                "Auto-run blocked: generated code contains an obvious indefinite loop; "
                "review it and use /run if intended."
            )
            auto = False
        self.show_response(explanation, has_code, auto=auto)
        if auto:
            self.run_pending(auto=True)

    def show_response(self, explanation, has_code, auto=False):
        streamed = self.agent.last_streamed
        if explanation and not streamed:
            live = getattr(self, "live", None)
            if live is not None:
                live.append_content(explanation)
            self.ui.line(explanation)
        question = getattr(self.agent, "pending_question", None)
        if question is not None:
            self.ui.line(format_question(question))
            return
        if self.agent.pending_skill is not None:
            self.offer_pending_skill()
        elif has_code:
            if auto:
                self.ui.line("--- code received; auto-run enabled ---")
            elif streamed:
                self.ui.line("--- code received; use /run to confirm or /discard to reject it ---")
            else:
                self.show_pending()
                self.ui.line("Review the code, then use /run to confirm or /discard to reject it.")

    def offer_pending_skill(self):
        proposal = self.agent.pending_skill
        if proposal is None:
            return
        self.ui.line("--- proposed skill: %s ---" % proposal["name"])
        self.ui.line("description: %s" % proposal.get("description", ""))
        self.ui.line("--- SKILL.md ---")
        self.ui.line(proposal.get("body", ""))
        self.ui.line("--- end SKILL.md ---")
        if self.unattended_turn():
            # AUTO continuation and scheduled prompt turns run on the serial
            # main thread even when no terminal user is present. Blocking here
            # would hold the turn lock until someone answers; leave the
            # proposal for /code or the web UI.
            self.ui.line(
                "Skill proposal is pending; save or discard it from the web "
                "console, or use /code on the serial console.")
            return
        if self.ui.ask_yes_no(
            "Save skill '%s' to /skills/%s/SKILL.md?" % (
                proposal["name"], proposal["name"]),
            False,
        ):
            metadata = self.agent.commit_pending_skill()
            self.ui.line("Saved skill '%s' (%s chars)." % (
                proposal["name"], metadata.get("chars", 0)))
        else:
            self.agent.discard_pending_skill()
            self.ui.line("Skill proposal discarded.")

    @staticmethod
    def _timeout_label(timeout):
        return "infinite" if timeout == 0 else "%ss" % timeout

    def show_pending(self):
        sink = self.ui.sink()
        if sink is not None:
            if self.agent.pending_source is not None:
                timeout = self.agent.pending_timeout
                if timeout is None:
                    timeout = self.config.get("code_timeout_s", 20)
                sink.line("timeout=%s" % self._timeout_label(timeout))
                sink.line(self.agent.pending_source)
            elif self.agent.pending_skill is not None:
                sink.line("Pending skill: %s" % self.agent.pending_skill.get("name", "?"))
            else:
                sink.line("No pending code.")
            return
        if self.agent.pending_source is None:
            if self.agent.pending_skill is not None:
                self.offer_pending_skill()
                return
            self.ui.line("No pending code.")
            return
        timeout = self.agent.pending_timeout
        if timeout is None:
            timeout = self.config.get("code_timeout_s", 20)
        self.ui.line("--- pending MicroPython (timeout=%s) ---"
                     % self._timeout_label(timeout))
        self.ui.line(self.agent.pending_source)
        self.ui.line("--- end code ---")

    def run_pending(self, auto=False, background=False, note=""):
        if self.agent.pending_source is None:
            self.ui.line("No pending code.")
            return
        if not auto and not self.ui.ask_yes_no("Execute this code locally on ESP32?", False):
            self.ui.line("Execution cancelled; code remains pending.")
            return
        if not auto_source_is_safe(self.agent.pending_source):
            self.ui.line(
                "WARNING: this code contains an obvious indefinite loop. "
                "The cooperative timeout should stop it, but code that bypasses "
                "all hooks may still trigger the watchdog."
            )
        if background:
            try:
                job = self.start_background(
                    auto=auto, driver="serial", note=note)
            except Exception as exc:
                self.ui.line("Could not start background execution: %s" % exc)
                return
            self.ui.line(
                "Background job #%s started (%s). Conversation is released; "
                "use /background to list jobs and /continue %s when it finishes."
                % (job.get("id", "?"), job.get("phase", "?"), job.get("id", "?")))
            return
        result = self.agent.execute_pending(self.executor)
        self.show_result(result)
        self._show_interrupted_effects(result)
        if self.agent.recovered_execution:
            self.ui.line("Recovered code executed; automatic feedback skipped because the original task context is unavailable.")
            return
        if not self.config.get("auto_feedback"):
            return
        self._feedback_loop(auto)

    def _feedback_loop(self, auto):
        while True:
            if not self.agent.can_continue():
                self.ui.line(
                    "Maximum automatic feedback turns reached; waiting for a new task. "
                    "Use /auto turns N to raise max_turns."
                )
                effects = self.agent.turn_effects_summary()
                if effects:
                    self.ui.line("Side effects this turn:")
                    self.ui.line(effects)
                return
            self.ui.line("Sending bounded execution result to the model...")
            self.prepare_cloud()
            explanation, has_code = self.agent.continue_feedback()
            auto_code = bool(auto and self.config.get("auto_run") and has_code)
            if auto_code and not auto_source_is_safe(self.agent.pending_source):
                self.ui.line(
                    "Auto-run blocked: repaired code contains an obvious indefinite loop; "
                    "review it and use /run if intended."
                )
                auto_code = False
            self.show_response(explanation, has_code, auto=auto_code)
            if not auto_code:
                return
            result = self.agent.execute_pending(self.executor)
            self.show_result(result)
            self._show_interrupted_effects(result)
            if self.agent.recovered_execution:
                self.ui.line("Recovered code executed; automatic feedback skipped because the original task context is unavailable.")
                return

    def background_command(self, args):
        action = args[0].lower() if args else "list"
        if action in ("list", "ls"):
            for line in self.background_summary_lines():
                self.ui.line(line)
            return
        if action in ("status", "show"):
            if len(args) < 2:
                for line in self.background_summary_lines():
                    self.ui.line(line)
                return
            view = self.background_view(args[1])
            if view.get("phase", "none") == "none":
                self.ui.line("No background job #%s." % args[1])
                return
            self.ui.line("Background job #%s: %s" % (
                view.get("id"), view.get("phase")))
            self.ui.line("note: %s" % (view.get("note") or "<none>"))
            self.ui.line("task: %s" % (view.get("task") or "<unknown>"))
            self.ui.line("elapsed_ms: %s; timeout: %s; driver: %s; source: %s chars" % (
                view.get("elapsed_ms", 0),
                BackgroundPool.timeout_label(view.get("timeout_s")),
                view.get("driver") or "-", view.get("source_chars", 0)))
            self.ui.line(
                "stop_requested: %s; stopped_by_request: %s; stop_reason: %s"
                % (bool(view.get("stop_requested")),
                   bool(view.get("stopped_by_request")),
                   view.get("stop_reason") or "<none>"))
            result = view.get("result")
            if isinstance(result, dict):
                if result.get("cancelled"):
                    status = "cancelled"
                elif result.get("timed_out"):
                    status = "timeout"
                elif result.get("ok"):
                    status = "ok"
                else:
                    status = "error"
                self.ui.line("result: %s (%sms)" % (
                    status, result.get("elapsed_ms", 0)))
                output = result.get("output") or ""
                if output:
                    self.ui.line("--- output tail ---")
                    self.ui.line(output[-2000:])
                if result.get("error"):
                    self.ui.line("error: %s" % result["error"][:500])
            if view.get("error"):
                self.ui.line("error: %s" % view["error"][:500])
            return
        if action in ("stop", "cancel", "stopdiscard", "stop-discard",
                      "stop_discard"):
            discard = action != "stop" and action != "cancel"
            job_id = args[1] if len(args) > 1 else None
            target = self.background_view(job_id) if job_id is not None else None
            if target is not None and target.get("phase") == "none":
                self.ui.line("No background job #%s." % job_id)
                return
            count = self.stop_background(
                "requested from serial", job_id=job_id, discard=discard)
            if count:
                self.ui.line(
                    "Stop%s requested for %s background job(s); it takes "
                    "effect at the next cooperative checkpoint.%s"
                    % (" and discard" if discard else "", count,
                       " Results will be dropped." if discard else ""))
            else:
                self.ui.line("No running background job to stop.")
            return
        if action == "note":
            if len(args) < 3:
                raise ValueError("Usage: /background note ID TEXT")
            job = self.backgrounds.note(args[1], " ".join(args[2:]))
            self.ui.line("Background job #%s note: %s" % (
                job.get("id"), job.get("note")))
            return
        if action in ("discardall", "discard-all", "discard_all"):
            count = self.discard_all_backgrounds(record=True)
            if count:
                self.ui.line(
                    "Discarded %s finished background result(s)." % count)
            else:
                self.ui.line("No finished background result to discard.")
            return
        if action == "discard":
            if len(args) == 2 and args[1].lower() == "all":
                count = self.discard_all_backgrounds(record=True)
                if count:
                    self.ui.line(
                        "Discarded %s finished background result(s)." % count)
                else:
                    self.ui.line("No finished background result to discard.")
                return
            if len(args) != 2:
                raise ValueError("Usage: /background discard ID|all")
            if self.discard_background(record=True, job_id=args[1]):
                self.ui.line("Background job #%s discarded." % args[1])
            return
        raise ValueError(
            "Usage: /background [list|status ID|stop [ID]|stopdiscard [ID]|"
            "note ID TEXT|discard ID|all|discardall]")

    def schedule_command(self, args):
        action = args[0].lower() if args else "list"
        if action in ("list", "ls"):
            for line in self.schedule_summary_lines():
                self.ui.line(line)
            return
        if action in ("status", "show"):
            if len(args) < 2:
                for line in self.schedule_summary_lines():
                    self.ui.line(line)
                return
            text = self.schedules.format_task(args[1], full=True)
            if text is None:
                self.ui.line("No scheduled task #%s." % args[1])
                return
            for line in text.split("\n"):
                self.ui.line(line)
            return
        if action in ("run", "enable", "disable", "delete"):
            if len(args) != 2:
                raise ValueError("Usage: /schedule %s ID" % action)
            task_id = args[1]
            view = self.schedule_view(task_id)
            if view is None:
                self.ui.line("No scheduled task #%s." % task_id)
                return
            if action == "run":
                self.request_schedule_run(task_id)
                self.ui.line(
                    "Scheduled task #%s queued; it runs when the device is "
                    "idle and the RTC is valid." % task_id)
                return
            if action == "enable":
                self.set_schedule_enabled(task_id, True)
                self.ui.line("Scheduled task #%s enabled." % task_id)
                return
            if action == "disable":
                self.set_schedule_enabled(task_id, False)
                self.ui.line("Scheduled task #%s disabled." % task_id)
                return
            if not self.ui.ask_yes_no(
                    "Delete scheduled task #%s '%s'?" % (
                        task_id, view.get("name", "")), False):
                self.ui.line("Scheduled task deletion cancelled.")
                return
            self.delete_schedule(task_id)
            self.ui.line("Scheduled task #%s deleted." % task_id)
            return
        raise ValueError(
            "Usage: /schedule [list|status ID|run ID|enable ID|disable ID|"
            "delete ID]")

    def continue_background(self, job_id=None):
        job = None
        if job_id is not None and self.backgrounds is not None:
            job = self.backgrounds.get(job_id)
            if job is None:
                self.ui.line("No background job #%s." % job_id)
                return
        elif self.backgrounds is not None:
            ready = self.backgrounds.ready_jobs()
            job = ready[0] if ready else self.backgrounds.primary()
        if job is None:
            self.ui.line("No background result to continue.")
            return
        phase = job.get("phase")
        if phase in ("queued", "running"):
            self.ui.line("Background execution is still running; wait for it to finish.")
            return
        if phase == "error":
            self.ui.line("Background execution #%s failed: %s" % (
                job.get("id", "?"), job.get("error") or "unknown error"))
            try:
                self.discard_background(job_id=job.get("id"))
            except Exception:
                pass
            return
        try:
            job = self.take_background_result(job_id=job.get("id"))
        except Exception as exc:
            self.ui.line("Could not continue: %s" % exc)
            return
        result = job.get("result")
        if result is None:
            self.ui.line("The background result is unavailable.")
            return
        self.show_result(result)
        self._show_interrupted_effects(result)
        if job.get("recovered"):
            self.ui.line(
                "Recovered code executed; automatic feedback skipped because "
                "the original task context is unavailable.")
            return
        if not self.config.get("auto_feedback"):
            return
        self._feedback_loop(bool(job.get("auto")))

    def rewind_command(self, args):
        count = 1
        if args:
            if len(args) != 1:
                raise ValueError("Usage: /undo [number]")
            try:
                count = int(args[0])
            except ValueError:
                raise ValueError("Usage: /undo [number]")
        blocker = self.context_edit_blocker()
        if blocker:
            self.ui.line(blocker)
            return
        ready = self.background_ready_jobs()
        if ready:
            ids = ", ".join("#%s" % job.get("id", "?") for job in ready)
            if not self.ui.ask_yes_no(
                    "Rewind will discard finished background result(s) %s. "
                    "Continue?" % ids, False):
                return
        if self.backgrounds is not None:
            try:
                self.discard_all_backgrounds(record=False)
            except Exception:
                pass
        try:
            index = self.agent.find_user_index(count)
            target = self.agent.history[index].get("content", "")
            removed = self.agent.rewind_to(index)
        except AgentError as exc:
            self.ui.line(str(exc))
            return
        preview = target.replace("\n", " ")
        if len(preview) > 80:
            preview = preview[:77] + "..."
        self.ui.line(
            "Rewound context to before: \"%s\" (removed %s message(s); %s remain)."
            % (preview, removed, len(self.agent.history)))

    def _show_interrupted_effects(self, result):
        if not (getattr(result, "timed_out", False)
                or getattr(result, "cancelled", False)):
            return
        effects = self.agent.turn_effects_summary()
        if effects:
            self.ui.line("Side effects this turn:")
            self.ui.line(effects)

    def show_result(self, result):
        sink = self.ui.sink()
        if sink is not None:
            sink.execution(result)
            return
        # The background card (web) or serial output already shows this
        # result. Do not also inject an execution event into the AUTO live
        # stream: that produced a second "background finished" card before
        # the streamed reply.
        self.ui.line("--- execution: %s (%s ms) ---" % (
            "TIMEOUT" if result.timed_out else ("OK" if result.ok else "ERROR"),
            result.elapsed_ms))
        if result.output and not result.live:
            self.ui.line(result.output)
        if result.error:
            self.ui.line(result.error)

    def configure_auto(self, args):
        run = bool(self.config.get("auto_run"))
        if not args:
            self.show_auto(run)
            return
        if len(args) == 1 and args[0].lower() in ("on", "off"):
            run = args[0].lower() == "on"
            self.config.set("auto_run", run)
        elif len(args) == 2 and args[0].lower() == "run" and args[1].lower() in ("on", "off"):
            run = args[1].lower() == "on"
            self.config.set("auto_run", run)
        elif len(args) == 2 and args[0].lower() in ("turns", "max"):
            try:
                turns = int(args[1])
            except (TypeError, ValueError):
                raise ValueError("Feedback turns must be an integer")
            if turns < 1 or turns > 128:
                raise ValueError("Feedback turns must be between 1 and 128")
            self.config.set("max_turns", turns)
            self.ui.line("Maximum automatic feedback turns: %s" % turns)
            return
        else:
            raise ValueError(
                "Usage: /auto [on|off], /auto run <on|off>, or /auto turns <1-128>"
            )
        self.show_auto(run)
        if run:
            self.ui.line(
                "WARNING: auto mode executes generated code without per-action "
                "confirmation. Use only in a trusted session."
            )

    def configure_native(self, args):
        enabled = bool(self.config.get("native_tools", True))
        if not args:
            self.ui.line("Native function calling: %s" % (
                "on" if enabled else "off"))
            return
        if len(args) != 1 or args[0].lower() not in ("on", "off"):
            raise ValueError("Usage: /native [on|off]")
        enabled = args[0].lower() == "on"
        self.config.set("native_tools", enabled)
        self.agent._native_tools_failed = False
        self.agent._system_tokens = None
        self.agent._system_tokens_at = None
        self.ui.line("Native function calling: %s" % (
            "on" if enabled else "off"))

    def show_auto(self, run):
        self.ui.line("Auto mode: %s" % ("on" if run else "off"))
        self.ui.line("  auto-run generated code: %s" % ("on" if run else "off"))
        self.ui.line("  max automatic feedback turns: %s" % self.config.get("max_turns", 64))

    def show_workspace_summary(self):
        summary = self.workspace.summary()
        self.ui.line("Workspace: %s" % summary["root"])
        self.ui.line("  files: %s; chars: %s" % (
            summary["files"], summary["chars"]))
        self.ui.line("  tmp: %s files, %s chars" % (
            summary["tmp_files"], summary["tmp_chars"]))

    def confirm_workspace_run(self, path, source):
        sink = self.ui.sink()
        if sink is not None:
            sink.notice(
                "Workspace script execution requires serial confirmation "
                "or auto_run; request cancelled."
            )
            return False
        if self.unattended_turn():
            # Scheduled prompt tasks and AUTO continuation can run without a
            # terminal user. Do not block on a serial prompt; the model gets a
            # cancelled tool result and can report it.
            self.ui.line(
                "Workspace script '%s' requires confirmation; run it from "
                "the serial console later or enable auto_run." % path)
            return False
        self.ui.line("--- workspace script: %s ---" % path)
        self.ui.line(source)
        self.ui.line("--- end workspace script ---")
        if not auto_source_is_safe(source):
            self.ui.line(
                "WARNING: script contains an obvious indefinite loop; "
                "cooperative timeout should stop it, but code that bypasses "
                "hooks may trigger the watchdog."
            )
        return self.ui.ask_yes_no(
            "Execute workspace script '%s' locally?" % path, False
        )

    def confirm_mcp_call(self, server, tool, args):
        sink = self.ui.sink()
        if sink is not None:
            sink.notice(
                "MCP tool '%s' requires confirmation. Enable auto for server "
                "'%s' or run it from the serial console." % (tool, server)
            )
            return False
        if self.unattended_turn():
            # Automatic continuation and scheduled prompt turns may run
            # without a terminal user. Do not block the main thread waiting for
            # an answer.
            self.ui.line(
                "MCP tool '%s' requires confirmation; enable auto for server "
                "'%s' or run it from the serial console later." % (
                    tool, server))
            return False
        self.ui.line("--- MCP tool call: %s (server %s) ---" % (tool, server))
        self.ui.line(json.dumps(args or {}))
        return self.ui.ask_yes_no("Execute this remote MCP tool?", False)

    def show_mcp(self):
        status = self.mcp.status()
        self.ui.line("MCP: %s; loaded=%s; tools=%s" % (
            "enabled" if status["enabled"] else "disabled",
            status["loaded"], status["tools"]))
        servers = status["servers"]
        if not servers:
            self.ui.line(
                "No MCP servers configured. Use /mcp add <name> <url> "
                "[Header=Value ...]"
            )
            return
        for server in servers:
            self.ui.line(
                "- %s: %s; enabled=%s auto=%s timeout=%ss protocol=%s headers=%s"
                % (
                    server["name"], server["url"],
                    server["enabled"], server["auto"],
                    server["timeout_s"], server["protocol"],
                    ",".join(server.get("header_names") or []) or "none",
                )
            )
        if status["errors"]:
            self.ui.line("MCP errors:")
            for name in status["errors"]:
                self.ui.line("  %s: %s" % (name, status["errors"][name]))
        if status["tool_names"]:
            self.ui.line("Loaded tools:")
            for name in status["tool_names"]:
                self.ui.line("  " + name)

    def _mcp_servers(self):
        return self.mcp_store.load()

    @staticmethod
    def _mcp_find(servers, name):
        for server in servers:
            if server["name"] == name:
                return server
        raise ValueError("Unknown MCP server: %s" % name)

    def mcp_command(self, args):
        if not args or args[0].lower() in ("list", "status"):
            self.show_mcp()
            return
        action = args[0].lower()
        if action == "refresh":
            self.ui.line("Refreshing MCP servers...")
            self.mcp.refresh()
            self.show_mcp()
            return
        if action == "tools":
            self.mcp.ensure_loaded()
            status = self.mcp.status()
            selected = args[1].lower() if len(args) > 1 else ""
            for tool in self.mcp.tools:
                if selected and tool["server"] != selected:
                    continue
                self.ui.line("- %s: %s" % (
                    tool["exposed"], tool["description"] or "<no description>"))
            if not self.mcp.tools:
                self.ui.line("No MCP tools loaded.")
            if status["errors"]:
                for name in status["errors"]:
                    self.ui.line("MCP error %s: %s" % (name, status["errors"][name]))
            return
        if action == "add":
            if len(args) < 3:
                raise ValueError(
                    "Usage: /mcp add <name> <url> [Header=Value ...]")
            name = args[1].lower()
            url = args[2]
            servers = self._mcp_servers()
            for server in servers:
                if server["name"] == name:
                    raise ValueError("MCP server already exists: %s" % name)
            headers = {}
            index = 3
            while index < len(args):
                token = args[index]
                if "=" not in token:
                    raise ValueError("MCP header must be Header=Value")
                key, value = token.split("=", 1)
                while (index + 1 < len(args) and "=" not in args[index + 1]):
                    index += 1
                    value += " " + args[index]
                headers[key] = value
                index += 1
            servers.append({
                "name": name, "url": url, "headers": headers,
                "enabled": True, "auto": False,
                "timeout_s": self.config.get("mcp_timeout_s", 60),
                "protocol": "auto",
            })
            self.mcp_store.save(servers)
            self.mcp.reload()
            self.ui.line("MCP server saved. Use /mcp refresh to load tools.")
            self.show_mcp()
            return
        if action == "remove":
            if len(args) != 2:
                raise ValueError("Usage: /mcp remove <name>")
            name = args[1].lower()
            servers = [server for server in self._mcp_servers()
                       if server["name"] != name]
            self.mcp_store.save(servers)
            self.mcp.reload()
            self.ui.line("MCP server removed: %s" % name)
            self.show_mcp()
            return
        if action in ("enable", "auto", "timeout", "protocol"):
            if len(args) != 3:
                raise ValueError(
                    "Usage: /mcp %s <name> <value>" % action)
            name = args[1].lower()
            servers = self._mcp_servers()
            server = self._mcp_find(servers, name)
            value = args[2].lower()
            if action in ("enable", "auto"):
                if value not in ("on", "off"):
                    raise ValueError("Use on or off")
                key = "enabled" if action == "enable" else "auto"
                server[key] = value == "on"
            elif action == "timeout":
                try:
                    timeout = int(args[2])
                except (TypeError, ValueError):
                    raise ValueError("Timeout must be an integer number of seconds")
                server["timeout_s"] = max(5, min(timeout, 300))
            else:
                if value not in ("auto", "legacy", "modern", "2026-07-28"):
                    raise ValueError("Protocol must be auto, legacy or modern")
                server["protocol"] = (
                    "2026-07-28" if value == "modern" else value)
            self.mcp_store.save(servers)
            self.mcp.reload()
            self.show_mcp()
            return
        if action == "read":
            if len(args) != 3:
                raise ValueError("Usage: /mcp read <server> <uri>")
            self.feed()
            self.ui.line(self._clip_serial_output(
                self.mcp.read_resource(args[1].lower(), args[2])))
            self.feed()
            return
        if action == "prompt":
            if len(args) < 3:
                raise ValueError(
                    "Usage: /mcp prompt <server> <name> [json-args]")
            prompt_args = {}
            if len(args) > 3:
                try:
                    prompt_args = json.loads(" ".join(args[3:]))
                except ValueError:
                    raise ValueError("Prompt arguments must be a JSON object")
                if not isinstance(prompt_args, dict):
                    raise ValueError("Prompt arguments must be a JSON object")
            self.feed()
            self.ui.line(self._clip_serial_output(self.mcp.get_prompt(
                args[1].lower(), args[2], prompt_args)))
            self.feed()
            return
        raise ValueError(
            "Usage: /mcp [list|status|refresh|tools [server]|"
            "add|remove|enable|auto|timeout|protocol|read|prompt]"
        )

    def search_command(self, args):
        if not args:
            raise ValueError(
                "Usage: /search <query> | /search provider auto|bing | "
                "/search on|off"
            )
        action = args[0].lower()
        if action == "provider":
            if len(args) != 2 or args[1].lower() not in SEARCH_PROVIDERS:
                raise ValueError("Usage: /search provider auto|bing")
            self.config.set("search_provider", args[1].lower())
            self.ui.line("Search provider set to %s." % args[1].lower())
            return
        if action == "key":
            raise ValueError(
                "The DeepSeek search key was removed; use auto or bing"
            )
        if action in ("on", "off"):
            if len(args) != 1:
                raise ValueError("Usage: /search on|off")
            self.config.set("search_enabled", action == "on")
            self.ui.line("Web search %s." % (
                "enabled" if action == "on" else "disabled"))
            return
        self.prepare_cloud()
        result = self.agent._run_search_tool({"query": " ".join(args)})
        self.show_tool_result("__search", result)
        self.agent.record_local_observation(
            "Local web search result:\n%s"
            % result.observation(
                self.config.get("search_output_limit", 8192) + 2048
            )
        )

    def http_command(self, args):
        if len(args) < 2:
            raise ValueError(
                "Usage: /http get|head|download <url> [workspace-path]"
            )
        action = args[0].lower()
        if action not in ("get", "head", "download"):
            raise ValueError("HTTP action must be get, head or download")
        payload = {"action": action, "url": args[1]}
        if action == "download" and len(args) >= 3:
            payload["path"] = args[2]
        self.prepare_network()
        result = self.agent._run_http_tool(payload)
        self.show_tool_result("__http", result)
        if result.ok:
            self.agent.record_local_observation(
                "Local HTTP result:\n%s"
                % result.observation(
                    self.config.get("http_tool_output_limit", 8192) + 2048
                )
            )

    def workspace_command(self, args):
        if not args:
            self.show_workspace_summary()
            entries = self.workspace.list("")
            if entries:
                for entry in entries:
                    self.ui.line("  %s (%s, %s chars)" % (
                        entry["path"], entry["kind"], entry["size"]))
            else:
                self.ui.line("  workspace is empty")
            return
        action = args[0].lower()
        if action == "list":
            path = args[1] if len(args) == 2 else ""
            entries = self.workspace.list(path)
            if not entries:
                self.ui.line("Workspace directory is empty.")
                return
            for entry in entries:
                self.ui.line("%s (%s, %s chars)" % (
                    entry["path"], entry["kind"], entry["size"]))
            return
        if action == "read":
            if len(args) != 2:
                raise ValueError("Usage: /workspace read <path>")
            bundle = self.workspace.read(args[1])
            self.ui.line("--- %s (%s chars%s) ---" % (
                bundle["path"], bundle["chars"],
                ", truncated" if bundle["truncated"] else ""))
            self.ui.line(bundle["text"])
            self.ui.line("--- end workspace file ---")
            return
        if action == "run":
            background = False
            timeout = None
            if len(args) in (3, 4) and args[1].lower() == "bg":
                background = True
                path = args[2]
                if len(args) == 4:
                    try:
                        timeout = int(args[3])
                    except (TypeError, ValueError):
                        raise ValueError("Background timeout must be an integer")
                    if timeout < 0:
                        raise ValueError("Background timeout must be >= 0")
            elif len(args) == 2:
                path = args[1]
            else:
                raise ValueError(
                    "Usage: /workspace run [bg [timeout]] <path>")
            if not path.endswith(".py"):
                raise ValueError("Workspace execution requires a .py file")
            bundle = self.workspace.read_source(path)
            self.ui.line("--- workspace script: %s (%s chars) ---" % (
                bundle["path"], bundle["chars"]))
            self.ui.line(bundle["text"])
            self.ui.line("--- end workspace script ---")
            if not auto_source_is_safe(bundle["text"]):
                self.ui.line(
                    "WARNING: script contains an obvious indefinite loop; "
                    "execution may trigger the watchdog."
                )
            if not self.ui.ask_yes_no(
                "Execute workspace script '%s' %s?" % (
                    bundle["path"], "in the background" if background else "locally"),
                False,
            ):
                return
            if background:
                if not self.config.get("background_execution", True):
                    raise ValueError("Background execution is disabled")
                if timeout is None:
                    timeout = self.config.get("code_timeout_max_s", 300)
                job = self.start_background_source(
                    bundle["text"],
                    timeout=timeout,
                    auto=False,
                    driver="workspace",
                    note="workspace: %s" % bundle["path"],
                )
                self.ui.line(
                    "Started background job #%s for %s (timeout=%s). "
                    "Use /background status %s." % (
                        job.get("id", "?"), bundle["path"],
                        job.get("timeout"), job.get("id", "?")))
                return
            result = self.executor.execute(bundle["text"])
            self.show_result(result)
            self._show_interrupted_effects(result)
            self.agent.record_local_observation(
                "Local workspace script result for '%s':\n%s" % (
                    bundle["path"],
                    result.observation(
                        self.config.get("tool_output_limit", 4096)
                    ),
                )
            )
            return
        if action == "mkdir":
            if len(args) != 2:
                raise ValueError("Usage: /workspace mkdir <path>")
            result = self.workspace.mkdir(args[1])
            self.ui.line("Created %s." % result["path"])
            return
        if action == "remove":
            if len(args) != 2:
                raise ValueError("Usage: /workspace remove <path>")
            if self.ui.ask_yes_no("Remove workspace path '%s'?" % args[1], False):
                result = self.workspace.remove(args[1])
                self.ui.line("Removed %s." % result["path"])
            return
        if action == "clean":
            if self.ui.ask_yes_no("Clear /workspace/tmp?", False):
                self.workspace.clean_tmp()
                self.ui.line("Temporary workspace cleared.")
                self.show_workspace_summary()
            return
        raise ValueError(
            "Usage: /workspace [list [path]|read <path>|run <path>|mkdir <path>|"
            "remove <path>|clean]"
        )

    def configure_wifi(self):
        current = self.config.secret("wifi_ssid")
        while True:
            ssid = self.ui.readline("Wi-Fi SSID [%s]: " % current) or current
            if ssid:
                break
            self.ui.line("Wi-Fi SSID cannot be empty.")
        password = self.ui.readline("Wi-Fi password (empty=keep, '-'=clear): ", secret=True)
        if not password and not current:
            password = ""
        elif password == "-":
            password = ""
        elif not password:
            password = self.config.secret("wifi_password")
        self.config.set_secret("wifi_ssid", ssid, save=False)
        self.config.set_secret("wifi_password", password, save=False)
        self.config.save_secrets()
        self.http.close()
        if self.config.get("web_enabled", True):
            try:
                self.start_setup_ap()
            except Exception as exc:
                self.ui.line("Could not start recovery AP: %s" % exc)
        self.ui.line("Wi-Fi settings saved. Connecting...")
        try:
            status = self.network.connect(
                ssid, password, self.config.get("wifi_timeout"), force=True,
                grace_ms=self.config.get("ap_grace_ms", 300000),
            )
        except Exception as exc:
            if self.config.get("web_enabled", True) and not self.network.status().get("ap_active"):
                try:
                    self.start_setup_ap()
                except Exception:
                    pass
            raise RuntimeError(
                "Wi-Fi connection failed: %s; recovery AP is available" % exc
            )
        self.ui.line("Wi-Fi connected: %s; AP remains for %s seconds if active." % (
            status["ip"], int(self.config.get("ap_grace_ms", 300000)) // 1000))
        self.time_sync.maybe_sync()

    def configure_model(self):
        current_provider = normalize_api_provider(
            self.config.get("api_provider", "openai")
        )
        provider_text = self.ui.readline(
            "API format openai|anthropic [%s]: " % current_provider
        ) or current_provider
        provider = normalize_api_provider(provider_text, "")
        if not provider:
            raise ValueError("API format must be openai or anthropic")
        current_base = str(self.config.get("base_url") or "")
        entered_base = self.ui.readline("Base URL [%s]: " % current_base)
        base_url = entered_base or current_base
        if provider != current_provider:
            # Only replace a known default endpoint when the user pressed
            # Enter; a custom proxy URL is always preserved.
            known = (
                default_base_url("openai"),
                default_base_url("anthropic"),
                "https://api.openai.com",
                "https://api.anthropic.com",
                "https://api.deepseek.com",
                "https://api.deepseek.com/v1",
            )
            known = tuple(item.rstrip("/") for item in known)
            if (not entered_base
                    and current_base.rstrip("/") in known):
                base_url = default_base_url(provider)
        model = self.ui.readline("Model [%s]: " % self.config.get("model")) or self.config.get("model")
        api_key = self.ui.readline("API key (empty=keep, '-'=clear): ", secret=True)
        if api_key == "-":
            api_key = ""
        elif not api_key:
            api_key = self.config.secret("api_key")
        self.ui.line("Custom CA configuration is usually unnecessary; keep the current path to use the installed public bundle.")
        try:
            os.stat(self.config.get("ca_file"))
        except OSError:
            self.ui.line("No CA file currently exists at %s; install the public bundle before verified HTTPS." % self.config.get("ca_file"))
        ca_file = self.ui.readline("CA PEM path [%s]: " % self.config.get("ca_file")) or self.config.get("ca_file")
        try:
            ca_file = validate_ca_path(ca_file)
        except ConfigError as exc:
            raise ValueError(str(exc))
        verify = self.ui.ask_yes_no("Verify TLS certificate?", self.config.get("tls_verify"))
        self.config.set("api_provider", provider, save=False)
        self.config.set("base_url", base_url.rstrip("/"), save=False)
        self.config.set("model", model, save=False)
        self.config.set("ca_file", ca_file, save=False)
        self.config.set("tls_verify", verify, save=False)
        self.config.save()
        self.config.set_secret("api_key", api_key)
        self.reload_llm()
        self.ui.line("Model settings saved (%s format)." % provider)
        if not verify:
            self.ui.line("WARNING: TLS certificate verification is DISABLED.")

    def configure_ca(self):
        self.ui.line("Paste one PEM certificate. Input ends after -----END CERTIFICATE-----.")
        lines = []
        size = 0
        while True:
            line = self.ui.readline()
            lines.append(line)
            size += len(line) + 1
            if size > 16384:
                raise ValueError("CA certificate exceeds 16384 characters")
            if "-----END CERTIFICATE-----" in line:
                break
        pem = "\n".join(lines) + "\n"
        if "-----BEGIN CERTIFICATE-----" not in pem:
            raise ValueError("Invalid PEM certificate")
        try:
            ca_file = validate_ca_path(self.config.get("ca_file", "/ca.pem"))
        except ConfigError as exc:
            raise ValueError(str(exc))
        write_text(ca_file, pem)
        self.http.close()
        self.ui.line("CA certificate saved to %s" % ca_file)

    def show_status(self):
        info = self.board.info()
        network = self.network.status()
        self.ui.line("Firmware: MicroPython %s on %s" % (info["version"], info["platform"]))
        self.ui.line("Heap free: %s bytes; filesystem free: %s bytes" % (
            info["heap_free"], info.get("filesystem_free", "?")))
        self.ui.line("Wi-Fi: %s" % (
            "%s (%s)" % (network["ip"], network.get("sta_ssid") or "?")
            if network["connected"] else "disconnected"))
        self.ui.line("Network mode: %s; AP: %s; AP IP: %s" % (
            network.get("mode", "off"),
            network.get("ap_ssid", "") or "-",
            network.get("ap_ip", "") or "-"))
        if network.get("last_error"):
            self.ui.line("Wi-Fi error: %s" % network["last_error"])
        reader = getattr(self.network, "txpower", None)
        txpower = reader() if reader is not None else None
        if txpower is not None:
            self.ui.line("Wi-Fi TX power: %s dBm" % txpower)
        self.ui.line("Web console: %s; %s" % (
            "enabled" if self.config.get("web_enabled", True) else "disabled",
            ", ".join(self.web_urls()) or "no URL"))
        self.ui.line("Model API: %s; %s at %s" % (
            self.config.get("api_provider", "openai"),
            self.config.get("model") or "<unset>",
            self.config.get("base_url"),
        ))
        try:
            os.stat(self.config.get("ca_file"))
            ca_state = "present"
        except OSError:
            ca_state = "missing"
        self.ui.line("TLS verification: %s; CA: %s (%s)" % (
            self.config.get("tls_verify"), self.config.get("ca_file"), ca_state))
        self.ui.line("Pending code: %s; pending skill: %s" % (
            self.agent.pending_source is not None,
            self.agent.pending_skill is not None,
        ))
        if self.agent.pending_question is not None:
            self.ui.line("Pending question: %s" % self.agent.pending_question.get(
                "header", "Question"))
        backgrounds = self.background_views()
        if backgrounds:
            self.ui.line("Background jobs: %s active, %s total" % (
                sum(1 for job in backgrounds if job.get("active")),
                len(backgrounds)))
            for job in backgrounds:
                self.ui.line(
                    "  #%s: phase=%s; note=%s; elapsed=%sms; timeout=%s" % (
                        job.get("id"), job.get("phase"),
                        (job.get("note") or "-")[:60],
                        job.get("elapsed_ms", 0),
                        BackgroundPool.timeout_label(job.get("timeout_s"))))
        scheduled = self.schedule_views()
        if scheduled:
            self.ui.line("Scheduled tasks: %s enabled, %s total" % (
                sum(1 for task in scheduled if task.get("enabled")),
                len(scheduled)))
            for task in scheduled:
                self.ui.line(
                    "  #%s: %s; %s; next=%s" % (
                        task.get("id"),
                        "enabled" if task.get("enabled") else "disabled",
                        task.get("when_label"),
                        task.get("next_local")))
        self.ui.line("Saved skills: %s; history messages: %s" % (
            len(self.skills.list()), len(self.agent.history)))
        persistence = self.conversation.status()
        journal = ""
        if persistence.get("journal_exists"):
            journal = " (journal %s chars)" % persistence.get(
                "journal_chars", 0)
        self.ui.line("Persistent context: %s; %s saved message(s) at %s%s" % (
            "on" if persistence["enabled"] else "off",
            persistence["messages"], persistence["path"], journal))
        self.ui.line("Auto mode: code=%s" % (
            self.config.get("auto_run", False),
        ))
        memory = self.memory.bundle()
        self.ui.line("Memory: %s chars" % memory["chars"])
        search = self.agent.search_status()
        provider = search["configured"]
        if search["effective"] != provider:
            provider += " -> " + search["effective"]
        self.ui.line("Web search: %s (provider: %s)" % (
            "enabled" if search["enabled"] else "disabled", provider))
        self.ui.line("HTTP fetch: %s" % (
            "enabled" if self.config.get("http_tool_enabled", True) else "disabled"))
        mcp = self.mcp.status()
        self.ui.line("MCP: %s; servers=%s; tools=%s" % (
            "enabled" if mcp["enabled"] else "disabled",
            len(mcp["servers"]), mcp["tools"]))
        summary = self.workspace.summary()
        self.ui.line("Workspace: %s files, %s chars; tmp %s files" % (
            summary["files"], summary["chars"], summary["tmp_files"]))
        self.ui.line("Configuration (redacted):\n" + json.dumps(self.config.public_values()))

    def test(self, args):
        self.prepare_cloud()
        self.ui.line("Wi-Fi and secure-time checks passed.")
        if args:
            if args != ["api"]:
                raise ValueError("Usage: /test or /test api")
            self.http.trace = self.ui.line
            try:
                try:
                    messages = [{"role": "user", "content": "Reply with OK only."}]
                    response = self.agent._retry_api_call(
                        "Test API request",
                        lambda: self._test_api_request(messages),
                    )
                except Exception as exc:
                    self.show_model_result(str(exc))
                    raise
                self.show_model_result("")
            finally:
                self.http.trace = self.http_trace
            if not self.llm.last_streamed:
                self.ui.line("API response: " + response)
            else:
                self.ui.line("API stream complete.")

    def _test_api_request(self, messages):
        self.show_model_start()
        if self.config.get("stream", True):
            return self.llm.complete_stream(
                messages,
                on_reasoning=self.show_reasoning_chunk,
                on_content=self.show_content_chunk,
            )
        return self.llm.complete(messages)

    def show_history(self):
        if not self.agent.history:
            self.ui.line("History is empty.")
            return
        history = self.agent.history
        total = len(history)
        try:
            limit = int(self.config.get("web_history_limit", 200) or 200)
        except (TypeError, ValueError):
            limit = 200
        limit = max(1, min(limit, 20))
        start = max(0, total - limit)
        budget = self._serial_output_limit()
        used = 0
        if start:
            self.ui.line(
                "... %s older message(s) omitted; showing the last %s."
                % (start, total - start))
        for index in range(start, total):
            self.feed()
            message = history[index]
            content = message.get("content", "")
            if not isinstance(content, str):
                content = str(content)
            line = "[%s] %s: %s" % (
                index, message.get("role", "?"), content)
            remaining = budget - used
            if remaining <= 0:
                self.ui.line(
                    "...[history output truncated at %s chars; %s messages "
                    "total]" % (budget, total))
                break
            if len(line) > remaining:
                marker = "\n...[message truncated]"
                if remaining > len(marker):
                    line = line[:remaining - len(marker)] + marker
                else:
                    line = line[:remaining]
                self.ui.line(line)
                self.ui.line(
                    "...[history output truncated at %s chars; %s messages "
                    "total]" % (budget, total))
                break
            self.ui.line(line)
            used += len(line)

    def _serial_output_limit(self):
        try:
            limit = int(self.config.get("web_output_limit", 16384) or 16384)
        except (TypeError, ValueError):
            limit = 16384
        return max(512, limit)

    def _clip_serial_output(self, text):
        text = "" if text is None else str(text)
        limit = self._serial_output_limit()
        if len(text) <= limit:
            return text
        marker = "\n...[output truncated; %s chars total]" % len(text)
        return text[:max(0, limit - len(marker))] + marker

    def show_context(self):
        usage = self.agent.context_usage(fresh=True)
        self.ui.line("Context: ~%s / %s tokens (%s%%)" % (
            usage["estimated_tokens"], usage["context_tokens"], usage["percent"]))
        self.ui.line("History: %s messages, %s chars (~%s tokens); summary: %s chars" % (
            usage["messages"], usage["chars"], usage["history_tokens"],
            usage["summary_chars"]))
        trimmed = usage.get("trimmed_messages", 0)
        if trimmed:
            self.ui.line(
                "Hard limits dropped %s messages without a summary (latest "
                "drop: %s)." % (trimmed, usage.get("last_trimmed_messages", 0)))
        omitted = usage.get("omitted_messages", 0)
        if omitted:
            self.ui.line(
                "The last request omitted %s older messages to fit the "
                "history/context budget." % omitted)
        if usage["auto_compact"]:
            self.ui.line("Auto-compact: on at %s tokens; keep last %s messages" % (
                usage["auto_compact_tokens"],
                self.config.get("compact_keep_messages", 4)))
        else:
            self.ui.line("Auto-compact: off; manual /compact is available")
        self.ui.line("Streaming: %s; thinking: %s" % (
            self.config.get("stream", True), self.config.get("thinking_level")))

    def configure_anchor(self, args):
        if not args:
            if self.agent.original_request:
                self.ui.line("--- original request (session anchor) ---")
                self.ui.line(self.agent.original_request)
                self.ui.line("--- end original request ---")
            else:
                self.ui.line("No original request anchor is set.")
            return
        action = args[0].lower()
        if action in ("reset", "rebuild"):
            value = self.agent.rebuild_original_request()
            if value:
                self.ui.line("Original request anchor rebuilt:")
                self.ui.line(value)
            else:
                self.ui.line(
                    "Could not rebuild the anchor; use /anchor set TEXT.")
            return
        if action == "set":
            text = " ".join(args[1:]).strip()
            if not text:
                raise ValueError("Usage: /anchor set TEXT")
            self.ui.line("Original request anchor set:")
            self.ui.line(self.agent.set_original_request(text))
            return
        raise ValueError("Usage: /anchor [reset|set TEXT]")

    def show_summary(self):
        if not self.agent.summary:
            self.ui.line("No conversation summary.")
        else:
            self.ui.line("--- conversation summary (%s chars) ---" % len(self.agent.summary))
            self.ui.line(self.agent.summary)
            self.ui.line("--- end summary ---")
        if self.agent.original_request:
            self.ui.line("--- original request (session anchor) ---")
            self.ui.line(self.agent.original_request)
            self.ui.line("--- end original request ---")

    def show_notice(self, text):
        sink = self.ui.sink()
        if sink is not None:
            sink.notice(text)
            return
        live = getattr(self, "live", None)
        if live is not None:
            live.add_event({"t": "notice", "d": str(text)[:256]})
        self.ui.line(text)

    def show_tool_start(self, name, args):
        sink = self.ui.sink()
        if sink is not None:
            sink.tool_start(name, args)
            return
        live = getattr(self, "live", None)
        if live is not None:
            try:
                arg_text = json.dumps(args)
            except Exception:
                arg_text = "{}"
            live.add_event({
                "t": "tool", "phase": "start", "name": str(name)[:64],
                "args": (args if len(arg_text) <= 512
                         else {"_truncated": arg_text[:512]}),
            })
        self.ui.line("--- tool call: %s %s ---" % (name, json.dumps(args)))

    def show_tool_result(self, name, result):
        sink = self.ui.sink()
        if sink is not None:
            sink.tool_result(name, result)
            return
        live = getattr(self, "live", None)
        if live is not None:
            live.add_event({
                "t": "tool", "phase": "result", "name": str(name)[:64],
                "ok": bool(result.ok),
                "output": str(result.output or "")[:512],
                "error": str(result.error or "")[:256],
                "elapsed_ms": result.elapsed_ms,
            })
        self.ui.line("--- tool result: %s %s (%s ms) ---" % (
            name, "OK" if result.ok else "ERROR", result.elapsed_ms))
        if result.output:
            if name == "__search":
                limit = self.config.get("search_output_limit", 8192)
            else:
                limit = self.config.get("tool_output_limit", 4096)
            text = result.output
            if len(text) > limit:
                text = text[:limit] + "\n...[tool display truncated]"
            self.ui.line(text)
        if result.error:
            self.ui.line(result.error)

    def list_skills(self):
        skills = self.skills.list()
        if not skills:
            self.ui.line("No saved skills.")
            return
        for skill in skills:
            self.ui.line("%s (%s chars): %s" % (
                skill["name"], skill.get("chars", 0),
                skill.get("description", "")))

    def show_skill(self, name):
        bundle = self.skills.read_bundle(
            name, limit=self.config.get("skill_char_limit", 16384)
        )
        self.ui.line("--- skill: %s ---" % name)
        self.ui.line("description: %s" % bundle.get("description", ""))
        self.ui.line(bundle.get("content", ""))
        self.ui.line("--- end skill ---")

    def delete_skill(self, name):
        if self.ui.ask_yes_no("Delete skill '%s'?" % name, False):
            self.skills.delete(name)
            self.ui.line("Deleted skill '%s'." % name)

    def memory_command(self, args):
        if not args:
            bundle = self.memory.bundle()
            self.feed()
            self.ui.line("MEMORY.md: %s chars" % bundle["chars"])
            self.ui.line(self._clip_serial_output(bundle["content"]))
            self.feed()
            return
        action = args[0].lower()
        if action == "append":
            text = " ".join(args[1:]).strip()
            if not text:
                raise ValueError("Usage: /memory append <text>")
            result = self.memory.append(text)
            self.ui.line("Memory appended (%s chars; total %s)." % (
                result["chars"], result["total"]))
            return
        if action == "delete":
            match = " ".join(args[1:]).strip()
            if not match:
                raise ValueError("Usage: /memory delete <text>")
            matches = self.memory.matching(match)
            if not matches:
                self.ui.line("No memory line contains: %s" % match)
                return
            self.ui.line("Matching memory line(s):")
            for line in matches:
                self.ui.line("  %s" % line)
            if not self.ui.ask_yes_no(
                "Delete %s memory line(s)?" % len(matches), False
            ):
                return
            result = self.memory.delete(match)
            self.ui.line("Deleted %s memory line(s); MEMORY.md is now %s chars." % (
                result["removed"], result["total"]))
            return
        if action == "replace":
            raw = " ".join(args[1:]).strip()
            replacement = ""
            if "=>" in raw:
                match, replacement = [
                    part.strip() for part in raw.split("=>", 1)
                ]
                if not match or not replacement:
                    raise ValueError(
                        "Usage: /memory replace <match> => <replacement>"
                    )
            else:
                match = raw
            if not match:
                raise ValueError("Usage: /memory replace <text>")
            matches = self.memory.matching(match)
            if not matches:
                self.ui.line("No memory line contains: %s" % match)
                return
            if len(matches) > 1:
                self.ui.line(
                    "%s memory lines contain '%s'; use a more specific match."
                    % (len(matches), match)
                )
                return
            self.ui.line("Current line: %s" % matches[0])
            if not replacement:
                replacement = self.ui.readline("New text: ")
            if not replacement.strip():
                self.ui.line("Replacement cancelled.")
                return
            result = self.memory.replace(match, replacement)
            self.ui.line("Memory text replaced; MEMORY.md is now %s chars." % (
                result["total"]))
            return
        if action == "clear":
            if self.ui.ask_yes_no("Reset MEMORY.md?", False):
                self.memory.clear()
                self.ui.line("MEMORY.md reset.")
            return
        raise ValueError(
            "Usage: /memory [append <text>|delete <text>|replace <text>|clear]"
        )
