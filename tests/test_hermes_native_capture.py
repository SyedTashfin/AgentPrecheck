"""Replay the actual recorded native CLI pair with no runtime or model dependencies."""

import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def test_recorded_native_oneshot_pair(tmp_path):
    out = tmp_path / "native"
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "examples/contracts/hermes-usage/replay_native_capture.py"),
            "--out",
            str(out),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    reference = json.loads((out / "reference/report.json").read_bytes())
    candidate = json.loads((out / "wrong-final/report.json").read_bytes())
    assert reference["current_qualification"] == "pass"
    assert candidate["current_qualification"] == "fail"
    assert candidate["comparison"]["assertion_changes"][0]["new_failed_checks"] == [
        {"field": "final_exact", "op": "eq"}
    ]
    assert not reference["release_authorized"] and not candidate["release_authorized"]
