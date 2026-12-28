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
