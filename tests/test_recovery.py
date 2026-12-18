import tempfile
import unittest
import os

from harness.recovery import Recovery


class RecoveryTests(unittest.TestCase):
    def test_interrupted_program_is_recovered_once(self):
        with tempfile.TemporaryDirectory() as root:
            recovery = Recovery(root)
            recovery.begin("print('interrupted')")
            self.assertEqual("print('interrupted')", recovery.consume())
            self.assertIsNone(recovery.consume())

    def test_normal_completion_clears_recovery_state(self):
        with tempfile.TemporaryDirectory() as root:
            recovery = Recovery(root)
            recovery.begin("print('ok')")
            recovery.end()
            self.assertIsNone(recovery.consume())

    def test_corrupt_or_non_object_marker_does_not_prevent_boot(self):
        with tempfile.TemporaryDirectory() as root:
            for payload in ("{not json", "[]", "null", "42"):
                marker = os.path.join(root, "recovery.json")
                source = os.path.join(root, "recovery.py")
                with open(marker, "w") as handle:
                    handle.write(payload)
                with open(source, "w") as handle:
                    handle.write("print('stale')")
                recovery = Recovery(root)
                self.assertIsNone(recovery.consume())
                self.assertFalse(os.path.exists(marker))
                self.assertFalse(os.path.exists(source))


if __name__ == "__main__":
    unittest.main()
