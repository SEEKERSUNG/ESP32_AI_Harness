import gc
import io
import os
import sys
import time

try:
    import _thread
except ImportError:
    _thread = None

try:
    import builtins
except ImportError:
    builtins = None

# Resolve the thread id function once; ExecutionRuntime.check() is reached by
# every explicit checkpoint in dynamically loaded code and must avoid two
# extra Python method calls on this port.
_GET_IDENT = _thread.get_ident if _thread is not None else None


class ExecutionTimeout(BaseException):
    """Raised by cooperative deadline hooks; BaseException is deliberate.

    Generated code often wraps its body in ``except Exception``. A timeout is
    a harness control signal, not an application error, so it must not be
    swallowed by that pattern.
    """


class ExecutionCancelled(BaseException):
    """Raised when a running background program is asked to stop.

    Like ExecutionTimeout this is a control signal, not an application error.
    It only works at cooperative checkpoints.
    """


class BufferWriter(io.IOBase):
    def __init__(self, limit):
        self.limit = limit
        self.parts = []
        self.size = 0
        self.truncated = False

    def write(self, text):
        if isinstance(text, (bytes, bytearray)):
            raw = bytes(text)
            consumed = len(raw)
            text = raw.decode()
        else:
            text = str(text)
            # os.dupterm() normally passes bytes; keep the character count
            # for a direct str write.
            consumed = len(text)
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        remaining = self.limit - self.size
        if remaining > 0:
            part = text[:remaining]
            self.parts.append(part)
            self.size += len(part)
        if len(text) > remaining:
            self.truncated = True
        # IOBase.write must report the number of input bytes consumed. Using
        # the decoded character count truncates multi-byte UTF-8 output.
        return consumed

    def readinto(self, buffer):
        return None

    def ioctl(self, request, argument=0):
        if request in (1, 3, 4):
            return 0
        return -1

    def flush(self):
        pass

    def getvalue(self):
        value = "".join(self.parts)
        if self.truncated:
            value += "\n...[output truncated]"
        return value


class ExecutionResult:
    def __init__(self, ok, output, error, elapsed_ms, live=False,
                 timed_out=False, cancelled=False):
        self.ok = ok
        self.output = output
        self.error = error
        self.elapsed_ms = elapsed_ms
        self.live = live
        self.timed_out = timed_out
        self.cancelled = cancelled

    def observation(self, limit=0):
        if self.cancelled:
            status = "cancelled"
        elif self.timed_out:
            status = "timeout"
        elif self.ok:
            status = "ok"
        else:
            status = "error"
        text = "status=%s\nelapsed_ms=%s\n" % (status, self.elapsed_ms)
        if self.error:
            text += "error=%s\n" % self.error
        if self.cancelled:
            text += (
                "note=The harness stopped this program because a stop was "
                "requested. The device did not reboot; the program did not finish. "
                "Stop is cooperative: blocking C/SPI calls and code that never "
                "reaches a harness hook cannot be interrupted this way.\n"
            )
        elif self.timed_out:
            text += (
                "note=The harness stopped this program at its execution deadline. "
                "The device did not reboot; you may return a corrected, shorter "
                "program or a final explanation. To request more time, put "
                "timeout=SECONDS on the opening fence line (for example the opening "
                "line ```python timeout=45); a bare trailing timeout= line after the "
                "closing fence is only a compatibility fallback. Other trailing text "
                "is ignored. The timeout stops only this exec; Python threads started "
                "earlier may still be running.\n"
            )
        text += "output:\n%s" % (self.output or "<empty>")
        if limit and len(text) > limit:
            marker = "\n...[observation truncated]"
            text = text[:max(0, limit - len(marker))] + marker
        return text


class DeadlineRange:
    """A range-compatible iterator that checks the harness deadline.

    Replacing range covers counting loops; ``instrument_source`` also wraps
    general ``while`` conditions with ``__harness_check()`` so event loops,
    polling loops and other unbounded loops stay cooperative too.
    """

    def __init__(self, check, *args):
        self._check = check
        self._range = range(*args)
        if len(args) == 1:
            self.start, self.stop, self.step = 0, args[0], 1
        elif len(args) == 2:
            self.start, self.stop = args
            self.step = 1
        else:
            self.start, self.stop, self.step = args[:3]

    def __iter__(self):
        index = 0
        for value in self._range:
            if (index & 255) == 0:
                self._check()
            index += 1
            yield value

    def __len__(self):
        return len(self._range)

    def __getitem__(self, index):
        return self._range[index]

    def __bool__(self):
        return bool(self._range)

    def __contains__(self, value):
        return value in self._range

    def __repr__(self):
        return repr(self._range)


def _is_identifier_char(char):
    # MicroPython 1.29 does not implement str.isalnum().
    return (
        "a" <= char <= "z"
        or "A" <= char <= "Z"
        or "0" <= char <= "9"
        or char == "_"
    )


def _skip_spaces(source, index):
    length = len(source)
    while index < length and source[index] in " \t":
        index += 1
    return index


def _is_true_while_condition(source, index):
    length = len(source)
    if source.startswith("True", index):
        cursor = _skip_spaces(source, index + 4)
        return cursor < length and source[cursor] == ":"
    if source.startswith("1", index):
        cursor = _skip_spaces(source, index + 1)
        return cursor < length and source[cursor] == ":"
    if index < length and source[index] == "(":
        cursor = _skip_spaces(source, index + 1)
        if source.startswith("True", cursor):
            cursor = _skip_spaces(source, cursor + 4)
        elif source.startswith("1", cursor):
            cursor = _skip_spaces(source, cursor + 1)
        else:
            return False
        if cursor < length and source[cursor] == ")":
            cursor = _skip_spaces(source, cursor + 1)
            return cursor < length and source[cursor] == ":"
    return False


def _find_while_colon(source, index):
    """Return the index of the ':' that ends a while condition, or None.

    Tracks strings, comments and bracket nesting so a colon in a slice, dict,
    lambda or string does not terminate the header early. A newline at bracket
    depth zero before the colon means the header is malformed or uses a form
    this scanner does not handle; callers then leave the source untouched.
    """
    length = len(source)
    cursor = index
    depth = 0
    quote = None
    triple = False
    while cursor < length:
        char = source[cursor]
        if quote is not None:
            if char == "\\" and cursor + 1 < length:
                cursor += 2
                continue
            if triple:
                if source.startswith(quote * 3, cursor):
                    cursor += 3
                    quote = None
                    triple = False
                    continue
            elif char == quote:
                quote = None
            cursor += 1
            continue
        if char in ("'", '"'):
            if source.startswith(char * 3, cursor):
                quote = char
                triple = True
                cursor += 3
                continue
            quote = char
            triple = False
            cursor += 1
            continue
        if char == "#":
            end = source.find("\n", cursor)
            if end < 0:
                return None
            cursor = end
            continue
        if char == "\\" and cursor + 1 < length:
            # Explicit line continuation inside a while header.
            if (source[cursor + 1] == "\r"
                    and cursor + 2 < length
                    and source[cursor + 2] == "\n"):
                cursor += 3
            else:
                cursor += 2
            continue
        if char in "([{":
            depth += 1
        elif char in ")]}":
            if depth > 0:
                depth -= 1
        elif char == ":" and depth == 0:
            if cursor + 1 < length and source[cursor + 1] == "=":
                # Walrus assignment (while chunk := read():).
                cursor += 2
                continue
            return cursor
        elif char in ("\n", "\r") and depth == 0:
            return None
        cursor += 1
    return None


def _line_starts_blank(source, index):
    """True when only spaces/tabs precede index on its line."""
    cursor = index - 1
    while cursor >= 0:
        char = source[cursor]
        if char == "\n":
            return True
        if char != " " and char != "\t":
            return False
        cursor -= 1
    return True


def _line_state(source, start, end, depth, triple, single):
    """Update bracket, string and explicit-continuation state for a line."""
    index = start
    continued = False
    while index < end:
        char = source[index]
        if triple is not None:
            if char == "\\":
                index += 2
                continue
            if source.startswith(triple * 3, index):
                triple = None
                index += 3
                continue
            index += 1
            continue
        if single is not None:
            if char == "\\":
                if index + 1 >= end:
                    index = end
                    continue
                index += 2
                continue
            index += 1
            if char == single:
                single = None
            continue
        if char == "'" or char == '"':
            if source.startswith(char * 3, index):
                triple = char
                index += 3
                continue
            single = char
            index += 1
            continue
        if char == "#":
            break
        if char == "\\" and index + 1 == end:
            continued = True
        elif char == "(" or char == "[" or char == "{":
            depth += 1
        elif char == ")" or char == "]" or char == "}":
            if depth > 0:
                depth -= 1
        index += 1
    return depth, triple, single, continued


def _block_end(source, cursor, indent):
    """Return the index of the first line outside an indented block."""
    length = len(source)
    depth = 0
    triple = None
    single = None
    continued = False
    while cursor < length:
        end = source.find("\n", cursor)
        if end < 0:
            end = length
        line_end = end
        if end > cursor and source[end - 1] == "\r":
            line_end = end - 1
        line = source[cursor:line_end]
        stripped = line.lstrip(" \t")
        if (not continued and triple is None and single is None
                and depth == 0):
            if stripped and stripped[0] != "#":
                if len(line) - len(stripped) <= indent:
                    return cursor
        depth, triple, single, continued = _line_state(
            source, cursor, line_end, depth, triple, single)
        cursor = end + 1
    return length


def _micropython_imports(source, index):
    """Return bare names imported by ``from micropython import ...``.

    ``index`` points at the ``f`` of ``from`` at a statement start. Aliases
    are resolved (``from micropython import viper as v`` yields ``v``), and
    the list may name ``viper``, ``native`` or both. Returns None when the
    statement is not a micropython import.
    """
    length = len(source)
    cursor = _skip_spaces(source, index + 4)
    if not source.startswith("micropython", cursor):
        return None
    cursor = _skip_spaces(source, cursor + 11)
    if not source.startswith("import", cursor):
        return None
    cursor = _skip_spaces(source, cursor + 6)
    # The name list may be wrapped in parentheses and span lines.
    end = cursor
    depth = 0
    while end < length:
        char = source[end]
        if char == "#":
            newline = source.find("\n", end)
            end = length if newline < 0 else newline
            continue
        if char == "\n" and depth == 0:
            break
        if char == "(" or char == "[" or char == "{":
            depth += 1
        elif char == ")" or char == "]" or char == "}":
            if depth > 0:
                depth -= 1
        end += 1
    text = source[cursor:end]
    cleaned = []
    for line in text.split("\n"):
        comment = line.find("#")
        if comment >= 0:
            line = line[:comment]
        semi = line.find(";")
        if semi >= 0:
            line = line[:semi]
        cleaned.append(line)
    text = " ".join(cleaned)
    names = []
    for part in text.split(","):
        part = part.strip().strip("()").strip()
        if not part:
            continue
        as_index = part.find(" as ")
        if as_index >= 0:
            part = part[as_index + 4:].strip()
        if not part:
            continue
        bare = True
        for char in part:
            if not _is_identifier_char(char):
                bare = False
                break
        if bare:
            names.append(part)
    return names


def _module_import_aliases(source, index):
    """Return aliases from ``import micropython as X`` at ``index``.

    ``@mp.viper`` is equivalent to ``@micropython.viper`` but was not
    recognized, so the scanner injected ``__h_tick`` into a viper function and
    the compiler raised ViperTypeError.
    """
    end = index + 6
    length = len(source)
    while end < length and source[end] not in "\n;":
        end += 1
    text = source[index + 6:end]
    comment = text.find("#")
    if comment >= 0:
        text = text[:comment]
    aliases = []
    for part in text.split(","):
        part = part.strip()
        if not part.startswith("micropython"):
            continue
        rest = part[len("micropython"):].strip()
        if not rest.startswith("as "):
            continue
        alias = rest[3:].strip()
        if not alias or "0" <= alias[0] <= "9":
            continue
        valid = True
        for char in alias:
            if not _is_identifier_char(char):
                valid = False
                break
        if valid:
            aliases.append(alias)
    return aliases


def _def_block_end(source, index, indent):
    """Return the end of a function block whose ``def`` starts at index."""
    colon = _find_while_colon(source, index)
    if colon is None:
        return None
    end = source.find("\n", colon)
    if end < 0:
        return len(source)
    tail = source[colon + 1:end]
    comment = tail.find("#")
    if comment >= 0:
        tail = tail[:comment]
    if tail.strip():
        # One-line suite: the function body ends on the same line.
        return end + 1
    return _block_end(source, end + 1, indent)


def _viper_block_end(source, index, names):
    """Return the end of a @micropython.viper/native decorated function.

    Viper code is compiled to native machine code and only accepts int/ptr
    locals; injecting ``__harness_range`` (an object) or a Python
    ``__harness_check()`` call makes its compiler raise ViperTypeError.
    ``native`` code accepts objects but is likewise left uninstrumented so
    the native optimizer is not disturbed. These functions simply rely on
    the watchdog, like any other code that does not reach a hook.

    ``names`` holds bare names imported from micropython (``from micropython
    import viper`` makes ``@viper`` equivalent to ``@micropython.viper``).
    """
    length = len(source)
    end = source.find("\n", index)
    if end < 0:
        end = length
    line_end = end
    if end > index and source[end - 1] == "\r":
        line_end = end - 1
    name = source[index + 1:line_end].strip()
    comment = name.find("#")
    if comment >= 0:
        name = name[:comment].strip()
    paren = name.find("(")
    if paren >= 0:
        name = name[:paren].strip()
    if name in ("micropython.viper", "micropython.native"):
        pass
    elif name in names:
        pass
    else:
        return None
    cursor = end + 1
    while cursor < length:
        end = source.find("\n", cursor)
        if end < 0:
            end = length
        line_end = end
        if end > cursor and source[end - 1] == "\r":
            line_end = end - 1
        line = source[cursor:line_end]
        stripped = line.lstrip(" \t")
        indent = len(line) - len(stripped)
        if not stripped or stripped[0] == "#":
            cursor = end + 1
            continue
        if stripped[0] == "@":
            cursor = end + 1
            continue
        if (stripped.startswith("def ")
                or stripped.startswith("async def ")
                or stripped.startswith("def(")):
            return _def_block_end(source, cursor, indent)
        return None
    return None


def _source_mentions_viper(source):
    lowered = source.lower()
    if ("@micropython.viper" in lowered
            or "@micropython.native" in lowered):
        return True
    for marker in ("@viper", "@native"):
        start = lowered.find(marker)
        while start >= 0:
            cursor = start + len(marker)
            if (cursor >= len(lowered)
                    or not _is_identifier_char(lowered[cursor])):
                return True
            start = lowered.find(marker, cursor)
    probe = 0
    while True:
        probe = source.find("import", probe)
        if probe < 0:
            break
        if _line_starts_blank(source, probe):
            for alias in _module_import_aliases(source, probe):
                for kind in ("viper", "native"):
                    if ("@%s.%s" % (alias.lower(), kind)) in lowered:
                        return True
        probe += 6
    return False


def _heap_snapshot():
    """Return (internal_free, internal_largest_block, psram_free) or None.

    ``esp32.idf_heap_info`` returns ``(total_size, total_free,
    largest_free_block, minimum_free_bytes)`` per region, including the 8 MB
    PSRAM heap. A 144-byte compile allocation can fail even when PSRAM shows
    megabytes free, because small allocations are served from internal RAM;
    that is why the note reports the internal free total and the largest
    contiguous internal block separately from PSRAM.
    """
    try:
        import esp32
        entries = esp32.idf_heap_info(esp32.HEAP_DATA)
    except Exception:
        return None
    internal_free = 0
    internal_largest = 0
    psram_free = 0
    for entry in entries:
        total = entry[0]
        free = entry[1]
        largest = entry[2]
        if total >= 1048576:
            psram_free += free
        else:
            internal_free += free
            if largest > internal_largest:
                internal_largest = largest
    return (internal_free, internal_largest, psram_free)


def _compile_memory_note(source, retries):
    """Explain a MemoryError raised by compile() after the retries failed.

    Viper/native functions are compiled to native code during compile(), not
    when the def executes, so a failed compile means no script statement ran
    (and any printed output the caller expected never existed). The first
    native emission in a fresh execution can fail spuriously even with tens
    of kilobytes of internal heap free and then succeed on the next attempt,
    so the message reports the retry count instead of blaming free memory.
    """
    note = ("compile stage: the script did not start, so no script output "
            "exists; compile_retries=%d" % retries)
    if _source_mentions_viper(source):
        note += ("; viper/native=yes; the first native emission in a fresh "
                 "execution can fail spuriously even with tens of kilobytes "
                 "free, so this is not a low-memory condition; move "
                 "viper/native functions into an imported .mpy module if it "
                 "persists")
    else:
        heaps = _heap_snapshot()
        if heaps is not None:
            note += ("; heap: internal_free=%d internal_largest_block=%d "
                     "psram_free=%d" % heaps)
    return " (%s)" % note


_VIPER_WARMUP = (
    "import micropython\n"
    "@micropython.viper\n"
    "def __harness_warmup(n: int) -> int:\n"
    "    return n\n"
)


def compile_source(source, filename):
    """Compile generated source, retrying a spurious first MemoryError.

    The same firmware quirk that affects Executor applies to pre-validation
    compiles (``__background action=start`` and scheduled code tasks): the
    first native emission can fail even with plenty of internal heap and
    succeed on the next attempt.
    """
    retries = 0
    while True:
        try:
            return compile(source, filename, "exec")
        except MemoryError:
            if retries >= 2:
                raise
            retries += 1
            gc.collect()


def describe_compile_error(exc, source):
    """Describe a failed pre-validation compile of user source."""
    if isinstance(exc, SyntaxError):
        return "source has a syntax error: %s" % exc
    if isinstance(exc, MemoryError):
        return "compile-time MemoryError: %s%s" % (
            exc, _compile_memory_note(source, 2))
    return "source could not be compiled: %s: %s" % (
        type(exc).__name__, exc)


def warm_viper_compiler():
    """Consume the spurious first native-emission failure after boot.

    On this port the first viper emission in a fresh process can raise
    MemoryError although plenty of heap is free, and the next attempt
    succeeds. Compiling a throwaway viper function at startup turns that
    into the throwaway attempt. Failure is harmless; later compiles simply
    retry.
    """
    try:
        compile(_VIPER_WARMUP, "<viper-warmup>", "exec")
        return True
    except Exception:
        return False


# User modules imported from /workspace live in sys.modules for the rest of
# the boot, but MicroPython never revalidates their source. Editing a driver
# under /workspace and running the same import again therefore kept executing
# the old bytecode. Record each imported workspace file's stat stamp at the
# end of an execution and drop the module before the next one when the file
# changed, vanished, or has no usable timestamp (in that last case dropping
# once per run is the safe fallback). Tests patch the root to a temp dir.
_WORKSPACE_ROOT = "/workspace"
_WORKSPACE_STAMPS = {}
_WORKSPACE_MODULE_LOCK = (
    _thread.allocate_lock() if _thread is not None else None)


def _workspace_cache_locked(function):
    def wrapper(*args):
        if _WORKSPACE_MODULE_LOCK is not None:
            _WORKSPACE_MODULE_LOCK.acquire()
        try:
            return function(*args)
        finally:
            if _WORKSPACE_MODULE_LOCK is not None:
                _WORKSPACE_MODULE_LOCK.release()
    return wrapper


def _workspace_file(path):
    if not isinstance(path, str):
        return None
    path = path.replace("\\", "/")
    if path.startswith("./"):
        path = path[2:]
    if path.startswith("workspace/"):
        path = "/" + path
    root = _WORKSPACE_ROOT.replace("\\", "/").rstrip("/")
    if path.startswith(root + "/"):
        return path
    return None


def _workspace_stamp(path):
    try:
        info = os.stat(path)
    except Exception:
        return None
    try:
        size = info[6]
    except (IndexError, TypeError):
        return None
    mtime = info[8] if len(info) > 8 else 0
    ctime = info[9] if len(info) > 9 else 0
    # LittleFS reports one-second timestamps. Workspace.write()/remove()
    # additionally forget the module immediately, which covers same-second
    # rewrites made through the harness; a filesystem without timestamp
    # fields falls back to re-importing on every execution.
    if not mtime and not ctime:
        return None
    return (path, size, mtime, ctime)


def _loaded_workspace_file(module):
    if module is None:
        return None
    try:
        filename = module.__file__
    except Exception:
        return None
    return _workspace_file(filename)


@_workspace_cache_locked
def invalidate_workspace_modules():
    """Drop workspace modules whose source changed since the last run."""
    modules = sys.modules
    try:
        names = list(modules)
    except Exception:
        return False
    changed = False
    for name in names:
        try:
            module = modules.get(name)
        except Exception:
            module = None
        path = _loaded_workspace_file(module)
        if path is None:
            continue
        stamp = _workspace_stamp(path)
        if stamp is None or _WORKSPACE_STAMPS.get(name) != stamp:
            try:
                del modules[name]
            except Exception:
                pass
            _WORKSPACE_STAMPS.pop(name, None)
            changed = True
    return changed


@_workspace_cache_locked
def remember_workspace_modules():
    """Record stat stamps for workspace modules after an execution."""
    modules = sys.modules
    stamps = _WORKSPACE_STAMPS
    stamps.clear()
    try:
        names = list(modules)
    except Exception:
        return
    for name in names:
        try:
            module = modules.get(name)
        except Exception:
            module = None
        path = _loaded_workspace_file(module)
        if path is None:
            continue
        stamp = _workspace_stamp(path)
        if stamp is not None:
            stamps[name] = stamp


@_workspace_cache_locked
def forget_workspace_module(path):
    """Drop a loaded workspace module after its file was written/removed."""
    target = _workspace_file(path)
    if target is None:
        return False
    modules = sys.modules
    try:
        names = list(modules)
    except Exception:
        return False
    found = False
    for name in names:
        try:
            module = modules.get(name)
        except Exception:
            module = None
        if _loaded_workspace_file(module) != target:
            continue
        try:
            del modules[name]
        except Exception:
            pass
        _WORKSPACE_STAMPS.pop(name, None)
        found = True
    return found


def _find_matching_paren(source, open_index):
    """Return the close index of a simple one-line parenthesized call."""
    length = len(source)
    cursor = open_index
    depth = 0
    quote = None
    triple = False
    while cursor < length:
        char = source[cursor]
        if quote is not None:
            if char == "\\" and cursor + 1 < length:
                cursor += 2
                continue
            if triple:
                if source.startswith(quote * 3, cursor):
                    cursor += 3
                    quote = None
                    triple = False
                    continue
            elif char == quote:
                quote = None
            elif char in "\r\n":
                return None
            cursor += 1
            continue
        if char in ("'", '"'):
            if source.startswith(char * 3, cursor):
                quote = char
                triple = True
                cursor += 3
                continue
            quote = char
            triple = False
            cursor += 1
            continue
        if char in "\r\n#":
            return None
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                return cursor
        cursor += 1
    return None


def _parse_range_for_header(source, index):
    """Match ``for <identifier> in range(<args>):`` on one header."""
    length = len(source)
    cursor = index + 3
    if cursor >= length or source[cursor] not in " \t":
        return None
    cursor = _skip_spaces(source, cursor)
    if cursor >= length:
        return None
    first = source[cursor]
    if not (first == "_" or ("a" <= first <= "z")
            or ("A" <= first <= "Z")):
        return None
    target_start = cursor
    while cursor < length and _is_identifier_char(source[cursor]):
        cursor += 1
    target = source[target_start:cursor]
    if cursor >= length or source[cursor] not in " \t":
        return None
    cursor = _skip_spaces(source, cursor)
    if not source.startswith("in", cursor):
        return None
    after_in = cursor + 2
    if after_in >= length or source[after_in] not in " \t":
        return None
    cursor = _skip_spaces(source, after_in)
    if not source.startswith("range", cursor):
        return None
    after_range = cursor + 5
    if after_range < length and _is_identifier_char(source[after_range]):
        return None
    cursor = _skip_spaces(source, after_range)
    if cursor >= length or source[cursor] != "(":
        return None
    open_paren = cursor
    close = _find_matching_paren(source, open_paren)
    if close is None:
        return None
    cursor = _skip_spaces(source, close + 1)
    if cursor >= length or source[cursor] != ":":
        return None
    return target, source[open_paren + 1:close], cursor


def _for_body_span(source, for_index, colon):
    """Return (body_start, body_end, unit) for a simple indented for suite."""
    length = len(source)
    line_start = source.rfind("\n", 0, for_index) + 1
    header_indent = source[line_start:for_index]
    if "\t" in header_indent:
        return None
    cursor = colon + 1
    while cursor < length and source[cursor] in " \t":
        cursor += 1
    if cursor < length and source[cursor] == "\r":
        cursor += 1
    if cursor >= length or source[cursor] != "\n":
        return None
    body_start = cursor + 1
    if body_start >= length:
        return None
    line_end = source.find("\n", body_start)
    if line_end < 0:
        line_end = length
    raw = source[body_start:line_end]
    if raw.endswith("\r"):
        raw = raw[:-1]
    if "\t" in raw:
        return None
    stripped = raw.lstrip(" ")
    if not stripped or stripped[0] == "#":
        return None
    body_indent = raw[:len(raw) - len(stripped)]
    if (not body_indent.startswith(header_indent)
            or len(body_indent) <= len(header_indent)):
        return None
    unit = body_indent[len(header_indent):]
    if not unit:
        return None
    body_end = _block_end(source, body_start, len(header_indent))
    if body_end < length:
        end_line = source.find("\n", body_end)
        if end_line < 0:
            end_line = length
        tail = source[body_end:end_line].lstrip(" \t")
        if (tail.startswith("else") and len(tail) > 4
                and tail[4] in " \t:"):
            return None
        if tail.startswith("else:"):
            return None
    return body_start, body_end, unit


def _next_code_is_else(source, cursor):
    length = len(source)
    while cursor < length:
        end = source.find("\n", cursor)
        if end < 0:
            end = length
        raw = source[cursor:end]
        if raw.endswith("\r"):
            raw = raw[:-1]
        stripped = raw.lstrip(" \t")
        if stripped and stripped[0] != "#":
            return (stripped.startswith("else")
                    and (len(stripped) == 4
                         or stripped[4] in " \t:"))
        cursor = end + 1
    return False


def _for_inline_suite(source, colon):
    """Return (suite_text, region_end) for a simple single-line for suite."""
    length = len(source)
    cursor = colon + 1
    while cursor < length and source[cursor] in " \t":
        cursor += 1
    end = source.find("\n", cursor)
    if end < 0:
        return None
    raw = source[cursor:end]
    if raw.endswith("\r"):
        return None
    if not raw or raw[0] == "#":
        return None
    if raw.rstrip(" \t").endswith("\\"):
        return None
    if _next_code_is_else(source, end + 1):
        return None
    return raw, end + 1


def _contains_break(text):
    """Conservatively detect a break keyword outside strings/comments."""
    index = 0
    length = len(text)
    while index < length:
        char = text[index]
        if char in ("'", '"'):
            quote = char
            if text.startswith(char * 3, index):
                end = text.find(char * 3, index + 3)
                while end > 0 and text[end - 1] == "\\":
                    end = text.find(char * 3, end + 3)
                if end < 0:
                    return True
                index = end + 3
                continue
            index += 1
            while index < length:
                char = text[index]
                if char == "\\":
                    index += 2
                    continue
                index += 1
                if char == quote or char in "\r\n":
                    break
            continue
        if char == "#":
            end = text.find("\n", index)
            if end < 0:
                return False
            index = end + 1
            continue
        if _is_identifier_char(char):
            start = index
            while index < length and _is_identifier_char(text[index]):
                index += 1
            if text[start:index] == "break":
                return True
            continue
        index += 1
    return False


def _body_allows_chunk(body):
    if "'''" in body or '"""' in body:
        return False
    if "\\\n" in body or "\\\r\n" in body or "\t" in body:
        return False
    return not _contains_break(body)


def _indent_body(body, unit):
    lines = body.split("\n")
    for index in range(len(lines)):
        if lines[index].strip():
            lines[index] = unit + lines[index]
    return "\n".join(lines)


def _line_indent(source, index):
    cursor = index - 1
    while cursor >= 0 and source[cursor] not in "\r\n":
        cursor -= 1
    start = cursor + 1
    end = start
    while end < len(source) and source[end] in " \t":
        end += 1
    return source[start:end]


def _function_body_span(source, index, colon):
    """Return (body_start, body_end) for a multiline def body, or None."""
    length = len(source)
    line_start = source.rfind("\n", 0, index) + 1
    header_indent = source[line_start:index]
    if "\t" in header_indent:
        return None
    cursor = colon + 1
    while cursor < length and source[cursor] in " \t":
        cursor += 1
    if cursor < length and source[cursor] == "#":
        newline = source.find("\n", cursor)
        if newline < 0:
            return None
        cursor = newline
    if cursor < length and source[cursor] == "\r":
        cursor += 1
    if cursor >= length or source[cursor] != "\n":
        return None
    line_start = cursor + 1
    while line_start < length:
        line_end = source.find("\n", line_start)
        if line_end < 0:
            line_end = length
        raw = source[line_start:line_end]
        if raw.endswith("\r"):
            raw = raw[:-1]
        stripped = raw.lstrip(" \t")
        if stripped and stripped[0] != "#":
            if "\t" in raw or "\t" in header_indent:
                return None
            indent = raw[:len(raw) - len(stripped)]
            if (len(indent) <= len(header_indent)
                    or not indent.startswith(header_indent)):
                return None
            body_end = _block_end(source, line_start, len(header_indent))
            return line_start, body_end
        line_start = line_end + 1
    return None


def instrument_source(source):
    """Rewrite hot loops to cooperative checks with low per-iteration cost.

    A plain ``for i in range(...)`` loop is split into native ``range``
    chunks of 256 iterations. ``__h_range__`` is the captured builtin range;
    ``__h_poll__`` performs one full deadline/cancel/watchdog check per chunk.
    The loop target keeps its normal last-value/continue semantics. Indented
    bodies and simple single-line suites are supported; loops with ``break``,
    ``else``, tabs, multiline strings/continuations or unusual formatting keep
    the existing ``__harness_range`` (DeadlineRange) fallback.

    Other ``range(...)`` expression uses still become ``__harness_range``.
    A ``while <condition>:`` gate counts down in the condition itself:
    ``while ((__h__ := __h__ - 1) or __h_poll__()) and (<condition>):``.
    The fast path is a single integer decrement/truth test without a Python
    call; only
    when the adaptive window reaches zero does ``__h_poll__`` run and reset it.
    Inside functions/classes the injected ``global __h__`` line keeps that
    shared gate counter in the exec scope rather than creating a local
    binding. The trailing double underscores also avoid class name mangling.

    The scanner skips strings/comments and leaves attribute/method names alone.
    Functions decorated with ``@micropython.viper`` or ``@micropython.native``
    are copied verbatim: viper only accepts int/ptr locals and rejects the
    injected object calls with ViperTypeError. ``from micropython import
    viper``/``native`` aliases are tracked while scanning.
    """
    root_source = source
    temp_counter = [0]

    def transform(text, viper_names, in_function, scope_state):
        out = []
        index = 0
        length = len(text)
        quote = None
        triple = False
        while index < length:
            char = text[index]
            if quote is not None:
                out.append(char)
                if char == "\\" and index + 1 < length:
                    out.append(text[index + 1])
                    index += 2
                    continue
                if triple:
                    if text.startswith(quote * 3, index):
                        out.append(text[index + 1:index + 3])
                        index += 3
                        quote = None
                        triple = False
                        continue
                elif char == quote:
                    quote = None
                index += 1
                continue
            if char in ("'", '"'):
                if text.startswith(char * 3, index):
                    quote = char
                    triple = True
                    out.append(text[index:index + 3])
                    index += 3
                    continue
                quote = char
                triple = False
                out.append(char)
                index += 1
                continue
            if char == "#":
                end = text.find("\n", index)
                if end < 0:
                    out.append(text[index:])
                    break
                out.append(text[index:end])
                index = end
                continue
            if (char == "f"
                    and text.startswith("from", index)
                    and _line_starts_blank(text, index)):
                imported = _micropython_imports(text, index)
                if imported:
                    for name in imported:
                        if name not in viper_names:
                            viper_names.append(name)
            if (char == "i"
                    and text.startswith("import", index)
                    and _line_starts_blank(text, index)):
                for alias in _module_import_aliases(text, index):
                    for suffix in (".viper", ".native"):
                        name = alias + suffix
                        if name not in viper_names:
                            viper_names.append(name)
            if char == "@" and _line_starts_blank(text, index):
                end = _viper_block_end(text, index, viper_names)
                if end is not None:
                    out.append(text[index:end])
                    index = end
                    continue
            if (char in ("d", "a", "c") and _line_starts_blank(text, index)):
                is_def = False
                if (char == "d" and text.startswith("def", index)
                        and index + 3 < length
                        and text[index + 3] in " \t"):
                    is_def = True
                elif (char == "a" and text.startswith("async", index)
                        and index + 5 < length
                        and text[index + 5] in " \t"):
                    cursor = _skip_spaces(text, index + 5)
                    if (text.startswith("def", cursor)
                            and cursor + 3 < length
                            and text[cursor + 3] in " \t"):
                        is_def = True
                elif (char == "c" and text.startswith("class", index)
                        and index + 5 < length
                        and text[index + 5] in " \t"):
                    # Class bodies have their own namespace and name-mangle
                    # double-underscore identifiers; __h__ ends with two
                    # underscores, so it stays unmangled in the injected
                    # global binding.
                    is_def = True
                if is_def:
                    scan_start = index + (5 if char == "c" else 3)
                    colon = _find_while_colon(text, scan_start)
                    if colon is not None:
                        span = _function_body_span(text, index, colon)
                        if span is not None:
                            body_start, body_end = span
                            out.append(text[index:body_start])
                            out.append(transform(
                                text[body_start:body_end],
                                viper_names, True, [False]))
                            index = body_end
                            continue
            if (char == "f" and text.startswith("for", index)
                    and _line_starts_blank(text, index)):
                parsed = _parse_range_for_header(text, index)
                if parsed is not None:
                    target, args, colon = parsed
                    span = _for_body_span(text, index, colon)
                    inline = (
                        _for_inline_suite(text, colon)
                        if span is None else None)
                    if span is not None or inline is not None:
                        header_indent = _line_indent(text, index)
                        eligible = "\t" not in header_indent
                        if span is not None:
                            body_start, body_end, unit = span
                            body_text = text[body_start:body_end]
                            eligible = (
                                eligible and _body_allows_chunk(body_text))
                        else:
                            suite, body_end = inline
                            eligible = (
                                eligible and _body_allows_chunk(suite))
                        if eligible:
                            number = temp_counter[0]
                            while True:
                                range_name = "__h_r%d__" % number
                                index_name = "__h_i%d__" % number
                                if (range_name not in root_source
                                        and index_name not in root_source):
                                    break
                                number += 1
                            temp_counter[0] = number + 1
                            out.append("%s = __h_range__(%s)\n" % (
                                range_name, args))
                            out.append(header_indent + "for %s in __h_range__(0, len(%s), 256):\n" % (
                                index_name, range_name))
                            if span is not None:
                                transformed_body = transform(
                                    body_text, viper_names, in_function,
                                    scope_state)
                                out.append(header_indent + unit
                                           + "__h_poll__()\n")
                                out.append(header_indent + unit
                                           + "for %s in %s[%s:%s + 256]:\n" % (
                                               target, range_name,
                                               index_name, index_name))
                                out.append(_indent_body(transformed_body,
                                                        unit))
                            else:
                                transformed_suite = transform(
                                    suite, viper_names, in_function,
                                    scope_state)
                                unit = "    "
                                out.append(header_indent + unit
                                           + "__h_poll__()\n")
                                out.append(header_indent + unit
                                           + "for %s in %s[%s:%s + 256]:\n" % (
                                               target, range_name,
                                               index_name, index_name))
                                out.append(header_indent + unit + unit
                                           + transformed_suite + "\n")
                            index = body_end
                            continue
            if text.startswith("range", index):
                previous = text[index - 1] if index > 0 else ""
                if not (_is_identifier_char(previous) or previous == "."):
                    cursor = index + 5
                    while cursor < length and text[cursor] in " \t":
                        cursor += 1
                    if cursor < length and text[cursor] == "(":
                        out.append("__harness_range")
                        index += 5
                        continue
            if text.startswith("while", index):
                previous = text[index - 1] if index > 0 else ""
                if not _is_identifier_char(previous) and previous != ".":
                    cursor = index + 5
                    if cursor < length and text[cursor] in " \t(":
                        cursor = _skip_spaces(text, cursor)
                        if _is_true_while_condition(text, cursor):
                            if in_function and not scope_state[0]:
                                scope_state[0] = True
                                out.append("global __h__\n"
                                           + _line_indent(text, index))
                            out.append(
                                "while ((__h__ := __h__ - 1) or __h_poll__()) and ")
                            index = cursor
                            continue
                        colon = _find_while_colon(text, cursor)
                        if colon is not None:
                            condition = text[cursor:colon]
                            stripped = condition.lstrip()
                            if not (stripped.startswith("__harness_check(")
                                    or stripped.startswith("__h_tick(")
                                    or stripped.startswith("((__h__ :=")):
                                if in_function and not scope_state[0]:
                                    scope_state[0] = True
                                    out.append("global __h__\n"
                                               + _line_indent(text, index))
                                out.append(
                                    "while ((__h__ := __h__ - 1) or __h_poll__()) and (")
                                out.append(condition)
                                out.append(")")
                                index = colon
                                continue
            out.append(char)
            index += 1
        return "".join(out)

    return transform(source, [], False, [False])


class RoutingTime:
    """Module-like time proxy that routes sleeps to the calling thread.

    MicroPython's built-in modules reject setattr, so the executor temporarily
    replaces sys.modules['time']/['utime'] instead of patching module members.
    Several executions may run at once (background jobs on worker threads plus
    foreground code on the main thread), so the proxy looks up the active
    execution context by thread id instead of capturing one closure.
    """

    def __init__(self, runtime):
        self._runtime = runtime

    def __getattr__(self, name):
        return getattr(self._runtime.real_time, name)

    def sleep(self, seconds):
        return self._runtime.sleep(seconds)

    def sleep_ms(self, milliseconds):
        return self._runtime.sleep_ms(milliseconds)

    def sleep_us(self, microseconds):
        return self._runtime.sleep_us(microseconds)


class ExecutionRuntime:
    """Process-wide cooperative-execution registry.

    One time proxy and one ``__harness_check`` builtin are installed while any
    execution is active. Each thread has a stack of contexts so a nested
    Executor (for example a workspace script started by generated code) can
    temporarily replace the outer deadline and restore it afterwards.
    """

    def __init__(self):
        self.real_time = time
        self.lock = _thread.allocate_lock() if _thread is not None else None
        self.stacks = {}
        self.installed = 0
        self.proxy = RoutingTime(self)
        self.saved_modules = []
        self.builtin_dict = None
        self.builtin_previous = None
        self.builtin_had = False
        self.builtin_patched = False
        self.print_previous = None
        self.print_patched = False

    @staticmethod
    def _ident():
        return _thread.get_ident() if _thread is not None else 0

    def _acquire(self):
        if self.lock is not None:
            self.lock.acquire()

    def _release(self):
        if self.lock is not None:
            self.lock.release()

    def register(self, context):
        self._acquire()
        try:
            if self.installed == 0:
                self._install()
            thread_id = self._ident()
            stack = self.stacks.get(thread_id)
            if stack is None:
                stack = []
                self.stacks[thread_id] = stack
            stack.append(context)
            self.installed += 1
        finally:
            self._release()

    def unregister(self, context=None):
        self._acquire()
        try:
            thread_id = self._ident()
            stack = self.stacks.get(thread_id)
            if not stack:
                return
            if context is None:
                stack.pop()
            else:
                removed = False
                for index in range(len(stack) - 1, -1, -1):
                    if stack[index] is context:
                        stack.pop(index)
                        removed = True
                        break
                if not removed:
                    return
            if not stack:
                self.stacks.pop(thread_id, None)
            if self.installed > 0:
                self.installed -= 1
            if self.installed == 0:
                self._restore()
        finally:
            self._release()

    def current(self):
        stack = self.stacks.get(self._ident())
        if not stack:
            return None
        return stack[-1]

    def check(self):
        # Inline current()/ _ident(): this runs on every explicit checkpoint
        # in dynamically loaded code, where the per-call dispatch overhead is
        # measurable on the ESP32-S3.
        if _GET_IDENT is not None:
            stack = self.stacks.get(_GET_IDENT())
        else:
            stack = self.stacks.get(0)
        if stack:
            stack[-1]["check"]()

    def sleep(self, seconds):
        context = self.current()
        if context is None:
            return self.real_time.sleep(seconds)
        return context["sleep"](seconds)

    def sleep_ms(self, milliseconds):
        context = self.current()
        if context is None:
            if hasattr(self.real_time, "sleep_ms"):
                return self.real_time.sleep_ms(milliseconds)
            return self.real_time.sleep(milliseconds / 1000.0)
        return context["sleep_ms"](milliseconds)

    def sleep_us(self, microseconds):
        context = self.current()
        if context is None:
            if hasattr(self.real_time, "sleep_us"):
                return self.real_time.sleep_us(microseconds)
            return self.real_time.sleep(microseconds / 1000000.0)
        return context["sleep_us"](microseconds)

    def print(self, *args, **kwargs):
        """Route print() to an isolated worker's writer when one is active."""
        context = self.current()
        if context is not None and context.get("print") is not None:
            return context["print"](*args, **kwargs)
        if self.print_previous is not None:
            return self.print_previous(*args, **kwargs)
        return None

    def _install(self):
        self.saved_modules = []
        for key in ("time", "utime"):
            try:
                original = sys.modules.get(key)
            except Exception:
                original = None
            self.saved_modules.append((key, original))
            try:
                sys.modules[key] = self.proxy
            except Exception:
                pass
        self.builtin_dict = None
        self.builtin_previous = None
        self.builtin_had = False
        self.builtin_patched = False
        self.print_previous = None
        self.print_patched = False
        if builtins is None:
            return
        try:
            candidate = getattr(builtins, "__dict__", None)
            if isinstance(candidate, dict):
                self.builtin_dict = candidate
        except Exception:
            self.builtin_dict = None
        if self.builtin_dict is not None:
            self.builtin_had = "__harness_check" in self.builtin_dict
            self.builtin_previous = self.builtin_dict.get("__harness_check")
        else:
            try:
                self.builtin_previous = builtins.__harness_check
                self.builtin_had = True
            except Exception:
                pass
        if self.builtin_dict is not None:
            self.print_previous = self.builtin_dict.get("print")
        else:
            try:
                self.print_previous = builtins.print
            except Exception:
                self.print_previous = None
        try:
            if self.builtin_dict is not None:
                # CPython exposes the live module dict here; assigning the
                # module attribute alone can be invisible to nested exec.
                self.builtin_dict["__harness_check"] = self.check
                self.builtin_dict["print"] = self.print
            builtins.__harness_check = self.check
            builtins.print = self.print
            self.builtin_patched = True
            self.print_patched = True
        except Exception:
            try:
                builtins.__harness_check = self.check
                builtins.print = self.print
                self.builtin_patched = True
                self.print_patched = True
            except Exception:
                self.builtin_patched = False
                self.print_patched = False

    def _restore(self):
        for key, original in self.saved_modules:
            try:
                if original is None:
                    try:
                        del sys.modules[key]
                    except KeyError:
                        pass
                else:
                    sys.modules[key] = original
            except Exception:
                pass
        self.saved_modules = []
        if self.builtin_patched:
            if self.builtin_dict is not None:
                try:
                    if self.builtin_had:
                        self.builtin_dict["__harness_check"] = self.builtin_previous
                    else:
                        del self.builtin_dict["__harness_check"]
                except Exception:
                    pass
            try:
                if self.builtin_had:
                    builtins.__harness_check = self.builtin_previous
                else:
                    del builtins.__harness_check
            except Exception:
                pass
        if self.print_patched:
            if self.builtin_dict is not None:
                try:
                    if self.print_previous is not None:
                        self.builtin_dict["print"] = self.print_previous
                except Exception:
                    pass
            try:
                if self.print_previous is not None:
                    builtins.print = self.print_previous
            except Exception:
                pass
        self.builtin_patched = False
        self.print_patched = False


_RUNTIME = None
_RUNTIME_LOCK = _thread.allocate_lock() if _thread is not None else None


def execution_runtime():
    global _RUNTIME
    runtime = _RUNTIME
    if runtime is not None:
        return runtime
    if _RUNTIME_LOCK is not None:
        _RUNTIME_LOCK.acquire()
    try:
        if _RUNTIME is None:
            _RUNTIME = ExecutionRuntime()
        return _RUNTIME
    finally:
        if _RUNTIME_LOCK is not None:
            _RUNTIME_LOCK.release()


def _writer_print(writer):
    """print() replacement for isolated worker executions.

    Background jobs capture their output through this injected builtin instead
    of replacing sys.stdout/os.dupterm, which are process-wide and would mix
    output from concurrent jobs and foreground code.
    """
    def harness_print(*args, **kwargs):
        sep = kwargs.get("sep", " ")
        end = kwargs.get("end", "\n")
        if sep is None:
            sep = " "
        if end is None:
            end = "\n"
        parts = []
        for value in args:
            parts.append(str(value))
        text = sep.join(parts) + end
        target = kwargs.get("file")
        try:
            if target is not None:
                target.write(text)
            else:
                writer.write(text)
        except Exception:
            try:
                writer.write(text)
            except Exception:
                pass
    return harness_print


class Executor:
    def __init__(self, device=None, output_limit=4096, recovery=None,
                 timeout_s=20, max_timeout_s=300, feed=None,
                 cancel_check=None, isolated_output=False):
        self.device = device
        self.output_limit = output_limit
        self.recovery = recovery
        self.timeout_s = timeout_s
        self.max_timeout_s = max_timeout_s
        self.feed = feed
        self.cancel_check = cancel_check
        self.main_runner = None
        # Worker-thread executions must not touch os.dupterm/sys.stdout: those
        # are process-wide, and a background job would steal the foreground
        # terminal. They capture print() through a per-job writer instead.
        self.isolated_output = isolated_output

    def execute(self, source, filename="<agent>", timeout_s=None):
        if (self.main_runner is not None
                and not self.main_runner.on_main_thread()):
            return self.main_runner.run_on_main(
                lambda: self._execute_local(source, filename, timeout_s),
                hold_feed=True,
            )
        return self._execute_local(source, filename, timeout_s)

    def _execute_local(self, source, filename="<agent>", timeout_s=None):
        writer = BufferWriter(self.output_limit)
        isolated = bool(self.isolated_output)
        duplicate_terminal = (not isolated) and hasattr(os, "dupterm")
        original_stdout = sys.stdout
        original_stderr = sys.stderr
        previous_terminal = None
        started = self._ticks()
        timeout = self._resolve_timeout(timeout_s)
        deadline = None
        if timeout > 0:
            deadline = self._ticks_add(started, timeout * 1000)
        error = ""
        ok = False
        timed_out = False
        cancelled = False
        marked = False
        runtime = execution_runtime()
        registered = False

        # Instrumented while conditions and explicit __harness_check() calls
        # share the exec-scope budget in gate_scope["__h__"]; DeadlineRange's
        # 256-iteration gate, chunked range loops and sleep chunks call poll()
        # directly so those low-frequency hooks always check in full. The
        # while fast path is an inline integer decrement/truth test with no
        # Python call; clock functions, the cancel callback and the watchdog
        # feed are resolved once per execution, and full polling happens only
        # when the adaptive window expires. Measured on the reference board:
        # a Python call costs ~6 us, ticks_ms ~3 us and a bound method ~7 us.
        real_time = runtime.real_time
        if (hasattr(real_time, "ticks_ms")
                and hasattr(real_time, "ticks_diff")):
            clock_now = real_time.ticks_ms
            clock_diff = real_time.ticks_diff
        else:
            monotonic = real_time.monotonic

            def clock_now():
                return int(monotonic() * 1000)

            def clock_diff(left, right):
                return left - right

        # Sub-millisecond sleeps need a finer clock; ticks_ms alone would
        # round a 500 us delay up to 1 ms and a 1500 us delay down to 1 ms.
        if (hasattr(real_time, "ticks_us")
                and hasattr(real_time, "ticks_diff")):
            micro_now = real_time.ticks_us
            micro_diff = real_time.ticks_diff
        elif hasattr(real_time, "monotonic_ns"):
            def micro_now():
                return real_time.monotonic_ns() // 1000

            def micro_diff(left, right):
                return left - right
        else:
            micro_now = None
            micro_diff = None

        cancel = self.cancel_check
        feed = self.feed
        cancel_poll_ms = 25
        feed_poll_ms = 250
        # Cooperative polls are amortised over loop iterations. The window
        # grows only while checks stay cheap (span <= 2 ms for the whole
        # window) and collapses to one iteration as soon as a loop body is
        # slow, so a blocking body cannot stretch the deadline, stop or
        # watchdog latency to dozens of iterations. A hard cap of 32 also
        # bounds the blind window when a fast loop is followed by a slow one.
        window = 1
        polled = clock_now()
        next_cancel = polled
        next_feed = polled
        gate_scope = {}

        def poll():
            nonlocal window, polled, next_cancel, next_feed
            moment = clock_now()
            if cancel is not None and clock_diff(moment, next_cancel) >= 0:
                next_cancel = moment + cancel_poll_ms
                try:
                    stop = cancel()
                except Exception:
                    stop = False
                if stop:
                    raise ExecutionCancelled("Execution stop requested")
            if deadline is not None and clock_diff(moment, deadline) >= 0:
                raise ExecutionTimeout(
                    "Execution exceeded %s second(s)" % timeout
                )
            if feed is not None and clock_diff(moment, next_feed) >= 0:
                next_feed = moment + feed_poll_ms
                try:
                    feed()
                except Exception:
                    pass
            span = clock_diff(moment, polled)
            polled = moment
            if span <= 2:
                window = 32
            elif span <= 8:
                window = 16
            elif span <= 20:
                window = 4
            elif span <= 50:
                window = 2
            else:
                window = 1
            gate_scope["__h__"] = window

        def check():
            # Explicit __harness_check() and the inline while gate share the
            # same exec-scope budget in __h__. Only a decrement/compare runs
            # on the fast path; the full poll is amortised over the adaptive
            # window. Range's 256-iteration chunk gate and sleep chunks call
            # poll() directly so those low-frequency hooks always check in
            # full.
            remaining = gate_scope["__h__"] - 1
            if remaining > 0:
                gate_scope["__h__"] = remaining
                return
            gate_scope["__h__"] = 0
            poll()

        tick = check

        def gate_poll():
            # Called once per 256-iteration native range chunk, and whenever
            # an inline while counter reaches zero.
            poll()
            return True

        # Always use the real time module captured by the runtime. During
        # concurrent executions sys.modules['time'] is the routing proxy, and
        # sleeping through it here would recurse.
        original_sleep = getattr(runtime.real_time, "sleep", None)
        original_sleep_ms = getattr(runtime.real_time, "sleep_ms", None)
        original_sleep_us = getattr(runtime.real_time, "sleep_us", None)

        def sleep_ms(milliseconds):
            remaining_ms = int(milliseconds)
            while remaining_ms > 0:
                poll()
                if deadline is None:
                    # Even without a deadline, chunk long sleeps so cancel
                    # requests and watchdog feeds are observed periodically.
                    step = remaining_ms if remaining_ms < 1000 else 1000
                else:
                    available = -self._elapsed(deadline)
                    if available <= 0:
                        raise ExecutionTimeout(
                            "Execution exceeded %s second(s)" % timeout
                        )
                    step = remaining_ms if remaining_ms < available else available
                    if step > 1000:
                        step = 1000
                if original_sleep_ms is not None:
                    original_sleep_ms(step)
                elif original_sleep is not None:
                    original_sleep(step / 1000.0)
                else:
                    runtime.real_time.sleep(step / 1000.0)
                remaining_ms -= step

        def sleep(seconds):
            poll()
            if deadline is None and self.cancel_check is None:
                if original_sleep is not None:
                    return original_sleep(seconds)
                return None
            total_us = int(float(seconds) * 1000000)
            if total_us <= 0:
                return None
            whole_ms, rem_us = divmod(total_us, 1000)
            if whole_ms:
                sleep_ms(whole_ms)
            if rem_us:
                busy_sleep_us(rem_us)
            return None

        def busy_sleep_us(microseconds):
            # Poll about every 100 us so stop/deadline/watchdog stay
            # responsive without turning a short hardware pulse into a
            # full scheduler round trip.
            if micro_now is None:
                if original_sleep_us is not None:
                    original_sleep_us(microseconds)
                elif original_sleep is not None:
                    original_sleep(microseconds / 1000000.0)
                poll()
                return None
            started_us = micro_now()
            last_poll = started_us
            while micro_diff(micro_now(), started_us) < microseconds:
                moment = micro_now()
                if micro_diff(moment, last_poll) >= 100:
                    poll()
                    last_poll = moment
            return None

        def sleep_us(microseconds):
            poll()
            if deadline is None and self.cancel_check is None:
                if original_sleep_us is not None:
                    return original_sleep_us(microseconds)
                if original_sleep is not None:
                    return original_sleep(float(microseconds) / 1000000.0)
                return None
            total_us = int(microseconds)
            if total_us <= 0:
                return None
            # Whole milliseconds go through sleep_ms() (deadline-aware chunks);
            # the remainder busy-waits at microsecond precision. The old code
            # rounded both directions to 1 ms and broke 1-Wire/DHT timing.
            whole_ms, rem_us = divmod(total_us, 1000)
            if whole_ms:
                sleep_ms(whole_ms)
            if rem_us:
                busy_sleep_us(rem_us)
            return None

        instrumented = deadline is not None or self.cancel_check is not None
        compile_stage = False
        context = None
        registered = False
        dupterm_installed = False
        stdout_swapped = False
        previous_terminal = None
        try:
            if instrumented:
                context = {
                    "check": check,
                    "sleep": sleep,
                    "sleep_ms": sleep_ms,
                    "sleep_us": sleep_us,
                    "print": _writer_print(writer) if isolated else None,
                }
                try:
                    runtime.register(context)
                    registered = True
                except Exception:
                    registered = False

            if duplicate_terminal:
                previous_terminal = os.dupterm(writer)
                dupterm_installed = True
            elif not isolated:
                stdout_swapped = True
                sys.stdout = writer
                sys.stderr = writer
            try:
                # Drop cached /workspace modules before compiling or running:
                # MicroPython never revalidates them, so a driver edited since
                # the previous run would otherwise execute stale bytecode.
                try:
                    invalidate_workspace_modules()
                except Exception:
                    pass
                # Instrument when there is a deadline or a cooperative cancel
                # source. Infinite background jobs (timeout=0) still need
                # while/range checkpoints for stop requests and watchdog feeds.
                compiled_source = (
                    instrument_source(source) if instrumented else source)
                compile_stage = True
                # compile_source retries up to three attempts; if it raises,
                # every retry was consumed.
                code = compile_source(compiled_source, filename)
                compile_stage = False
                if self.recovery is not None:
                    self.recovery.begin(source)
                    marked = True
                gc.collect()
                scope = gate_scope
                scope["__name__"] = "__agent__"
                scope["device"] = self.device
                scope["__harness_check"] = check
                if isolated:
                    scope["print"] = _writer_print(writer)
                if instrumented:
                    scope["__harness_range"] = (
                        lambda *args: DeadlineRange(poll, *args)
                    )
                    # Keep the name in sync with instrument_source(): the
                    # short form avoids a measured hash-lookup penalty in
                    # MicroPython's exec globals map.
                    scope["__h_tick"] = tick
                    scope["__h_range__"] = range
                    scope["__h_poll__"] = gate_poll
                # Explicit __harness_check() also works without
                # instrumentation; keep this key last to preserve the
                # measured global-map layout for the hot while gate.
                scope["__h__"] = window
                exec(code, scope)
                ok = True
            except ExecutionTimeout as exc:
                timed_out = True
                error = "ExecutionTimeout: %s" % exc
            except ExecutionCancelled as exc:
                cancelled = True
                error = "ExecutionCancelled: %s" % exc
            except BaseException as exc:
                error = "%s: %s" % (type(exc).__name__, exc)
                if compile_stage and isinstance(exc, MemoryError):
                    error += _compile_memory_note(source, 2)
                error_limit = min(512, self.output_limit)
                if len(error) > error_limit:
                    error = error[:max(0, error_limit - 22)] + "\n...[error truncated]"
                self._print_exception(exc, writer)
        finally:
            # Every cleanup step is independent: one failing restore must not
            # skip the others or mask the execution result.
            if marked and self.recovery is not None:
                try:
                    self.recovery.end()
                except Exception:
                    pass
            if dupterm_installed:
                try:
                    os.dupterm(previous_terminal)
                except Exception:
                    pass
            elif stdout_swapped:
                try:
                    sys.stdout = original_stdout
                except Exception:
                    pass
                try:
                    sys.stderr = original_stderr
                except Exception:
                    pass
            if registered:
                try:
                    runtime.unregister(context)
                except Exception:
                    pass
            try:
                # Stamp the workspace modules that survived this run so the
                # next execution can tell whether their source changed.
                remember_workspace_modules()
            except Exception:
                pass
            try:
                gc.collect()
            except Exception:
                pass
        return ExecutionResult(
            ok,
            writer.getvalue(),
            error,
            self._elapsed(started),
            duplicate_terminal,
            timed_out,
            cancelled,
        )

    def _resolve_timeout(self, timeout_s):
        raw = self.timeout_s if timeout_s is None else timeout_s
        try:
            numeric = float(raw)
        except (TypeError, ValueError):
            try:
                numeric = float(self.timeout_s or 0)
            except (TypeError, ValueError):
                numeric = 0.0
        if numeric <= 0:
            return 0
        try:
            value = int(numeric)
        except (OverflowError, ValueError):
            value = 0
        # A positive fractional timeout must not silently become 0 (infinite).
        if numeric > value:
            value += 1
        if value < 1:
            value = 1
        try:
            maximum = int(self.max_timeout_s or 0)
        except (TypeError, ValueError):
            maximum = 0
        if maximum > 0 and value > maximum:
            value = maximum
        return value

    @staticmethod
    def _ticks_add(value, delta):
        if hasattr(time, "ticks_add"):
            return time.ticks_add(value, delta)
        return value + delta

    @staticmethod
    def _print_exception(exc, writer):
        if hasattr(sys, "print_exception"):
            sys.print_exception(exc, writer)
        else:
            import traceback
            traceback.print_exc(file=writer)

    @staticmethod
    def _ticks():
        if hasattr(time, "ticks_ms"):
            return time.ticks_ms()
        return int(time.monotonic() * 1000)

    @staticmethod
    def _elapsed(started):
        if hasattr(time, "ticks_diff"):
            return time.ticks_diff(time.ticks_ms(), started)
        return int(time.monotonic() * 1000) - started
