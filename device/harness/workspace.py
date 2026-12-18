import os

from .config import _replace, join_path, read_text, write_text
from .executor import forget_workspace_module


class WorkspaceError(Exception):
    pass


# find must stay below the watchdog/20s turn budget even when the workspace is
# full. Literal find reads every file, so it gets a 1 MB budget; regex walks
# matches (or lines) in Python, so it keeps a smaller 512 KB budget.
FIND_SCAN_BYTES = 1024 * 1024
FIND_REGEX_SCAN_BYTES = 512 * 1024
FIND_REGEX_MATCH_LIMIT = 4096
FIND_DISPLAY_PROBE_FACTOR = 32
READ_CHUNK_BYTES = 8192


def _decode_utf8(data):
    try:
        return data.decode("utf-8")
    except (UnicodeError, ValueError):
        raise WorkspaceError("Workspace file is not valid UTF-8 text")


def _normalize_text_chunk(text, state):
    """Apply text-mode universal newlines across chunk boundaries.

    Host writes in text mode turn ``\\n`` into ``\\r\\n`` on Windows; the old
    read_text() translated it back. A trailing CR is held in ``state`` until
    the next chunk so a split CRLF pair still collapses to one newline.
    """
    if state[0]:
        text = "\r" + text
        state[0] = False
    if text.endswith("\r"):
        state[0] = True
        text = text[:-1]
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _utf8_complete_length(data):
    """Return the prefix length that ends on a UTF-8 character boundary."""
    size = len(data)
    if size == 0:
        return 0
    start = size - 1
    steps = 0
    while start >= 0 and steps < 3 and (data[start] & 0xC0) == 0x80:
        start -= 1
        steps += 1
    if start < 0:
        return 0
    lead = data[start]
    if lead < 0x80:
        need = 1
    elif lead & 0xE0 == 0xC0:
        need = 2
    elif lead & 0xF0 == 0xE0:
        need = 3
    elif lead & 0xF8 == 0xF0:
        need = 4
    else:
        # Invalid lead byte: let the decoder report it instead of silently
        # splitting the buffer.
        return size
    if size - start < need:
        return start
    return size


def _read_text_window(path, offset, limit):
    """Read a character window without holding the whole file in RAM.

    Returns ``(text, total_chars, clamped_offset)``. The file is walked in
    bounded chunks so a 900 KB conversation snapshot cannot be allocated just
    to return its first page.
    """
    offset = max(0, int(offset or 0))
    limit = max(0, int(limit))
    parts = []
    collected = 0
    total = 0
    carry = b""
    newline_state = [False]
    with open(path, "rb") as handle:
        while True:
            data = handle.read(READ_CHUNK_BYTES)
            if not data:
                break
            if carry:
                data = carry + data
                carry = b""
            cut = _utf8_complete_length(data)
            if cut < len(data):
                carry = data[cut:]
                data = data[:cut]
            if not data:
                continue
            text = _normalize_text_chunk(
                _decode_utf8(data), newline_state)
            start = total
            total += len(text)
            if collected >= limit or total <= offset:
                continue
            lo = max(offset - start, 0)
            hi = min(len(text), offset + limit - start)
            if hi > lo:
                parts.append(text[lo:hi])
                collected += hi - lo
    if carry:
        text = _normalize_text_chunk(_decode_utf8(carry), newline_state)
        start = total
        total += len(text)
        if collected < limit and total > offset:
            lo = max(offset - start, 0)
            hi = min(len(text), offset + limit - start)
            if hi > lo:
                parts.append(text[lo:hi])
                collected += hi - lo
    if newline_state[0]:
        text = "\n"
        start = total
        total += 1
        if collected < limit and total > offset:
            lo = max(offset - start, 0)
            hi = min(1, offset + limit - start)
            if hi > lo:
                parts.append(text[lo:hi])
                collected += hi - lo
    return "".join(parts), total, min(offset, total)


def _read_text_prefix(path, max_bytes):
    """Read at most ``max_bytes`` bytes of UTF-8 text.

    Returns ``(text, truncated)``. The byte budget is enforced before decoding
    so a find scan cannot allocate a file larger than its remaining budget.
    """
    max_bytes = max(1, int(max_bytes))
    parts = []
    carry = b""
    newline_state = [False]
    remaining = max_bytes
    truncated = False
    with open(path, "rb") as handle:
        while remaining > 0:
            data = handle.read(min(READ_CHUNK_BYTES, remaining))
            if not data:
                break
            remaining -= len(data)
            if carry:
                data = carry + data
                carry = b""
            cut = _utf8_complete_length(data)
            if cut < len(data):
                carry = data[cut:]
                data = data[:cut]
            if data:
                parts.append(_normalize_text_chunk(
                    _decode_utf8(data), newline_state))
        if carry or handle.read(1):
            truncated = True
    if newline_state[0]:
        parts.append("\n")
    return "".join(parts), truncated


def _lower_regex_pattern(pattern):
    """Lowercase literal pattern characters but preserve backslash escapes.

    MicroPython's re module has no IGNORECASE flag. Lowercasing both the pattern
    and the text gives case-insensitive matching, but ``\\S``/``\\W``/``\\D``
    and anchors must keep their case.
    """
    result = []
    escaped = False
    for char in pattern:
        if escaped:
            result.append(char)
            escaped = False
        elif char == "\\":
            result.append(char)
            escaped = True
        else:
            result.append(char.lower())
    return "".join(result)


def _line_number_at(text, pos, state):
    """Return a 1-based line number, advancing from the previous hit."""
    last, line = state
    if pos < last:
        last = 0
        line = 1
    line += text.count("\n", last, pos)
    state[0] = pos
    state[1] = line
    return line


def _find_entries_at(text, hits, ctx):
    """Build deduplicated, line-numbered entries for (line, pos) hits."""
    lines_map = {}
    length = len(text)
    for line_no, pos in hits:
        line_start = text.rfind("\n", 0, pos) + 1
        line_end = text.find("\n", pos)
        if line_end < 0:
            line_end = length
        block_start = line_start
        for _ in range(ctx):
            if block_start == 0:
                break
            previous = text.rfind("\n", 0, block_start - 1)
            block_start = 0 if previous < 0 else previous + 1
        block_end = line_end
        for _ in range(ctx):
            if block_end >= length:
                break
            following = text.find("\n", block_end + 1)
            block_end = length if following < 0 else following
        first_line = line_no - text.count("\n", block_start, line_start)
        block = text[block_start:block_end]
        for offset, line in enumerate(block.split("\n")):
            number = first_line + offset
            hit = number == line_no
            if number not in lines_map:
                lines_map[number] = [line, hit]
            elif hit:
                lines_map[number][1] = True
    entries = []
    for number in sorted(lines_map):
        line, hit = lines_map[number]
        if len(line) > 120:
            line = line[:117] + "..."
        entries.append({
            "line": number,
            "text": line,
            "hit": hit,
        })
    return entries


def _word_set(value):
    words = {}
    current = []
    for char in value:
        if ("a" <= char <= "z" or "A" <= char <= "Z"
                or "0" <= char <= "9" or char == "_"):
            current.append(char)
        else:
            if current:
                words["".join(current)] = 1
                current = []
    if current:
        words["".join(current)] = 1
    return words


def _common_prefix(left, right):
    limit = min(len(left), len(right))
    index = 0
    while index < limit and left[index] == right[index]:
        index += 1
    return index


def _common_suffix(left, right):
    limit = min(len(left), len(right))
    index = 0
    while index < limit and left[-1 - index] == right[-1 - index]:
        index += 1
    return index


def _clip_line(line, limit=160):
    line = line.strip()
    if len(line) <= limit:
        return line
    return line[:limit] + "..."


def _nearby_lines(text, match, limit=3):
    """Return the closest lines for a failed exact-text replace match."""
    targets = []
    for line in str(match).replace("\r\n", "\n").split("\n"):
        line = line.strip()
        if line:
            targets.append(line)
    if not targets:
        return []
    target = targets[0]
    target_words = _word_set(target)
    scored = []
    for number, line in enumerate(text.split("\n"), 1):
        stripped = line.strip()
        if not stripped:
            continue
        if stripped == target:
            score = 100000
        else:
            words = _word_set(stripped)
            overlap = 0
            for word in target_words:
                if word in words:
                    overlap += 1
            score = (overlap * 20
                     + _common_prefix(stripped, target)
                     + _common_suffix(stripped, target) // 2)
        if score > 0:
            scored.append((score, number, stripped))
    scored.sort()
    scored.reverse()
    return [(number, line) for score, number, line in scored[:limit]]


class Workspace:
    def __init__(self, root="/", config=None, clean_tmp=False):
        self.config = config
        self.root = join_path(root, "workspace")
        self.tmp = self.root + "/tmp"
        self._mkdir(self.root)
        self._mkdir(self.tmp)
        # /workspace/tmp survives reboots and deploys: the model often keeps
        # reusing a stored script across turns. Cleanup is explicit only
        # (/workspace clean or Workspace(..., clean_tmp=True)).
        if clean_tmp:
            self.clean_tmp()

    def _limit(self, name, default, minimum=1, maximum=1024 * 1024):
        value = self.config.get(name, default) if self.config is not None else default
        try:
            value = int(value)
        except (TypeError, ValueError):
            return default
        return max(minimum, min(value, maximum))

    @staticmethod
    def _text_value(value):
        """Normalize write/append/replace input in one place."""
        if isinstance(value, (bytes, bytearray)):
            try:
                return bytes(value).decode()
            except ValueError:
                raise WorkspaceError("Workspace files must be UTF-8 text")
        return str(value)

    def read_limit(self):
        # A single read response is bounded by RAM/browser needs, not by a
        # storage quota; callers can page with offset/limit.
        return self._limit("workspace_read_limit", 131072)

    def list_limit(self):
        return self._limit("workspace_list_limit", 100)

    @staticmethod
    def _mkdir(path):
        try:
            os.mkdir(path)
        except OSError:
            pass

    def _parts(self, relative, allow_empty=True):
        if relative is None:
            relative = ""
        if not isinstance(relative, str):
            raise WorkspaceError("Workspace path must be a string")
        relative = relative.strip()
        if relative == "/workspace":
            relative = ""
        elif relative.startswith("/workspace/"):
            relative = relative[len("/workspace/"):]
        elif relative.startswith("/"):
            raise WorkspaceError("Workspace paths must be relative or start with /workspace")
        parts = []
        for part in relative.split("/"):
            if part in ("", "."):
                continue
            if part == ".." or "\\" in part:
                raise WorkspaceError("Workspace path may not traverse outside /workspace")
            if len(part) > 64:
                raise WorkspaceError("Workspace path component is too long")
            # Match the web file manager: names may use any non-control
            # character (including spaces and non-ASCII text). Restricting the
            # tool to an ASCII whitelist made files that the web UI can show
            # impossible for the model to read or manage.
            for char in part:
                code = ord(char)
                if code < 32 or code == 127:
                    raise WorkspaceError(
                        "Workspace path contains a control character")
            parts.append(part)
        if not parts and not allow_empty:
            raise WorkspaceError("Workspace path is empty")
        return parts

    def path(self, relative, allow_empty=True):
        parts = self._parts(relative, allow_empty)
        path = self.root
        for part in parts:
            path = path + "/" + part
        return path, "/".join(parts)

    def display(self, relative):
        relative = relative.strip("/")
        return "/workspace" if not relative else "/workspace/" + relative

    def _ensure_parent(self, parts):
        path = self.root
        for part in parts[:-1]:
            path = path + "/" + part
            self._mkdir(path)

    def _is_dir(self, path):
        # os.listdir() on a file throws OSError, which is very slow on this
        # port and made summary()/find() spend tens of ms per file. st_mode
        # gives the type without touching the directory contents.
        try:
            mode = os.stat(path)[0]
        except OSError:
            return False
        if mode & 0x4000:
            return True
        if mode == 0:
            # Some ports report mode 0 for both files and directories.
            try:
                os.listdir(path)
                return True
            except OSError:
                return False
        return False

    def stat(self, relative):
        path, clean = self.path(relative)
        if not clean:
            return {"path": "/workspace", "kind": "dir", "size": 0}
        try:
            size = os.stat(path)[6]
        except OSError:
            raise WorkspaceError("Workspace path not found: %s" % self.display(clean))
        is_dir = self._is_dir(path)
        return {
            "path": self.display(clean),
            "kind": "dir" if is_dir else "file",
            "size": 0 if is_dir else size,
        }

    def list(self, relative="", limit=None):
        path, clean = self.path(relative)
        if not self._is_dir(path):
            raise WorkspaceError("Not a workspace directory: %s" % self.display(clean))
        limit = min(limit or self.list_limit(), self.list_limit())
        entries = []
        if hasattr(os, "ilistdir"):
            try:
                raw = list(os.ilistdir(path))
            except OSError:
                self.last_list_truncated = False
                return entries
            for entry in raw:
                name = entry[0]
                kind = entry[1]
                child = path + "/" + name
                is_dir = bool(kind & 0x4000)
                if not is_dir and kind == 0:
                    is_dir = self._is_dir(child)
                size = 0
                if not is_dir:
                    try:
                        size = entry[3]
                    except IndexError:
                        try:
                            size = os.stat(child)[6]
                        except OSError:
                            continue
                    if size is None:
                        try:
                            size = os.stat(child)[6]
                        except OSError:
                            continue
                entries.append({
                    "path": self.display(
                        name if not clean else clean + "/" + name),
                    "kind": "dir" if is_dir else "file",
                    "size": size,
                })
            entries.sort(key=lambda item: item["path"])
            self.last_list_truncated = len(entries) > limit
            return entries[:limit]
        try:
            names = os.listdir(path)
        except OSError:
            self.last_list_truncated = False
            return entries
        for name in sorted(names):
            child = path + "/" + name
            child_relative = name if not clean else clean + "/" + name
            is_dir = self._is_dir(child)
            size = 0
            if not is_dir:
                try:
                    size = os.stat(child)[6]
                except OSError:
                    continue
            entries.append({
                "path": self.display(child_relative),
                "kind": "dir" if is_dir else "file",
                "size": size,
            })
        entries.sort(key=lambda item: item["path"])
        self.last_list_truncated = len(entries) > limit
        return entries[:limit]

    def _read_capped(self, relative, limit=None, offset=0):
        path, clean = self.path(relative, allow_empty=False)
        if self._is_dir(path):
            raise WorkspaceError("Cannot read a directory: %s" % self.display(clean))
        try:
            offset = int(offset)
        except (TypeError, ValueError):
            offset = 0
        try:
            if limit is None:
                text = read_text(path)
                total = len(text)
                offset = max(0, min(offset, total))
                chunk = text[offset:]
            else:
                # Page the file without reading it all into one string. The
                # total character count is still reported so __workspace read
                # keeps its offset/next_offset contract.
                chunk, total, offset = _read_text_window(
                    path, offset, max(1, int(limit)))
        except OSError:
            raise WorkspaceError("Workspace file not found: %s" % self.display(clean))
        next_offset = offset + len(chunk)
        return {
            "path": self.display(clean),
            "text": chunk,
            "chars": total,
            "returned": len(chunk),
            "offset": offset,
            "next_offset": next_offset,
            "truncated": next_offset < total,
        }

    def read(self, relative, offset=0, limit=None):
        cap = self.read_limit()
        if limit is not None:
            cap = min(max(1, int(limit)), cap)
        return self._read_capped(relative, cap, offset)

    def read_source(self, relative, limit=None):
        """Read a complete script for execution, not a display-truncated view.

        No storage quota applies; callers that need a defensive cap can pass
        ``limit`` explicitly.
        """
        cap = None if limit is None else max(1, int(limit))
        return self._read_capped(relative, cap)

    def _find_targets(self, relative, max_files):
        path, clean = self.path(relative)
        try:
            info = os.stat(path)
        except OSError:
            raise WorkspaceError(
                "Workspace path not found: %s" % self.display(clean))
        if not self._is_dir(path):
            return [(clean, path, info[6])], False
        targets = []
        truncated = False
        stack = [(path, clean)]
        while stack:
            directory, base = stack.pop()
            try:
                if hasattr(os, "ilistdir"):
                    raw = list(os.ilistdir(directory))
                else:
                    raw = [
                        (name,
                         0x4000 if self._is_dir(directory + "/" + name) else 0,
                         0, None)
                        for name in sorted(os.listdir(directory))
                    ]
            except OSError:
                continue
            for entry in raw:
                name = entry[0]
                kind = entry[1]
                child = directory + "/" + name
                child_relative = name if not base else base + "/" + name
                if kind & 0x4000 or (kind == 0 and self._is_dir(child)):
                    stack.append((child, child_relative))
                    continue
                if len(targets) >= max_files:
                    truncated = True
                    break
                try:
                    size = entry[3]
                except IndexError:
                    try:
                        size = os.stat(child)[6]
                    except OSError:
                        continue
                if size is None:
                    try:
                        size = os.stat(child)[6]
                    except OSError:
                        continue
                targets.append((child_relative, child, size))
            if truncated:
                break
        targets.sort()
        return targets, truncated

    def find(self, pattern, path="", max_hits=20, ctx=0, icase=True,
             regex=False):
        """Literal (default) or regex search inside /workspace.

        Matching lines are deduplicated by file and line number. The total is
        the number of matches found (occurrences for literal search) and is
        reported even when only max_hits rows are returned. It never silently
        truncates: callers see ``shown``, ``matches``, ``files_truncated`` and
        ``scan_truncated``.

        Literal search uses C-level str.count/find, but still stops after
        FIND_SCAN_BYTES bytes read from flash. Regex search walks lines or
        matches in Python, so it stops earlier at FIND_REGEX_SCAN_BYTES or
        FIND_REGEX_MATCH_LIMIT. Both report scan_truncated instead of risking
        the watchdog.
        """
        pattern = str(pattern or "")
        if not pattern:
            raise WorkspaceError("pattern is required")
        try:
            max_hits = 20 if max_hits is None else int(max_hits)
        except (TypeError, ValueError):
            max_hits = 20
        max_hits = max(0, min(max_hits, 100))
        try:
            ctx = 0 if ctx is None else int(ctx)
        except (TypeError, ValueError):
            ctx = 0
        ctx = max(0, min(ctx, 5))
        expression = None
        needle = pattern
        if regex:
            try:
                import re
                expression = re.compile(
                    _lower_regex_pattern(pattern) if icase else pattern)
            except Exception as exc:
                raise WorkspaceError("Invalid regex: %s" % exc)
        elif icase:
            needle = pattern.lower()
        # File-count quotas no longer exist, but a search still needs a
        # bounded traversal so one huge tree cannot stall the device.
        targets, files_truncated = self._find_targets(
            path, max(64, self.list_limit() * 4))
        entries = []
        total = 0
        shown = 0
        scanned = 0
        skipped = 0
        scan_bytes = 0
        scan_truncated = False
        scan_limit = (FIND_REGEX_SCAN_BYTES if expression is not None
                      else FIND_SCAN_BYTES)
        regex_pos_supported = None
        for relative, full, size in targets:
            allowed = scan_limit - scan_bytes
            if allowed <= 0:
                scan_truncated = True
                break
            read_truncated = False
            try:
                # Check the budget before the first file too, and read an
                # oversized first file only up to the remaining budget
                # instead of allocating it in full.
                if size > allowed:
                    text, read_truncated = _read_text_prefix(full, allowed)
                else:
                    text = read_text(full)
            except Exception:
                skipped += 1
                charged = min(size, allowed) if size > 0 else 0
                scan_bytes += charged
                if scan_bytes >= scan_limit:
                    scan_truncated = True
                if size > allowed:
                    scan_truncated = True
                continue
            scanned += 1
            if "\r" in text:
                text = text.replace("\r\n", "\n").replace("\r", "\n")
            low = text.lower() if icase else text
            remaining = max_hits - shown
            hits = []
            seen = {}
            if expression is None:
                total += low.count(needle)
                if remaining > 0:
                    pos = low.find(needle)
                    state = [0, 1]
                    probes = 0
                    probe_limit = max(
                        remaining * FIND_DISPLAY_PROBE_FACTOR, 64)
                    step = max(1, len(needle))
                    while (pos >= 0 and len(hits) < remaining
                           and probes < probe_limit):
                        probes += 1
                        line_no = _line_number_at(low, pos, state)
                        if line_no not in seen:
                            seen[line_no] = 1
                            hits.append((line_no, pos))
                        pos = low.find(needle, pos + step)
            else:
                if regex_pos_supported is None:
                    try:
                        probe = expression.search(low, 0)
                    except TypeError:
                        # This port's regex.search has no pos argument.
                        regex_pos_supported = False
                    except Exception as exc:
                        raise WorkspaceError("Regex search failed: %s" % exc)
                    else:
                        # A None probe only means this file has no match; keep
                        # checking later files. A real match tells us whether
                        # start() exists (MicroPython's match has group() only).
                        if probe is not None:
                            regex_pos_supported = (
                                hasattr(probe, "start")
                                and hasattr(probe, "end"))
                # File sizes are bytes, match positions are character indexes.
                # They match for ASCII; the per-file size cap bounds UTF-8
                # overshoot to one workspace file.
                limit = scan_limit - scan_bytes
                if regex_pos_supported:
                    pos = 0
                    state = [0, 1]
                    probes = 0
                    while pos <= len(low) and probes < FIND_REGEX_MATCH_LIMIT:
                        match = expression.search(low, pos)
                        if match is None:
                            break
                        start = match.start()
                        end = match.end()
                        probes += 1
                        # Both regex paths report matching lines, matching the
                        # MicroPython port where search() has no pos argument.
                        line_no = _line_number_at(low, start, state)
                        if line_no not in seen:
                            seen[line_no] = 1
                            total += 1
                            if len(hits) < remaining:
                                hits.append((line_no, start))
                        if start > limit:
                            scan_truncated = True
                            break
                        pos = end if end > start else start + 1
                    if probes >= FIND_REGEX_MATCH_LIMIT:
                        scan_truncated = True
                else:
                    low_lines = low.split("\n")
                    line_offset = 0
                    for index, line in enumerate(low_lines):
                        line_start = line_offset
                        line_offset += len(line) + 1
                        if line_offset > limit:
                            scan_truncated = True
                            break
                        if expression.search(line) is not None:
                            total += 1
                            if len(hits) < remaining:
                                hits.append((index + 1, line_start))
            if hits:
                for entry in _find_entries_at(text, hits, ctx):
                    entry["path"] = relative
                    entries.append(entry)
                shown += len(hits)
            scan_bytes += allowed if read_truncated else size
            if read_truncated:
                scan_truncated = True
            if scan_truncated:
                break
        return {
            "path": self.display(path),
            "pattern": pattern,
            "matches": total,
            "shown": shown,
            "files": scanned,
            "skipped": skipped,
            "files_truncated": files_truncated,
            "total_files": len(targets),
            "scan_truncated": scan_truncated,
            "scan_bytes": scan_bytes,
            "scan_limit": scan_limit,
            "max_hits": max_hits,
            "ctx": ctx,
            "entries": entries,
        }

    def _walk(self, path, files):
        # os.ilistdir returns name, type and size together, avoiding two
        # slow stat calls per file (summary/find used to spend seconds here).
        # Use an explicit stack: workspace paths no longer have an artificial
        # depth limit, so recursion could hit MicroPython's call limit.
        stack = [path]
        use_ilistdir = hasattr(os, "ilistdir")
        while stack:
            current = stack.pop()
            if use_ilistdir:
                try:
                    entries = os.ilistdir(current)
                except OSError:
                    continue
                for entry in entries:
                    name = entry[0]
                    kind = entry[1]
                    child = current + "/" + name
                    if kind & 0x4000 or (kind == 0 and self._is_dir(child)):
                        stack.append(child)
                    else:
                        try:
                            files.append(entry[3])
                        except IndexError:
                            try:
                                files.append(os.stat(child)[6])
                            except OSError:
                                pass
                continue
            try:
                names = os.listdir(current)
            except OSError:
                continue
            for name in names:
                child = current + "/" + name
                if self._is_dir(child):
                    stack.append(child)
                else:
                    try:
                        files.append(os.stat(child)[6])
                    except OSError:
                        pass

    def totals(self):
        files = []
        self._walk(self.root, files)
        return len(files), sum(files)

    def write(self, relative, value, overwrite=True):
        path, clean = self.path(relative, allow_empty=False)
        if self._is_dir(path):
            raise WorkspaceError("Cannot write a directory: %s" % self.display(clean))
        value = self._text_value(value)
        exists = os.path.exists(path) if hasattr(os, "exists") else self._file_exists(path)
        if exists and not overwrite:
            raise WorkspaceError("Workspace file exists: %s" % self.display(clean))
        current = 0
        try:
            current = os.stat(path)[6]
        except OSError:
            pass
        self._ensure_parent(self._parts(clean, allow_empty=False))
        write_text(path, value)
        forget_workspace_module(path)
        return {
            "path": self.display(clean),
            "chars": len(value),
            "delta": len(value) - current,
            "delta_unit": "chars",
        }

    def append(self, relative, value):
        path, clean = self.path(relative, allow_empty=False)
        if self._is_dir(path):
            raise WorkspaceError(
                "Cannot append to a directory: %s" % self.display(clean))
        value = self._text_value(value)
        exists = (os.path.exists(path) if hasattr(os, "exists")
                  else self._file_exists(path))
        current_chars = 0
        if exists:
            try:
                with open(path, "r") as handle:
                    while True:
                        chunk = handle.read(READ_CHUNK_BYTES)
                        if not chunk:
                            break
                        current_chars += len(chunk)
            except Exception as exc:
                raise WorkspaceError(
                    "Cannot append to %s: %s"
                    % (self.display(clean), exc))
        else:
            self._ensure_parent(self._parts(clean, allow_empty=False))
        try:
            with open(path, "a") as handle:
                handle.write(value)
        except Exception as exc:
            raise WorkspaceError(
                "Cannot append to %s: %s" % (self.display(clean), exc))
        forget_workspace_module(path)
        return {
            "path": self.display(clean),
            "chars": current_chars + len(value),
            "delta": len(value),
            "delta_unit": "chars",
        }

    def replace(self, relative, match, value, all=False):
        if not isinstance(match, str) or not match:
            raise WorkspaceError("match must be non-empty text")
        value = self._text_value(value)
        path, clean = self.path(relative, allow_empty=False)
        if self._is_dir(path):
            raise WorkspaceError(
                "Cannot replace in a directory: %s" % self.display(clean))
        text = self.read_source(relative)["text"]
        count = text.count(match)
        if count == 0:
            message = "match not found in %s" % self.display(clean)
            nearby = _nearby_lines(text, match)
            if nearby:
                message += (
                    "; closest lines (check whitespace/indentation; "
                    "replace requires the exact text):")
                for number, line in nearby:
                    message += "\n  %s: %s" % (number, _clip_line(line))
            raise WorkspaceError(message)
        if not all and count != 1:
            raise WorkspaceError(
                "match occurs %s times in %s; make it unique or set all=true"
                % (count, self.display(clean)))
        updated = (text.replace(match, value) if all
                   else text.replace(match, value, 1))
        self.write(relative, updated, overwrite=True)
        return {
            "path": self.display(clean),
            "occurrences": count if all else 1,
            "chars": len(updated),
            "delta": len(updated) - len(text),
            "delta_unit": "chars",
        }

    def write_bytes(self, relative, value, overwrite=True, limit=None):
        """Write raw bytes, used by the HTTP download tool.

        No workspace storage quota applies. ``limit`` is an optional caller
        policy (for example the bounded ``__http`` download size); when omitted
        the whole payload is written.
        """
        path, clean = self.path(relative, allow_empty=False)
        if self._is_dir(path):
            raise WorkspaceError("Cannot write a directory: %s" % self.display(clean))
        data = bytes(value)
        if limit is not None:
            maximum = max(1, int(limit))
            if len(data) > maximum:
                raise WorkspaceError("File exceeds %s bytes" % maximum)
        exists = os.path.exists(path) if hasattr(os, "exists") else self._file_exists(path)
        if exists and not overwrite:
            raise WorkspaceError("Workspace file exists: %s" % self.display(clean))
        current = 0
        try:
            current = os.stat(path)[6]
        except OSError:
            pass
        self._ensure_parent(self._parts(clean, allow_empty=False))
        temporary = path + ".tmp"
        with open(temporary, "wb") as handle:
            handle.write(data)
        _replace(temporary, path)
        forget_workspace_module(path)
        return {
            "path": self.display(clean),
            "bytes": len(data),
            "delta": len(data) - current,
            "delta_unit": "bytes",
        }

    @staticmethod
    def _file_exists(path):
        try:
            os.stat(path)
            return True
        except OSError:
            return False

    def mkdir(self, relative):
        path, clean = self.path(relative, allow_empty=False)
        if self._file_exists(path) and not self._is_dir(path):
            raise WorkspaceError("A file exists at: %s" % self.display(clean))
        self._ensure_parent(self._parts(clean, allow_empty=False))
        try:
            os.mkdir(path)
        except OSError:
            pass
        if not self._is_dir(path):
            raise WorkspaceError(
                "Cannot create directory: %s" % self.display(clean))
        return {"path": self.display(clean), "kind": "dir"}

    def remove(self, relative):
        path, clean = self.path(relative, allow_empty=False)
        if clean == "tmp":
            # /workspace/tmp is a protected container, matching the web file
            # manager's FILE_PROTECTED_PATHS. Use clean=clean instead.
            raise WorkspaceError(
                "The /workspace/tmp container cannot be removed")
        if self._is_dir(path):
            try:
                os.rmdir(path)
            except OSError:
                raise WorkspaceError("Workspace directory is not empty: %s" % self.display(clean))
            return {
                "path": self.display(clean), "removed": True, "delta": 0,
                "delta_unit": "bytes",
            }
        try:
            size = os.stat(path)[6]
        except OSError:
            size = 0
        try:
            os.remove(path)
        except OSError:
            raise WorkspaceError("Workspace file not found: %s" % self.display(clean))
        forget_workspace_module(path)
        return {
            "path": self.display(clean),
            "removed": True,
            "delta": -size,
            "delta_unit": "bytes",
        }

    def remove_many(self, paths, limit=None):
        """Remove several workspace paths in one call.

        A newline- or comma-separated string is accepted for the textual tool
        protocol; native function calling normally sends an array. Failures
        are reported per path instead of aborting the whole batch.
        """
        if isinstance(paths, str):
            items = [
                item.strip() for item in paths.replace(",", "\n").split("\n")
                if item.strip()
            ]
        elif isinstance(paths, (list, tuple)):
            items = [str(item).strip() for item in paths if str(item).strip()]
        else:
            raise WorkspaceError("paths must be a list of workspace paths")
        if not items:
            raise WorkspaceError("paths is empty")
        maximum = max(1, int(limit or 128))
        if len(items) > maximum:
            raise WorkspaceError(
                "At most %s paths can be removed per call" % maximum)
        removed = []
        failed = []
        delta = 0
        for item in items:
            try:
                result = self.remove(item)
                removed.append(result["path"])
                delta += int(result.get("delta", 0) or 0)
            except Exception as exc:
                failed.append((str(item), str(exc)))
        return {
            "removed": removed, "failed": failed, "delta": delta,
            "delta_unit": "bytes",
        }

    def _remove_tree(self, path):
        removed = 0
        # Post-order iterative walk: remove children first, then the
        # directory itself. Deep user-created trees must not recurse.
        stack = [(path, False)]
        while stack:
            current, visited = stack.pop()
            if visited:
                try:
                    os.rmdir(current)
                except OSError:
                    pass
                continue
            try:
                names = os.listdir(current)
            except OSError:
                continue
            stack.append((current, True))
            for name in names:
                child = current + "/" + name
                if self._is_dir(child):
                    stack.append((child, False))
                else:
                    try:
                        size = os.stat(child)[6]
                    except OSError:
                        size = 0
                    try:
                        os.remove(child)
                        removed += size
                        forget_workspace_module(child)
                    except OSError:
                        pass
        return removed

    def clean_tmp(self):
        # Count removed bytes during deletion instead of walking the whole
        # workspace twice; forget modules immediately so a clean cannot leave
        # stale bytecode importable until the next execution.
        removed = self._remove_tree(self.tmp)
        self._mkdir(self.tmp)
        result = self.summary()
        result["delta"] = -removed
        result["delta_unit"] = "bytes"
        return result

    def summary(self):
        count, total = self.totals()
        tmp_files = []
        self._walk(self.tmp, tmp_files)
        tmp_count = len(tmp_files)
        tmp_total = sum(tmp_files)
        return {
            "root": "/workspace",
            "tmp": "/workspace/tmp",
            "files": count,
            "chars": total,
            "tmp_files": tmp_count,
            "tmp_chars": tmp_total,
        }
