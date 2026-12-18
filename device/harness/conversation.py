"""Bounded, atomic conversation persistence for reset/reboot survival.

Only the committed chat history, the compaction summary and the first user
request anchor are stored. Pending generated code is handled separately by
recovery.py and is never auto-run.
"""

import json
import os

try:
    import _thread
except ImportError:
    _thread = None

from .config import (
    ConfigError,
    _replace,
    join_path,
    read_json,
    recover_json_file,
    remove_file,
    write_json,
)


DEFAULT_PATH = "/state/conversation.json"
DEFAULT_BACKGROUND_PATH = "/state/background.json"
FEED_CHUNK_CHARS = 8192


def _write_json_fed(path, value, feed):
    """Atomically write JSON in bounded chunks while feeding the watchdog.

    MicroPython's ``json.dump`` serializes the whole object and performs one
    large ``write``, so feeding inside a stream wrapper would only run after
    the slow FAT write. Serialize explicitly and write 8 KB chunks instead.
    """
    try:
        feed()
    except Exception:
        pass
    text = json.dumps(value)
    try:
        feed()
    except Exception:
        pass
    temporary = path + ".tmp"
    with open(temporary, "w") as handle:
        for start in range(0, len(text), FEED_CHUNK_CHARS):
            handle.write(text[start:start + FEED_CHUNK_CHARS])
            try:
                feed()
            except Exception:
                pass
    _replace(temporary, path)
    try:
        feed()
    except Exception:
        pass


class ConversationStore:
    """Bounded base snapshot plus an append-only journal.

    Rewriting the whole JSON after every model response is expensive on this
    board (about 8 s for 200K characters and 34 s for 900K). Normal turns
    append only the new suffix to ``<conversation>.log``; the base JSON is
    rewritten only when the history changes shape (compaction, rewind or a
    trim), when the journal reaches its size/record budget, or when the
    previous append failed. On load the base is parsed first, then journal
    records newer than the base sequence are replayed. The snapshot is a
    crash-recovery window, not the live context, so it never drives
    compaction.
    """

    JOURNAL_CHARS = 65536
    JOURNAL_RECORDS = 64
    JOURNAL_SUFFIX = ".log"

    def __init__(self, root="/", config=None, feed=None):
        self.config = config
        self.feed = feed or (lambda: None)
        # Save/load/clear are serialized by the application turn lock today,
        # but the journal's seq/base invariants must also survive any future
        # caller outside an operation.
        self.lock = _thread.allocate_lock() if _thread is not None else None
        self.enabled = True
        self.max_chars = 200000
        self.max_messages = 400
        path = DEFAULT_PATH
        if config is not None:
            self.enabled = bool(config.get("persist_conversation", True))
            try:
                self.max_chars = int(config.get("conversation_max_chars", 200000))
            except (TypeError, ValueError):
                self.max_chars = 200000
            try:
                self.max_messages = int(config.get("conversation_max_messages", 400))
            except (TypeError, ValueError):
                self.max_messages = 400
            path = str(config.get("conversation_file", DEFAULT_PATH) or DEFAULT_PATH)
        if not path.startswith("/") or ".." in path:
            path = DEFAULT_PATH
        self.max_chars = max(4096, min(self.max_chars, 900000))
        self.max_messages = max(4, min(self.max_messages, 1000))
        self.path = join_path(root, path.lstrip("/"))
        self.log_path = self.path + self.JOURNAL_SUFFIX
        self.journal_chars_limit = self.JOURNAL_CHARS
        self.journal_records_limit = self.JOURNAL_RECORDS
        self.last_error = ""
        self.last_messages = 0
        self.last_chars = 0
        self.last_dropped_messages = 0
        self._seq = 0
        self._saved_live_end = None
        self._saved_first = None
        self._saved_middle = None
        self._saved_last = None
        self._saved_summary = None
        self._saved_anchor = None
        self._journal_chars = 0
        self._journal_records = 0
        self._journal_broken = False

    def _acquire(self):
        if self.lock is not None:
            self.lock.acquire()

    def _release(self):
        if self.lock is not None:
            self.lock.release()

    def load(self):
        self._acquire()
        try:
            return self._load_locked()
        finally:
            self._release()

    def _load_locked(self):
        if not self.enabled:
            return None
        recover_json_file(
            self.path,
            lambda data: (isinstance(data, dict)
                          and isinstance(data.get("messages"), list)))
        try:
            data = read_json(self.path, None)
        except (ConfigError, OSError, ValueError) as exc:
            self.last_error = str(exc)
            return None
        if not isinstance(data, dict):
            return None
        raw_messages = data.get("messages")
        if not isinstance(raw_messages, list):
            return None
        messages = []
        for item in raw_messages:
            stored = self._stored(item)
            if stored is not None:
                messages.append(stored)
        summary = data.get("summary", "")
        if not isinstance(summary, str):
            summary = ""
        original_request = data.get("original_request", "")
        if not isinstance(original_request, str):
            original_request = ""
        original_request = original_request[:4096]
        try:
            recorded_dropped = int(data.get("dropped_messages", 0) or 0)
        except (TypeError, ValueError):
            recorded_dropped = 0
        try:
            base_seq = int(data.get("seq", 0) or 0)
        except (TypeError, ValueError):
            base_seq = 0
        seq = base_seq
        journal_records = 0
        journal_broken = False
        try:
            with open(self.log_path, "r") as handle:
                journal_text = handle.read()
        except OSError:
            journal_text = ""
        if journal_text and not journal_text.endswith("\n"):
            # A valid last record without a newline would be concatenated with
            # the next append. Keep it for this load, but force a base rewrite.
            journal_broken = True
        for line in journal_text.split("\n"):
            text = line.strip()
            if not text:
                continue
            journal_records += 1
            try:
                record = json.loads(text)
            except Exception:
                journal_broken = True
                continue
            if not isinstance(record, dict):
                journal_broken = True
                continue
            try:
                record_seq = int(record.get("seq", 0) or 0)
            except (TypeError, ValueError):
                record_seq = 0
            if record_seq <= base_seq:
                continue
            raw = record.get("messages")
            if isinstance(raw, list):
                for item in raw:
                    stored = self._stored(item)
                    if stored is not None:
                        messages.append(stored)
            record_summary = record.get("summary")
            if isinstance(record_summary, str):
                summary = record_summary
            record_anchor = record.get("original_request")
            if isinstance(record_anchor, str):
                original_request = record_anchor[:4096]
            if record_seq > seq:
                seq = record_seq
        try:
            journal_chars = os.stat(self.log_path)[6]
        except OSError:
            journal_chars = 0
        messages = self._bounded(messages)
        dropped = max(0, recorded_dropped) + self.last_dropped_messages
        self.last_dropped_messages = dropped
        self.last_messages = len(messages)
        self.last_chars = self._chars(messages)
        self._seq = seq
        self._saved_live_end = len(messages)
        self._saved_first = self._identity(messages[0]) if messages else None
        self._saved_middle = (
            self._identity(messages[len(messages) // 2]) if messages else None)
        self._saved_last = self._identity(messages[-1]) if messages else None
        self._saved_summary = summary
        self._saved_anchor = original_request
        self._journal_chars = journal_chars
        self._journal_records = journal_records
        self._journal_broken = journal_broken
        return {
            "messages": messages,
            "summary": summary,
            "original_request": original_request,
            "dropped_messages": dropped,
            "saved_at": data.get("saved_at", 0),
        }

    def save(self, messages, summary="", original_request=""):
        self._acquire()
        try:
            return self._save_locked(
                messages, summary, original_request)
        finally:
            self._release()

    def _save_locked(self, messages, summary="", original_request=""):
        if not self.enabled:
            return False
        if not isinstance(summary, str):
            summary = ""
        if not isinstance(original_request, str):
            original_request = ""
        original_request = original_request[:4096]
        if self._can_append(messages):
            return self._append(messages, summary, original_request)
        return self._rewrite(messages, summary, original_request)

    def clear(self):
        self._acquire()
        try:
            self._clear_locked()
        finally:
            self._release()

    def _clear_locked(self):
        remove_file(self.path)
        remove_file(self.log_path)
        self.last_messages = 0
        self.last_chars = 0
        self.last_dropped_messages = 0
        self.last_error = ""
        self._seq = 0
        self._saved_live_end = None
        self._saved_first = None
        self._saved_middle = None
        self._saved_last = None
        self._saved_summary = None
        self._saved_anchor = None
        self._journal_chars = 0
        self._journal_records = 0
        self._journal_broken = False

    def exists(self):
        try:
            os.stat(self.path)
            return True
        except OSError:
            return False

    def status(self):
        journal_exists = False
        try:
            os.stat(self.log_path)
            journal_exists = True
        except OSError:
            pass
        return {
            "enabled": self.enabled,
            "path": self.path,
            "exists": self.exists(),
            "messages": self.last_messages,
            "chars": self.last_chars,
            "dropped_messages": self.last_dropped_messages,
            "journal_exists": journal_exists,
            "journal_chars": self._journal_chars,
            "journal_records": self._journal_records,
        }

    @staticmethod
    def _identity(message):
        if not isinstance(message, dict):
            return None
        role = message.get("role")
        content = message.get("content")
        if role not in ("user", "assistant") or not isinstance(content, str):
            return None
        return (role, content)

    @staticmethod
    def _stored(message):
        if not isinstance(message, dict):
            return None
        role = message.get("role")
        content = message.get("content")
        if role not in ("user", "assistant") or not isinstance(content, str):
            return None
        if not content:
            return None
        stored = {"role": role, "content": content}
        kind = message.get("kind")
        if kind in ("user", "assistant", "observation"):
            stored["kind"] = kind
        reasoning = message.get("reasoning")
        if role == "assistant" and isinstance(reasoning, str) and reasoning:
            stored["reasoning"] = reasoning[:4096]
        return stored

    def _can_append(self, messages):
        if self._journal_broken:
            return False
        end = self._saved_live_end
        if end is None or end <= 0 or len(messages) < end:
            return False
        if self._saved_first != self._identity(messages[0]):
            return False
        if end >= 3 and self._saved_middle != self._identity(messages[end // 2]):
            return False
        return self._saved_last == self._identity(messages[end - 1])

    def _append(self, messages, summary, original_request):
        end = self._saved_live_end
        new_messages = []
        new_chars = 0
        for message in messages[end:]:
            stored = self._stored(message)
            if stored is None:
                continue
            new_messages.append(stored)
            new_chars += len(stored.get("content", ""))
            new_chars += len(stored.get("reasoning", ""))
        summary_changed = summary != self._saved_summary
        anchor_changed = original_request != self._saved_anchor
        if not new_messages and not summary_changed and not anchor_changed:
            return True
        seq = self._seq + 1
        record = {"seq": seq}
        if new_messages:
            record["messages"] = new_messages
        if summary_changed:
            record["summary"] = summary
        if anchor_changed:
            record["original_request"] = original_request
        try:
            line = json.dumps(record)
            line_size = len(line.encode("utf-8")) + 1
        except Exception as exc:
            self.last_error = str(exc)
            raise
        if (self._journal_chars + line_size > self.journal_chars_limit
                or self._journal_records >= self.journal_records_limit):
            return self._rewrite(messages, summary, original_request)
        self._ensure_directory()
        try:
            with open(self.log_path, "a") as handle:
                handle.write(line + "\n")
        except Exception:
            # The on-disk journal may now end in a partial record. Force the
            # next save to rewrite the base instead of appending after it.
            self._journal_broken = True
            raise
        self._seq = seq
        self._saved_live_end = len(messages)
        self._saved_first = self._identity(messages[0])
        self._saved_middle = self._identity(messages[len(messages) // 2])
        self._saved_last = self._identity(messages[-1])
        self._saved_summary = summary
        self._saved_anchor = original_request
        try:
            self._journal_chars = os.stat(self.log_path)[6]
        except OSError:
            self._journal_chars += line_size
        self._journal_records += 1
        self.last_messages += len(new_messages)
        self.last_chars += new_chars
        self.last_error = ""
        return True

    def _rewrite(self, messages, summary, original_request):
        previous_dropped = self.last_dropped_messages
        bounded = self._bounded(messages)
        payload = {
            "version": 2,
            "seq": self._seq,
            "saved_at": self._now(),
            "summary": summary,
            "original_request": original_request[:4096],
            "dropped_messages": self.last_dropped_messages,
            "messages": bounded,
        }
        self._ensure_directory()
        try:
            _write_json_fed(self.path, payload, self.feed)
        except Exception:
            self.last_dropped_messages = previous_dropped
            raise
        remove_file(self.log_path)
        self._saved_live_end = len(messages)
        self._saved_first = self._identity(messages[0]) if messages else None
        self._saved_middle = (
            self._identity(messages[len(messages) // 2]) if messages else None)
        self._saved_last = self._identity(messages[-1]) if messages else None
        self._saved_summary = summary
        self._saved_anchor = original_request[:4096]
        self._journal_chars = 0
        self._journal_records = 0
        self._journal_broken = False
        # remove_file ignores errors; the sequence watermark still makes any
        # leftover journal records harmless.
        try:
            self._journal_chars = os.stat(self.log_path)[6]
        except OSError:
            pass
        self.last_error = ""
        self.last_messages = len(bounded)
        self.last_chars = self._chars(bounded)
        return True

    def _bounded(self, messages):
        selected = []
        total = 0
        dropped = 0
        budget_full = False
        for message in reversed(messages):
            if not isinstance(message, dict):
                continue
            role = message.get("role")
            content = message.get("content")
            if role not in ("user", "assistant") or not isinstance(content, str):
                continue
            if not content:
                continue
            if budget_full or len(selected) >= self.max_messages:
                dropped += 1
                continue
            reasoning = message.get("reasoning")
            if role != "assistant" or not isinstance(reasoning, str):
                reasoning = ""
            reasoning = reasoning[:4096]
            if total + len(content) > self.max_chars:
                if selected:
                    budget_full = True
                    dropped += 1
                    continue
                # A single oversized message: keep its most recent content
                # tail.
                content = content[-self.max_chars:]
            kind = message.get("kind")
            stored = {"role": role, "content": content}
            if kind in ("user", "assistant", "observation"):
                stored["kind"] = kind
            selected.append((stored, reasoning))
            total += len(content)
        # Reasoning is display-only. Attach it newest-first with whatever
        # budget remains, but never let it push an older message (real
        # context) out of the persisted snapshot.
        for stored, reasoning in selected:
            if not reasoning:
                continue
            if total + len(reasoning) > self.max_chars:
                continue
            stored["reasoning"] = reasoning
            total += len(reasoning)
        self.last_dropped_messages = dropped
        result = [item[0] for item in selected]
        result.reverse()
        return result

    @staticmethod
    def _chars(messages):
        total = 0
        for message in messages:
            total += len(message.get("content", ""))
            total += len(message.get("reasoning", ""))
        return total

    def _ensure_directory(self):
        directory = self.path.rsplit("/", 1)[0] if "/" in self.path else ""
        if not directory or directory == "/":
            return
        parts = directory.strip("/").split("/")
        current = "/" if directory.startswith("/") else ""
        for part in parts:
            if not part:
                continue
            current = (current + part) if current.endswith("/") else (
                current + "/" + part if current else part
            )
            try:
                os.mkdir(current)
            except OSError:
                pass

    @staticmethod
    def _now():
        try:
            import time
            if hasattr(time, "time"):
                return int(time.time())
            if hasattr(time, "ticks_ms"):
                return int(time.ticks_ms())
        except Exception:
            pass
        return 0


class BackgroundStore:
    """Persist bounded background-job records until their turns resume.

    The source itself is not stored: it already exists in the assistant
    message. Only the bounded result (and a failure reason) is needed to
    continue the conversation after a reboot. Jobs that were actively running
    when the device restarted are restored as visible error records rather
    than silently executed again.
    """

    OUTPUT_LIMIT = 4096
    ERROR_LIMIT = 1024
    MAX_JOBS = 16

    def __init__(self, root="/", config=None):
        self.config = config
        self.enabled = True
        if config is not None:
            self.enabled = bool(config.get("persist_conversation", True))
        self.path = join_path(
            root, DEFAULT_BACKGROUND_PATH.lstrip("/"))
        self.last_error = ""

    def _serialize_result(self, result):
        if result is None:
            return None
        if isinstance(result, dict):
            output = result.get("output", "")
            error = result.get("error", "")
            ok = result.get("ok")
            timed_out = result.get("timed_out")
            cancelled = result.get("cancelled")
            elapsed_ms = result.get("elapsed_ms", 0)
        else:
            output = getattr(result, "output", "")
            error = getattr(result, "error", "")
            ok = getattr(result, "ok", False)
            timed_out = getattr(result, "timed_out", False)
            cancelled = getattr(result, "cancelled", False)
            elapsed_ms = getattr(result, "elapsed_ms", 0)
        if not isinstance(output, str):
            output = str(output)
        if not isinstance(error, str):
            error = str(error)
        try:
            elapsed_ms = int(elapsed_ms or 0)
        except (TypeError, ValueError):
            elapsed_ms = 0
        return {
            "ok": bool(ok),
            "timed_out": bool(timed_out),
            "cancelled": bool(cancelled),
            "output": output[-self.OUTPUT_LIMIT:],
            "error": error[:self.ERROR_LIMIT],
            "elapsed_ms": max(0, elapsed_ms),
        }

    def _serialize_job(self, job):
        return {
            "id": int(job.get("id", 0) or 0),
            "token": str(job.get("token", ""))[:48],
            "phase": job.get("phase", "ready"),
            "auto": bool(job.get("auto", False)),
            "recovered": bool(job.get("recovered", False)),
            "driver": str(job.get("driver", "web"))[:16],
            "timeout": int(job.get("timeout", 0) or 0),
            "source_chars": int(job.get("source_chars", 0) or 0),
            "task": str(job.get("task", ""))[:200],
            "note": str(job.get("note", ""))[:200],
            "turns": int(job.get("turns", 0) or 0),
            "created_ms": int(job.get("created_ms", 0) or 0),
            "started_ms": int(job.get("started_ms", 0) or 0),
            "finished_ms": int(job.get("finished_ms", 0) or 0),
            "stop_reason": str(job.get("stop_reason", ""))[:120],
            "stopped_by_request": bool(job.get("stopped_by_request", False)),
            "discard_on_finish": bool(job.get("discard_on_finish", False)),
            "error": str(job.get("error", ""))[:self.ERROR_LIMIT],
            "result": self._serialize_result(job.get("result")),
        }

    def _normalize_job(self, job):
        if not isinstance(job, dict):
            return None
        phase = job.get("phase")
        error = str(job.get("error", ""))[:self.ERROR_LIMIT]
        if phase not in ("ready", "error"):
            # The worker thread did not survive the restart; it must not be
            # resumed automatically. Show it as an error the user can discard.
            phase = "error"
            error = "Interrupted by a device restart before the job finished."
        try:
            job_id = int(job.get("id", 0))
            timeout = int(job.get("timeout", 0) or 0)
            source_chars = int(job.get("source_chars", 0) or 0)
            turns = int(job.get("turns", 0) or 0)
            created_ms = int(job.get("created_ms", 0) or 0)
            started_ms = int(job.get("started_ms", 0) or 0)
            finished_ms = int(job.get("finished_ms", 0) or 0)
        except (TypeError, ValueError):
            return None
        normalized = {
            "id": job_id,
            "token": str(job.get("token", ""))[:48],
            "phase": phase,
            "auto": bool(job.get("auto", False)),
            "recovered": bool(job.get("recovered", False)),
            "driver": str(job.get("driver", "web"))[:16],
            "timeout": timeout,
            "source_chars": max(0, source_chars),
            "task": str(job.get("task", ""))[:200],
            "note": str(job.get("note", ""))[:200],
            "turns": max(0, turns),
            "created_ms": max(0, created_ms),
            "started_ms": 0,
            "finished_ms": 0,
            "stop_requested": False,
            "stopped_by_request": bool(job.get("stopped_by_request", False)),
            "stop_reason": str(job.get("stop_reason", ""))[:120],
            "discard_on_finish": bool(job.get("discard_on_finish", False)),
            "error": error,
            "result": None,
        }
        result = job.get("result")
        if isinstance(result, dict):
            output = result.get("output", "")
            result_error = result.get("error", "")
            if not isinstance(output, str):
                output = str(output)
            if not isinstance(result_error, str):
                result_error = str(result_error)
            try:
                elapsed_ms = int(result.get("elapsed_ms", 0) or 0)
            except (TypeError, ValueError):
                elapsed_ms = 0
            normalized["result"] = {
                "ok": bool(result.get("ok")),
                "timed_out": bool(result.get("timed_out")),
                "cancelled": bool(result.get("cancelled")),
                "output": output[-self.OUTPUT_LIMIT:],
                "error": result_error[:self.ERROR_LIMIT],
                "elapsed_ms": max(0, elapsed_ms),
            }
        if normalized["phase"] == "ready" and normalized["result"] is None:
            normalized["phase"] = "error"
            normalized["error"] = (
                "Background result was unavailable after a device restart.")
        return normalized

    def load_jobs(self):
        if not self.enabled:
            return []
        recover_json_file(
            self.path,
            lambda data: isinstance(data, dict)
            and (isinstance(data.get("jobs"), list)
                 or isinstance(data.get("job"), dict)))
        try:
            data = read_json(self.path, None)
        except (ConfigError, OSError, ValueError) as exc:
            self.last_error = str(exc)
            return []
        if not isinstance(data, dict):
            return []
        raw = data.get("jobs")
        if not isinstance(raw, list):
            legacy = data.get("job")
            raw = [legacy] if isinstance(legacy, dict) else []
        jobs = []
        for item in raw[:self.MAX_JOBS]:
            normalized = self._normalize_job(item)
            if normalized is not None:
                jobs.append(normalized)
        return jobs

    def load(self):
        jobs = self.load_jobs()
        return jobs[0] if jobs else None

    def save_jobs(self, jobs):
        if not self.enabled:
            return False
        payload = {
            "version": 2,
            "saved_at": ConversationStore._now(),
            "jobs": [
                self._serialize_job(job)
                for job in list(jobs or [])[:self.MAX_JOBS]
            ],
        }
        self._ensure_directory()
        write_json(self.path, payload)
        self.last_error = ""
        return True

    def save(self, job):
        return self.save_jobs([job])

    def clear(self):
        remove_file(self.path)
        self.last_error = ""

    def exists(self):
        try:
            os.stat(self.path)
            return True
        except OSError:
            return False

    def _ensure_directory(self):
        directory = self.path.rsplit("/", 1)[0] if "/" in self.path else ""
        if not directory or directory == "/":
            return
        parts = directory.strip("/").split("/")
        current = "/" if directory.startswith("/") else ""
        for part in parts:
            if not part:
                continue
            current = (current + part) if current.endswith("/") else (
                current + "/" + part if current else part
            )
            try:
                os.mkdir(current)
            except OSError:
                pass
