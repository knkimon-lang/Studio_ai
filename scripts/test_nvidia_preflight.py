"""Offline tests for NVIDIA live model discovery and chat smoke-test fallback."""
from __future__ import annotations

import io
import json
import os
import unittest
from unittest.mock import patch

os.environ.setdefault("NVIDIA_API_KEY", "unit-test-key")
os.environ.setdefault("NVIDIA_MODEL", "auto")
os.environ.setdefault("PROJECT_GOAL", "unit test")
os.environ.setdefault("TARGETS", "README.md")
os.environ.setdefault("CHECK_PROFILE", "none")

from scripts import orchestrator


class Response:
    def __init__(self, payload: dict):
        self.raw = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, size: int = -1) -> bytes:
        return self.raw if size < 0 else self.raw[:size]


class FakeOpener:
    def __init__(self):
        self.calls = 0

    def open(self, _request, timeout=60):
        self.calls += 1
        if self.calls == 1:
            raise orchestrator.urllib.error.HTTPError(
                "https://integrate.api.nvidia.com/v1/chat/completions",
                404, "model unavailable", {}, io.BytesIO(b"not served"),
            )
        return Response({
            "choices": [{"message": {"content": "STUDIO_AI_NVIDIA_PREFLIGHT_OK"}}]
        })


class NvidiaPreflightTests(unittest.TestCase):
    def test_auto_selection_skips_unavailable_model_and_smoke_tests_next(self):
        catalog = {
            "data": [
                {"id": "nvidia/nemotron-3-ultra-550b-a55b"},
                {"id": "deepseek-ai/deepseek-v4-pro"},
            ]
        }
        opener = FakeOpener()
        with (
            patch.object(orchestrator.urllib.request, "urlopen", return_value=Response(catalog)),
            patch.object(orchestrator.urllib.request, "build_opener", return_value=opener),
            patch.object(orchestrator, "NVIDIA_MODEL", "auto"),
        ):
            selected = orchestrator.validate_nvidia_model()
        self.assertEqual(selected, "deepseek-ai/deepseek-v4-pro")
        self.assertEqual(opener.calls, 2)

    def test_explicit_model_missing_from_live_catalog_fails_before_chat(self):
        catalog = {"data": [{"id": "deepseek-ai/deepseek-v4-pro"}]}
        opener = FakeOpener()
        with (
            patch.object(orchestrator.urllib.request, "urlopen", return_value=Response(catalog)),
            patch.object(orchestrator.urllib.request, "build_opener", return_value=opener),
            patch.object(orchestrator, "NVIDIA_MODEL", "retired/model"),
        ):
            with self.assertRaisesRegex(RuntimeError, "not listed"):
                orchestrator.validate_nvidia_model()
        self.assertEqual(opener.calls, 0)


if __name__ == "__main__":
    unittest.main()
