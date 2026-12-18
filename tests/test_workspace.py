import os
import tempfile
import unittest
from unittest import mock

from harness.workspace import Workspace, WorkspaceError
from tests.support import DummyConfig


class _NoStartMatch:
    def __init__(self, text):
        self._text = text

    def group(self, index=0):
        return self._text


class _NoStartExpression:
    """Emulate MicroPython's match object, which has no start()/span()."""

    def __init__(self, pattern):
        self._pattern = pattern

    def search(self, text, pos=0):
        if text.find(self._pattern, pos) < 0:
            return None
        return _NoStartMatch(self._pattern)


class WorkspaceTests(unittest.TestCase):
    def test_write_read_list_and_stat(self):
        with tempfile.TemporaryDirectory() as root:
            workspace = Workspace(root, DummyConfig(), clean_tmp=False)
            result = workspace.write("notes/hello.txt", "hello")
            self.assertEqual("/workspace/notes/hello.txt", result["path"])
            self.assertEqual("hello", workspace.read("notes/hello.txt")["text"])
            entries = workspace.list("notes")
            self.assertEqual(1, len(entries))
            self.assertEqual("file", entries[0]["kind"])
            self.assertEqual("file", workspace.stat("notes/hello.txt")["kind"])
            root_entries = workspace.list("")
            dirs = [entry for entry in root_entries if entry["kind"] == "dir"]
            self.assertTrue(all(entry["size"] == 0 for entry in dirs))

    def test_failed_find_reads_consume_scan_budget(self):
        with tempfile.TemporaryDirectory() as root:
            workspace = Workspace(root, DummyConfig(), clean_tmp=False)
            for index in range(3):
                workspace.write("f%d.txt" % index, "x" * 50)
            with mock.patch("harness.workspace.FIND_SCAN_BYTES", 100), \
                    mock.patch("harness.workspace.read_text",
                               side_effect=OSError("unreadable")):
                result = workspace.find("x")
            self.assertEqual(2, result["skipped"])
            self.assertEqual(0, result["files"])
            self.assertEqual(100, result["scan_bytes"])
            self.assertTrue(result["scan_truncated"])

    def test_append_and_replace_edit_only_the_changed_fragment(self):
        with tempfile.TemporaryDirectory() as root:
            workspace = Workspace(root, DummyConfig(), clean_tmp=False)
            workspace.write("tmp/script.py", "a = 1\nb = 2\n")
            appended = workspace.append("tmp/script.py", "c = 3\n")
            self.assertEqual(len("a = 1\nb = 2\nc = 3\n"), appended["chars"])
            replaced = workspace.replace(
                "tmp/script.py", "b = 2", "b = 20")
            self.assertEqual(1, replaced["occurrences"])
            self.assertEqual(len("a = 1\nb = 20\nc = 3\n"), replaced["chars"])
            self.assertEqual(
                "a = 1\nb = 20\nc = 3\n",
                workspace.read("tmp/script.py")["text"])
            workspace.replace("tmp/script.py", "c = 3\n", "")
            self.assertEqual(
                "a = 1\nb = 20\n", workspace.read("tmp/script.py")["text"])

    def test_replace_requires_a_unique_match_unless_all(self):
        with tempfile.TemporaryDirectory() as root:
            workspace = Workspace(root, DummyConfig(), clean_tmp=False)
            workspace.write("a.txt", "x\nx\n")
            with self.assertRaises(WorkspaceError):
                workspace.replace("a.txt", "x", "y")
            result = workspace.replace("a.txt", "x", "y", all=True)
            self.assertEqual(2, result["occurrences"])
            self.assertEqual("y\ny\n", workspace.read("a.txt")["text"])
            with self.assertRaises(WorkspaceError):
                workspace.replace("a.txt", "missing", "z")
            with self.assertRaises(WorkspaceError):
                workspace.replace("a.txt", "", "z")

    def test_replace_failure_suggests_nearby_lines(self):
        with tempfile.TemporaryDirectory() as root:
            workspace = Workspace(root, DummyConfig(), clean_tmp=False)
            workspace.write(
                "tmp/script.py",
                "def read_sensor():\n    return 1\n\nprint(read_sensor())\n",
            )
            with self.assertRaises(WorkspaceError) as caught:
                workspace.replace(
                    "tmp/script.py",
                    "def read_sensor():\n\treturn 2",
                    "def read_sensor():\n    return 2",
                )
            message = str(caught.exception)
            self.assertIn("match not found", message)
            self.assertIn("closest lines", message)
            self.assertIn("read_sensor", message)
            self.assertIn("1:", message)

    def test_append_creates_a_missing_file(self):
        with tempfile.TemporaryDirectory() as root:
            workspace = Workspace(root, DummyConfig(), clean_tmp=False)
            result = workspace.append("tmp/new.py", "print(1)\n")
            self.assertEqual(len("print(1)\n"), result["chars"])
            self.assertEqual(
                "print(1)\n", workspace.read("tmp/new.py")["text"])

    def test_append_writes_in_place_and_mkdir_verifies_result(self):
        with tempfile.TemporaryDirectory() as root:
            workspace = Workspace(root, DummyConfig(), clean_tmp=False)
            workspace.write("log.txt", "a")
            with mock.patch.object(
                    workspace, "write",
                    side_effect=AssertionError("append must not rewrite")):
                result = workspace.append("log.txt", "b")
            self.assertEqual(2, result["chars"])
            self.assertEqual(1, result["delta"])
            self.assertEqual("ab", workspace.read("log.txt")["text"])
            workspace.write("blocker", "x")
            with self.assertRaises(WorkspaceError):
                workspace.mkdir("blocker/child")

    def test_list_sorts_and_filters_before_truncating(self):
        with tempfile.TemporaryDirectory() as root:
            workspace = Workspace(
                root, DummyConfig(workspace_list_limit=2), clean_tmp=False)
            for name in ("c.txt", "a.txt", "b.txt"):
                workspace.write(name, "x")
            entries = workspace.list("")
            self.assertEqual(
                ["/workspace/a.txt", "/workspace/b.txt"],
                [entry["path"] for entry in entries])
            self.assertTrue(workspace.last_list_truncated)

    def test_write_bytes_and_optional_caller_limit(self):
        with tempfile.TemporaryDirectory() as root:
            workspace = Workspace(root, DummyConfig(), clean_tmp=False)
            result = workspace.write_bytes(
                "downloads/a.bin", b"\x00\x01\x02", limit=4
            )
            self.assertEqual("/workspace/downloads/a.bin", result["path"])
            self.assertEqual(3, result["bytes"])
            with open(os.path.join(root, "workspace", "downloads", "a.bin"), "rb") as handle:
                self.assertEqual(b"\x00\x01\x02", handle.read())
            with self.assertRaises(WorkspaceError):
                workspace.write_bytes("downloads/b.bin", b"12345", limit=4)

    def test_path_traversal_is_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            workspace = Workspace(root, DummyConfig(), clean_tmp=False)
            for path in ("../escape", "/absolute", "a/../../b", "a\\b"):
                with self.assertRaises(WorkspaceError):
                    workspace.write(path, "x")

    def test_absolute_workspace_paths_are_accepted(self):
        with tempfile.TemporaryDirectory() as root:
            workspace = Workspace(root, DummyConfig(), clean_tmp=False)
            workspace.write("/workspace/notes/a.txt", "ok")
            self.assertEqual("ok", workspace.read("notes/a.txt")["text"])
            self.assertEqual("ok", workspace.read("/workspace/notes/a.txt")["text"])

    def test_tmp_is_cleaned_on_init_but_workspace_survives(self):
        with tempfile.TemporaryDirectory() as root:
            config = DummyConfig()
            workspace = Workspace(root, config, clean_tmp=False)
            workspace.write("keep.txt", "keep")
            workspace.write("tmp/scratch.txt", "scratch")
            reloaded = Workspace(root, config, clean_tmp=True)
            self.assertEqual("keep", reloaded.read("keep.txt")["text"])
            self.assertEqual([], reloaded.list("tmp"))

    def test_tmp_survives_reload_by_default(self):
        with tempfile.TemporaryDirectory() as root:
            config = DummyConfig()
            workspace = Workspace(root, config, clean_tmp=False)
            workspace.write("tmp/reused.py", "print('again')\n")
            reloaded = Workspace(root, config)
            self.assertEqual(
                "print('again')\n", reloaded.read("tmp/reused.py")["text"])

    def test_no_storage_quotas(self):
        with tempfile.TemporaryDirectory() as root:
            workspace = Workspace(root, DummyConfig(), clean_tmp=False)
            workspace.write("a.txt", "12345")
            workspace.write("b.txt", "x" * 200000)
            for index in range(70):
                workspace.write("many/%s.txt" % index, "1")
            summary = workspace.summary()
            self.assertEqual(72, summary["files"])
            self.assertGreater(summary["chars"], 200000)
            self.assertNotIn("file_limit", summary)
            self.assertNotIn("total_limit", summary)
            self.assertNotIn("files_limit", summary)

    def test_large_write_and_append_are_allowed(self):
        with tempfile.TemporaryDirectory() as root:
            workspace = Workspace(root, DummyConfig(), clean_tmp=False)
            workspace.write("a.txt", "x" * 100000)
            workspace.append("a.txt", "y" * 100000)
            self.assertEqual(200000, workspace.read("a.txt")["chars"])
            workspace.write("b.txt", "z" * 300000)
            self.assertEqual(300000, workspace.read("b.txt")["chars"])

    def test_remove_and_clean_tmp(self):
        with tempfile.TemporaryDirectory() as root:
            workspace = Workspace(root, DummyConfig(), clean_tmp=False)
            workspace.write("a.txt", "a")
            workspace.mkdir("dir")
            workspace.write("dir/b.txt", "b")
            with self.assertRaises(WorkspaceError):
                workspace.remove("dir")
            workspace.remove("dir/b.txt")
            workspace.remove("dir")
            workspace.write("tmp/x.txt", "x")
            workspace.clean_tmp()
            self.assertEqual([], workspace.list("tmp"))

    def test_paths_match_the_web_file_manager(self):
        with tempfile.TemporaryDirectory() as root:
            workspace = Workspace(root, DummyConfig(), clean_tmp=False)
            # Non-ASCII, spaces and more than four levels are valid on the
            # device and visible in the web file manager; the tool must read
            # and manage the same files.
            workspace.write("tmp/中文 名字.txt", "ok")
            self.assertEqual(
                "ok", workspace.read("tmp/中文 名字.txt")["text"])
            workspace.write("a/b/c/d/e/f.txt", "deep")
            self.assertEqual(
                "deep", workspace.read("a/b/c/d/e/f.txt")["text"])
            with self.assertRaises(WorkspaceError):
                workspace.write("bad\x01name.txt", "x")

    def test_tmp_container_cannot_be_removed(self):
        with tempfile.TemporaryDirectory() as root:
            workspace = Workspace(root, DummyConfig(), clean_tmp=False)
            workspace.write("tmp/x.txt", "x")
            with self.assertRaises(WorkspaceError):
                workspace.remove("tmp")
            with self.assertRaises(WorkspaceError):
                workspace.remove("/workspace/tmp")
            workspace.remove("tmp/x.txt")
            self.assertEqual([], workspace.list("tmp"))

    def test_read_pages_utf8_and_normalizes_newlines(self):
        with tempfile.TemporaryDirectory() as root:
            workspace = Workspace(root, DummyConfig(), clean_tmp=False)
            content = "ab\r\n你好\r\ncd"
            path = os.path.join(root, "workspace", "utf8.txt")
            with open(path, "wb") as handle:
                handle.write(content.encode("utf-8"))
            page = workspace.read("utf8.txt", offset=2, limit=4)
            self.assertEqual("\n你好\n", page["text"])
            self.assertEqual(len("ab\n你好\ncd"), page["chars"])
            self.assertEqual(6, page["next_offset"])
            self.assertTrue(page["truncated"])
            full = workspace.read("utf8.txt", limit=100)
            self.assertEqual("ab\n你好\ncd", full["text"])
            self.assertFalse(full["truncated"])

    def test_default_read_and_list_limits_remain_transport_bounds(self):
        with tempfile.TemporaryDirectory() as root:
            workspace = Workspace(root, DummyConfig(), clean_tmp=False)
            self.assertEqual(131072, workspace.read_limit())
            self.assertEqual(100, workspace.list_limit())

    def test_read_supports_offset_and_limit(self):
        with tempfile.TemporaryDirectory() as root:
            workspace = Workspace(root, DummyConfig(), clean_tmp=False)
            workspace.write("big.txt", "0123456789")
            page = workspace.read("big.txt", offset=3, limit=4)
            self.assertEqual("3456", page["text"])
            self.assertEqual(10, page["chars"])
            self.assertEqual(3, page["offset"])
            self.assertEqual(7, page["next_offset"])
            self.assertEqual(4, page["returned"])
            self.assertTrue(page["truncated"])
            page = workspace.read("big.txt", offset=7, limit=10)
            self.assertEqual("789", page["text"])
            self.assertEqual(10, page["next_offset"])
            self.assertFalse(page["truncated"])
            page = workspace.read("big.txt", offset=99)
            self.assertEqual("", page["text"])
            self.assertEqual(10, page["offset"])
            self.assertEqual(10, page["next_offset"])
            self.assertFalse(page["truncated"])

    def test_read_limit_is_independent_of_storage(self):
        with tempfile.TemporaryDirectory() as root:
            config = DummyConfig(workspace_read_limit=100)
            workspace = Workspace(root, config, clean_tmp=False)
            workspace.write("a.txt", "0123456789")
            self.assertEqual(100, workspace.read_limit())
            page = workspace.read("a.txt")
            self.assertEqual("0123456789", page["text"])
            self.assertFalse(page["truncated"])

            config = DummyConfig(workspace_read_limit=4)
            workspace = Workspace(root, config, clean_tmp=False)
            page = workspace.read("a.txt")
            self.assertEqual("0123", page["text"])
            self.assertEqual(4, page["next_offset"])
            self.assertTrue(page["truncated"])
            page = workspace.read("a.txt", limit=100)
            self.assertEqual("0123", page["text"])

    def test_find_reports_line_numbers_and_total(self):
        with tempfile.TemporaryDirectory() as root:
            workspace = Workspace(root, DummyConfig(), clean_tmp=False)
            workspace.write(
                "a.py", "alpha\nBeta alpha alpha\nGamma\n")
            workspace.write("sub/b.py", "alphabet\n")
            result = workspace.find("alpha")
            # The fast total counts occurrences; rows are deduplicated by line.
            self.assertEqual(4, result["matches"])
            self.assertEqual(3, result["shown"])
            self.assertEqual(2, result["files"])
            hits = [
                (entry["path"], entry["line"])
                for entry in result["entries"] if entry["hit"]
            ]
            self.assertEqual(
                [("a.py", 1), ("a.py", 2), ("sub/b.py", 1)], hits)

    def test_find_max_hits_and_context(self):
        with tempfile.TemporaryDirectory() as root:
            workspace = Workspace(root, DummyConfig(), clean_tmp=False)
            workspace.write(
                "a.txt", "hit 1\nctx\nhit 2\nctx\nhit 3\n")
            result = workspace.find("hit", max_hits=2, ctx=1)
            self.assertEqual(3, result["matches"])
            self.assertEqual(2, result["shown"])
            entries = [(entry["line"], entry["hit"])
                       for entry in result["entries"]]
            self.assertEqual(
                [(1, True), (2, False), (3, True), (4, False)], entries)
            result = workspace.find("hit", max_hits=0)
            self.assertEqual(3, result["matches"])
            self.assertEqual(0, result["shown"])
            self.assertEqual([], result["entries"])

    def test_find_large_literal_uses_fast_total(self):
        with tempfile.TemporaryDirectory() as root:
            workspace = Workspace(root, DummyConfig(), clean_tmp=False)
            workspace.write("big.txt", "x" * 600000)
            result = workspace.find("x", max_hits=5)
            self.assertEqual(600000, result["matches"])
            self.assertEqual(1, result["shown"])
            self.assertFalse(result["scan_truncated"])

    def test_find_literal_scan_is_bounded(self):
        with tempfile.TemporaryDirectory() as root:
            workspace = Workspace(root, DummyConfig(), clean_tmp=False)
            for index in range(9):
                workspace.write("f%d.txt" % index, "x" * 131072)
            result = workspace.find("zzz_not_there")
            self.assertTrue(result["scan_truncated"])
            self.assertEqual(8, result["files"])
            self.assertEqual(9, result["total_files"])
            self.assertEqual(8 * 131072, result["scan_bytes"])
            self.assertEqual(1024 * 1024, result["scan_limit"])
            self.assertEqual(0, result["matches"])

    def test_find_first_file_respects_the_byte_budget(self):
        with tempfile.TemporaryDirectory() as root:
            workspace = Workspace(root, DummyConfig(), clean_tmp=False)
            workspace.write("big.txt", "x" * 200 + "needle")
            with mock.patch("harness.workspace.FIND_SCAN_BYTES", 16):
                result = workspace.find("needle")
            self.assertTrue(result["scan_truncated"])
            self.assertEqual(1, result["files"])
            self.assertEqual(16, result["scan_bytes"])
            self.assertEqual(0, result["matches"])

    def test_find_regex_scan_is_bounded(self):
        with tempfile.TemporaryDirectory() as root:
            workspace = Workspace(root, DummyConfig(), clean_tmp=False)
            workspace.write("big.txt", "x" * 600000)
            result = workspace.find("x", regex=True, max_hits=5)
            self.assertTrue(result["scan_truncated"])
            self.assertLessEqual(result["matches"], 4096)
            self.assertEqual(1, result["shown"])

    def test_find_regex_falls_back_when_match_has_no_start(self):
        with tempfile.TemporaryDirectory() as root:
            workspace = Workspace(root, DummyConfig(), clean_tmp=False)
            workspace.write("a.txt", "alpha\nbeta\nalpha alpha\n")
            with mock.patch(
                    "re.compile",
                    side_effect=lambda pattern, flags=0: _NoStartExpression(pattern)):
                result = workspace.find("alpha", regex=True)
            self.assertEqual(2, result["matches"])
            self.assertEqual(2, result["shown"])
            self.assertEqual(
                [(1, True), (3, True)],
                [(entry["line"], entry["hit"])
                 for entry in result["entries"]])

    def test_find_supports_case_and_regex(self):
        with tempfile.TemporaryDirectory() as root:
            workspace = Workspace(root, DummyConfig(), clean_tmp=False)
            workspace.write("a.txt", "Alpha\nbeta\n")
            workspace.write("b.txt", "L0899\nl0899\n   \n")
            self.assertEqual(1, workspace.find("alpha")["matches"])
            self.assertEqual(0, workspace.find("alpha", icase=False)["matches"])
            self.assertEqual(1, workspace.find("A.*a", regex=True)["matches"])
            # MicroPython re has no IGNORECASE; the pattern is lowercased
            # outside escapes, so case-insensitive regex works by default.
            self.assertEqual(
                2, workspace.find(r"L08\d9", regex=True)["matches"])
            self.assertEqual(
                1, workspace.find(
                    "L0899", regex=True, icase=False)["matches"])
            # \S must stay uppercase when the pattern is lowercased.
            self.assertEqual(
                2, workspace.find(r"\S+", regex=True, path="b.txt")["matches"])
            # A line with several regex matches counts once, matching the
            # device fallback path that has no search(pos) support.
            workspace.write("c.txt", "aaa\naaa\n")
            self.assertEqual(2, workspace.find("aa", regex=True)["matches"])
            with self.assertRaises(WorkspaceError):
                workspace.find("(", regex=True)

    def test_remove_many_reports_each_path(self):
        with tempfile.TemporaryDirectory() as root:
            workspace = Workspace(root, DummyConfig(), clean_tmp=False)
            workspace.write("tmp/a.py", "a")
            workspace.write("tmp/b.py", "b")
            workspace.write("tmp/c.py", "c")
            result = workspace.remove_many("tmp/a.py,tmp/b.py")
            self.assertEqual(
                ["/workspace/tmp/a.py", "/workspace/tmp/b.py"],
                result["removed"])
            self.assertEqual([], result["failed"])
            self.assertEqual(1, len(workspace.list("tmp")))
            result = workspace.remove_many(
                ["tmp/c.py", "tmp/missing.py"])
            self.assertEqual(["/workspace/tmp/c.py"], result["removed"])
            self.assertEqual(1, len(result["failed"]))
            self.assertIn("missing.py", result["failed"][0][0])
            self.assertEqual([], workspace.list("tmp"))
