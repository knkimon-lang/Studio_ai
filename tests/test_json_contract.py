import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from json_contract import JSONContractError, parse_object

F = chr(96) * 3


class JSONContractTests(unittest.TestCase):
    def test_accepts_one_json_object(self):
        self.assertEqual(parse_object('{"decision":"continue"}'), {"decision": "continue"})

    def test_accepts_exact_json_fence(self):
        self.assertEqual(parse_object(F + 'json\n{"decision":"blocked"}\n' + F), {"decision": "blocked"})

    def test_rejects_prose_before_or_after_json(self):
        for value in ('Here is the result: {"decision":"continue"}',
                      '{"decision":"continue"} trailing text'):
            with self.subTest(value=value), self.assertRaises(JSONContractError):
                parse_object(value)

    def test_rejects_duplicate_keys(self):
        with self.assertRaisesRegex(JSONContractError, "duplicate JSON key"):
            parse_object('{"decision":"continue","decision":"complete"}')

    def test_rejects_nonstandard_constants(self):
        with self.assertRaises(JSONContractError):
            parse_object('{"score":NaN}')

    def test_rejects_non_object_root(self):
        with self.assertRaises(JSONContractError):
            parse_object('["not","an","object"]')


if __name__ == "__main__":
    unittest.main()
