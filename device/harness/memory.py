from .config import join_path, read_text, write_text


class MemoryError(Exception):
    pass


TEMPLATE = (
    "# Project Memory\n\n"
    "<!-- Always-loaded project context. Keep this concise. -->\n"
)


class MemoryStore:
    def __init__(self, root="/", config=None):
        self.config = config
        self.path = join_path(root, "MEMORY.md")
        try:
            read_text(self.path)
        except OSError:
            write_text(self.path, TEMPLATE)

    def limit(self):
        value = self.config.get("memory_char_limit", 8192) if self.config is not None else 8192
        try:
            return max(256, int(value))
        except (TypeError, ValueError):
            return 8192

    def append_limit(self):
        value = self.config.get("memory_append_limit", 2048) if self.config is not None else 2048
        try:
            return max(32, int(value))
        except (TypeError, ValueError):
            return 2048

    def load(self):
        try:
            text = read_text(self.path)
        except OSError:
            text = TEMPLATE
        return text

    def bundle(self):
        text = self.load()
        limit = self.limit()
        truncated = len(text) > limit
        return {
            "content": text[:limit],
            "chars": len(text),
            "truncated": truncated,
            "limit": limit,
        }

    def append(self, text):
        text = str(text or "").strip()
        if not text:
            raise MemoryError("Memory append is empty")
        if len(text) > self.append_limit():
            raise MemoryError("Memory append exceeds %s characters" % self.append_limit())
        current = self.load()
        original_len = len(current)
        if len(current) + len(text) + 1 > self.limit():
            raise MemoryError("Memory exceeds %s characters" % self.limit())
        if not current.endswith("\n"):
            current += "\n"
        updated = current + text + "\n"
        write_text(self.path, updated)
        return {
            "chars": len(text),
            "total": len(updated),
            "delta": len(updated) - original_len,
        }

    def matching(self, text):
        match = self._match_text(text, "Memory match")
        content = self.load()
        if "\n" not in match:
            return [line for line in content.splitlines() if match in line]
        index = content.find(match)
        if index < 0:
            return []
        start = content.rfind("\n", 0, index) + 1
        end = content.find("\n", index + len(match))
        if end < 0:
            end = len(content)
        return content[start:end].split("\n")

    def delete(self, text):
        match = self._line_text(text, "Memory match")
        current = self.load()
        lines = current.splitlines()
        kept = [line for line in lines if match not in line]
        removed = len(lines) - len(kept)
        if not removed:
            raise MemoryError("No memory line contains: %s" % match)
        updated = self._join_lines(kept, current)
        write_text(self.path, updated)
        return {
            "removed": removed,
            "total": len(updated),
            "delta": len(updated) - len(current),
        }

    def replace(self, match, text):
        match = self._match_text(match, "Memory match")
        replacement = self._replacement_text(text, "Memory replacement")
        current = self.load()
        count = current.count(match)
        if count == 0:
            raise MemoryError("No memory text contains: %s" % match)
        if count > 1:
            raise MemoryError(
                "Memory match occurs %s times; use a more specific match"
                % count
            )
        updated = current.replace(match, replacement, 1)
        if len(updated) > self.limit():
            raise MemoryError("Memory exceeds %s characters" % self.limit())
        write_text(self.path, updated)
        return {
            "before": match,
            "after": replacement,
            "total": len(updated),
            "delta": len(updated) - len(current),
        }

    def clear(self):
        write_text(self.path, TEMPLATE)
        return TEMPLATE

    def _line_text(self, value, name):
        text = str(value or "").strip()
        if not text:
            raise MemoryError("%s is empty" % name)
        if "\n" in text or "\r" in text:
            raise MemoryError("%s must be one line" % name)
        if len(text) > self.append_limit():
            raise MemoryError("%s exceeds %s characters" % (name, self.append_limit()))
        return text

    def _match_text(self, value, name):
        text = str(value or "").replace("\r\n", "\n").replace("\r", "\n")
        if not text.strip():
            raise MemoryError("%s is empty" % name)
        if len(text) > self.limit():
            raise MemoryError("%s exceeds %s characters" % (name, self.limit()))
        return text

    def _replacement_text(self, value, name):
        text = str(value or "").replace("\r\n", "\n").replace("\r", "\n")
        if len(text) > self.limit():
            raise MemoryError("%s exceeds %s characters" % (name, self.limit()))
        return text

    @staticmethod
    def _join_lines(lines, original):
        text = "\n".join(lines)
        if text and original.endswith("\n"):
            text += "\n"
        return text
