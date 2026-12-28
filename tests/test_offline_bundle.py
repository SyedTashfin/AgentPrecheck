"""The real downloadable archive must work without the development checkout."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "scripts/package_offline.py"


def run(args, cwd):
    return subprocess.run(
        [sys.executable, *map(str, args)],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=30,
    )


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def test_reproducible_download_and_real_extracted_user_workflow(tmp_path):
    a = tmp_path / "a.zip"
    b = tmp_path / "b.zip"
    assert run([PACK, "--out", a], tmp_path).returncode == 0
    assert run([PACK, "--out", b], tmp_path).returncode == 0
    assert a.read_bytes() == b.read_bytes()
    old = a.read_bytes()
    assert run([PACK, "--out", a], tmp_path).returncode != 0
    assert a.read_bytes() == old
    extract = tmp_path / "extract"
    extract.mkdir()
    with zipfile.ZipFile(a) as archive:
        names = archive.namelist()
        assert len(names) == len(set(names))
        manifest = json.loads(archive.read("manifest.json"))
        assert set(names) == set(manifest["files"]) | {"manifest.json"}
        assert all(
            not Path(name).is_absolute() and ".." not in Path(name).parts
            for name in names
        )
        assert not any(name.startswith((".git", ".env")) for name in names)
        for name, digest in manifest["files"].items():
            assert sha(archive.read(name)) == digest
        archive.extractall(extract)
    results = extract / "results"
    demo = run(["examples/contracts/support-ticket/run.py", "--out", results], extract)
    assert demo.returncode == 0, demo.stderr
    summary = json.loads((results / "summary.json").read_bytes())
    assert summary["outcomes"] == {"reference": 0, "mapping-bug": 1, "missing": 2}
    assert summary["evaluator_model_tokens"] == 0
    assert not summary["release_authorized"]


def test_adaptable_incident_template_from_download(tmp_path):
    archive_path = tmp_path / "offline.zip"
    assert run([PACK, "--out", archive_path], tmp_path).returncode == 0
    extract = tmp_path / "extract"
    extract.mkdir()
    with zipfile.ZipFile(archive_path) as archive:
        archive.extractall(extract)
    script = "examples/contracts/incident-routing/run.py"
    out = extract / "incident-run"
    demo = run([script, "--scripted", "--out", out], extract)
    assert demo.returncode == 0, demo.stderr
    profile = json.loads((out / "profile-components.json").read_bytes())
    assert profile["framework_version"] == "stdlib-scripted-v1"
    baseline = out / "baseline.json"
    pinned = baseline.read_bytes()
    for mode, counts in (
        ("reference", {"pass": 3, "fail": 0, "blocked": 0}),
        ("regressed", {"pass": 2, "fail": 1, "blocked": 0}),
        ("missing", {"pass": 2, "fail": 0, "blocked": 1}),
    ):
        report = json.loads((out / f"{mode}-report.json").read_bytes())
        assert report["counts"] == counts
        assert report["release_authorized"] is False
        observations = json.loads((out / f"{mode}-observations.json").read_bytes())
        critical = next(
            case for case in observations["cases"] if case["id"] == "critical"
        )
        evidence = out / mode / "evidence/critical.json"
        if mode == "missing":
            assert critical["status"] == "blocked"
        else:
            assert critical["evidence_sha256"] == sha(evidence.read_bytes())
            assert critical["observed"]["queue"] == (
                "normal" if mode == "regressed" else "oncall"
            )
    # Exercise the documented real user command, separate from the demo wrapper.
    checked = extract / "reviewed-change"
    review = run(
        [
            "scripts/check_recorded_workflow.py",
            "--contract",
            out / "contract.json",
            "--profile",
            out / "profile.json",
            "--results",
            out / "regressed/results.json",
            "--evidence-dir",
            out / "regressed/evidence",
            "--candidate-id",
            "regressed",
            "--trusted-observer",
            "--baseline",
            baseline,
            "--baseline-observations",
            out / "reference-observations.json",
            "--out-dir",
            checked,
        ],
        extract,
    )
    assert review.returncode == 1, review.stderr
    assert (checked / "report.json").read_bytes() == (
        out / "regressed-comparison.json"
    ).read_bytes()
    assert baseline.read_bytes() == pinned
    replay = extract / "incident-replay"
    result = run([script, "--replay", out, "--out", replay], extract)
    assert result.returncode == 0, result.stderr
    for name in (
        "reference-report.json",
        "regressed-comparison.json",
        "missing-comparison.json",
        "baseline.json",
    ):
        assert (replay / name).read_bytes() == (out / name).read_bytes()
    # The observer's recorded state must agree with the resulting evidence.
    raw_evidence = out / "regressed/evidence/critical.json"
    drifted = json.loads(raw_evidence.read_bytes())
    drifted["final_state"]["OPS-1"] = "oncall"
    raw_evidence.write_text(json.dumps(drifted), encoding="utf-8")
    invalid = run(
        [script, "--replay", out, "--out", extract / "invalid-replay"], extract
    )
    assert invalid.returncode != 0
    assert "state/event mismatch" in invalid.stderr
    assert baseline.read_bytes() == pinned
