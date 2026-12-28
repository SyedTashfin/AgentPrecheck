"""The isolated native relay accepts bytes, not arbitrary text or unbounded input."""

import base64
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import unittest
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "native_quickcheck", ROOT / "scripts" / "hermes_quickcheck_native.py"
)
NATIVE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(NATIVE)


class RelayTest(unittest.TestCase):
    def relay_from(self, line):
        wrapper = io.TextIOWrapper(io.BytesIO(line), encoding="utf-8")
        with patch.object(NATIVE.sys, "stdin", wrapper):
            with contextlib.redirect_stdout(io.StringIO()) as emitted:
                response = NATIVE.relay(b"{}")
        self.assertEqual(emitted.getvalue(), "MODEL_RELAY e30=\n")
        return response

    def line(self, raw_body, **overrides):
        reply = {
            "code": 200,
            "body": base64.b64encode(raw_body).decode("ascii"),
            "content_type": "application/json",
        }
        reply.update(overrides)
        return json.dumps(reply).encode() + b"\n"

    def test_roundtrip_raw_response(self):
        for body in (b"{}", b"\xff", b""):
            self.assertEqual(
                self.relay_from(self.line(body)), (200, body, "application/json")
            )

    def test_invalid_response_envelope_and_base64(self):
        for line in (
            b"{}\n",
            self.line(b"{}", body_extra="unknown"),
            self.line(b"{}", code=True),
            self.line(b"{}", content_type="text/html"),
            self.line(b"{}", body="not!base64"),
            self.line(b"{}", body="e30=\n"),
            self.line(b"{}", body="e30"),
            self.line(b"{}", body=123),
            self.line(b"{}").rstrip(b"\n"),
        ):
            with self.subTest(line=line), self.assertRaises(ValueError):
                self.relay_from(line)

    def test_decoded_and_encoded_limits(self):
        with patch.object(NATIVE, "MAX_RESPONSE_BYTES", 256):
            self.assertEqual(self.relay_from(self.line(b"a" * 256))[1], b"a" * 256)
            with self.assertRaisesRegex(ValueError, "relay-response-size"):
                self.relay_from(self.line(b"a" * 257))
            with self.assertRaisesRegex(ValueError, "relay-response-size"):
                self.relay_from(b" " * 513 + b"\n")

    def test_bounded_evidence_preserves_empty_and_detects_missing_or_oversized(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "observer.jsonl"
            self.assertEqual(NATIVE.bounded_evidence(path, 8), (None, "missing"))
            path.write_bytes(b"")
            self.assertEqual(NATIVE.bounded_evidence(path, 8), (b"", None))
            path.write_bytes(b"12345678")
            self.assertEqual(NATIVE.bounded_evidence(path, 8), (b"12345678", None))
            path.write_bytes(b"123456789")
            self.assertEqual(NATIVE.bounded_evidence(path, 8), (None, "oversized"))

    def test_bounded_evidence_handles_io_errors_without_raw_text(self):
        with patch.object(Path, "open", side_effect=PermissionError("private path")):
            self.assertEqual(
                NATIVE.bounded_evidence(Path("observer.jsonl"), 8),
                (None, "unavailable"),
            )

    def test_fixture_compiles(self):
        compile(NATIVE.TOOL_SOURCE, "fixture", "exec")
