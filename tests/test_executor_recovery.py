import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from executor_recovery import ExecutorFormatExhausted, apply_with_format_recovery
from response_parser import ResponseFormatError


class ExecutorRecoveryTests(unittest.TestCase):
    def test_recovers_after_two_malformed_responses(self):
        requests = []
        applied = []

        def apply(reply):
            if reply != "valid":
                raise ResponseFormatError("missing FILE blocks")
            applied.append(reply)
            return ["session.c"]

        def retry(attempt, error):
            requests.append((attempt, error))
            return "valid" if attempt == 2 else "still malformed"

        changed, errors = apply_with_format_recovery(
            "malformed", apply, retry, max_attempts=3
        )
        self.assertEqual(changed, ["session.c"])
        self.assertEqual(len(errors), 2)
        self.assertEqual(len(requests), 2)
        self.assertEqual(applied, ["valid"])

    def test_stops_after_bounded_attempts(self):
        requests = []

        def apply(reply):
            raise ResponseFormatError("truncated file block")

        def retry(attempt, error):
            requests.append(attempt)
            return "malformed again"

        with self.assertRaises(ExecutorFormatExhausted) as caught:
            apply_with_format_recovery("bad", apply, retry, max_attempts=3)
        self.assertEqual(len(caught.exception.errors), 3)
        self.assertEqual(requests, [1, 2])

    def test_semantic_guard_failure_is_not_retried_as_format_error(self):
        requests = []

        def apply(reply):
            raise ValueError("build manifest task authorization denied")

        with self.assertRaisesRegex(ValueError, "authorization denied"):
            apply_with_format_recovery("validly formatted", apply,
                                       lambda attempt, error: requests.append(attempt))
        self.assertEqual(requests, [])

    def test_retry_limit_is_bounded(self):
        with self.assertRaises(ValueError):
            apply_with_format_recovery("bad", lambda reply: None,
                                       lambda attempt, error: "bad", max_attempts=20)


if __name__ == "__main__":
    unittest.main()
