import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from response_parser import ResponseFormatError, parse_file_blocks

F = chr(96) * 3


class ParserTests(unittest.TestCase):
    def test_complete(self):
        reply = "### FILE: a.c\n" + F + "c\nint a;\n" + F
        self.assertEqual(parse_file_blocks(reply), [("a.c", "int a;\n")])

    def test_multiple(self):
        reply = ("### FILE: a\n" + F + "text\nA\n" + F
                 + "\n### FILE: b\n" + F + "text\nB\n" + F)
        self.assertEqual([p for p, _ in parse_file_blocks(reply)], ["a", "b"])

    def test_plain_text(self):
        with self.assertRaises(ResponseFormatError):
            parse_file_blocks("done")

    def test_truncated(self):
        with self.assertRaises(ResponseFormatError):
            parse_file_blocks("### FILE: a\n" + F + "c\npartial")

    def test_later_truncated(self):
        reply = ("### FILE: a\n" + F + "c\nA\n" + F
                 + "\n### FILE: b\n" + F + "c\npartial")
        with self.assertRaises(ResponseFormatError):
            parse_file_blocks(reply)

    def test_duplicate_file_blocks_are_format_errors(self):
        reply = ("### FILE: a\n" + F + "text\n1\n" + F
                 + "\n### FILE: a\n" + F + "text\n2\n" + F)
        with self.assertRaisesRegex(ResponseFormatError, "duplicate FILE block path"):
            parse_file_blocks(reply)


if __name__ == "__main__":
    unittest.main()
