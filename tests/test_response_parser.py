import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from response_parser import ResponseFormatError, parse_file_blocks
F = chr(96) * 3
class ParserTests(unittest.TestCase):
    def test_complete(self):
        self.assertEqual(parse_file_blocks("### FILE: a.c\\n" + F + "c\\nint a;\\n" + F), [("a.c", "int a;\\n")])
    def test_multiple(self):
        r = "### FILE: a\\n" + F + "text\\nA\\n" + F + "\\n### FILE: b\\n" + F + "text\\nB\\n" + F
        self.assertEqual([p for p, _ in parse_file_blocks(r)], ["a", "b"])
    def test_plain_text(self):
        with self.assertRaises(ResponseFormatError): parse_file_blocks("done")
    def test_truncated(self):
        with self.assertRaises(ResponseFormatError): parse_file_blocks("### FILE: a\\n" + F + "c\\npartial")
    def test_later_truncated(self):
        r = "### FILE: a\\n" + F + "c\\nA\\n" + F + "\\n### FILE: b\\n" + F + "c\\npartial"
        with self.assertRaises(ResponseFormatError): parse_file_blocks(r)
    def test_duplicate_left_for_boundary_validator(self):
        r = "### FILE: a\\n" + F + "text\\n1\\n" + F + "\\n### FILE: a\\n" + F + "text\\n2\\n" + F
        self.assertEqual([p for p, _ in parse_file_blocks(r)], ["a", "a"])
if __name__ == "__main__": unittest.main()
