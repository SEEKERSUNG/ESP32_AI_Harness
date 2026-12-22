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
        # Mutations bump this so a cached system prompt knows when to rebuild.
        self.revision = 0
        try:
            read_text(self.path)
        except OSError:
            write_text(self.path, TEMPLATE)

    def load(self):
        try:
            text = read_text(self.path)
        except OSError:
            text = TEMPLATE
        return text

    def bundle(self):
        text = self.load()
        return {
            "content": text,
            "chars": len(text),
        }

    def append(self, text):
        text = str(text or "").strip()
        if not text:
            raise MemoryError("Memory append is empty")
        current = self.load()
        original_len = len(current)
        if not current.endswith("\n"):
            current += "\n"
        updated = current + text + "\n"
        write_text(self.path, updated)
        self.revision += 1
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
        self.revision += 1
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
        write_text(self.path, updated)
        self.revision += 1
        return {
            "before": match,
            "after": replacement,
            "total": len(updated),
            "delta": len(updated) - len(current),
        }

    def clear(self):
        write_text(self.path, TEMPLATE)
        self.revision += 1
        return TEMPLATE

    def _line_text(self, value, name):
        text = str(value or "").strip()
        if not text:
            raise MemoryError("%s is empty" % name)
        if "\n" in text or "\r" in text:
            raise MemoryError("%s must be one line" % name)
        return text

    def _match_text(self, value, name):
        text = str(value or "").replace("\r\n", "\n").replace("\r", "\n")
        if not text.strip():
            raise MemoryError("%s is empty" % name)
        return text

    def _replacement_text(self, value, name):
        return str(value or "").replace("\r\n", "\n").replace("\r", "\n")

    @staticmethod
    def _join_lines(lines, original):
        text = "\n".join(lines)
        if text and original.endswith("\n"):
            text += "\n"
        return text
