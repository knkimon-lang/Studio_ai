import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import transactional_write
from transactional_write import apply_atomically


class TransactionalWriteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "a.txt").write_text("old-a", encoding="utf-8")
        (self.root / "b.txt").write_text("old-b", encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def test_commits_all_replacements(self):
        changed = apply_atomically(self.root, [
            ("a.txt", "new-a", "old-a"),
            ("b.txt", "new-b", "old-b"),
            ("nested/c.txt", "new-c", None),
        ])
        self.assertEqual(changed, ["a.txt", "b.txt", "nested/c.txt"])
        self.assertEqual((self.root / "a.txt").read_text(), "new-a")
        self.assertEqual((self.root / "b.txt").read_text(), "new-b")
        self.assertEqual((self.root / "nested/c.txt").read_text(), "new-c")

    def test_rolls_back_prior_replacements_when_later_replace_fails(self):
        real_replace = transactional_write.os.replace
        calls = 0

        def fail_second(source, destination):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("injected replace failure")
            return real_replace(source, destination)

        with patch.object(transactional_write.os, "replace", side_effect=fail_second):
            with self.assertRaisesRegex(OSError, "injected"):
                apply_atomically(self.root, [
                    ("a.txt", "new-a", "old-a"),
                    ("b.txt", "new-b", "old-b"),
                ])
        self.assertEqual((self.root / "a.txt").read_text(), "old-a")
        self.assertEqual((self.root / "b.txt").read_text(), "old-b")

    def test_new_file_is_removed_during_rollback(self):
        real_replace = transactional_write.os.replace
        calls = 0

        def fail_second(source, destination):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("injected replace failure")
            return real_replace(source, destination)

        with patch.object(transactional_write.os, "replace", side_effect=fail_second):
            with self.assertRaises(OSError):
                apply_atomically(self.root, [
                    ("new.txt", "new", None),
                    ("b.txt", "new-b", "old-b"),
                ])
        self.assertFalse((self.root / "new.txt").exists())
        self.assertEqual((self.root / "b.txt").read_text(), "old-b")


if __name__ == "__main__":
    unittest.main()
