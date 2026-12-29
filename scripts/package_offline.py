"""Build a reproducible, stdlib-only offline checker ZIP from an explicit allowlist."""

import argparse
import hashlib
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
FILES = {
    "README.md": "docs/offline-download.md",
    "LICENSE": "LICENSE",
    "HERMES-QUICKCHECK.md": "docs/hermes-quickcheck.md",
    "QUICKCHECK-ARCHITECTURE.md": "docs/quickcheck-architecture.md",
    "PYDANTIC-QUICKCHECK.md": "docs/pydantic-quickcheck-prototype.md",
    **{
        f"scripts/{name}": f"scripts/{name}"
        for name in (
            "workflow_contract.py",
            "trace_diagnostics.py",
            "render_trace_report.py",
            "inspect_trace.py",
            "workflow_starter.py",
            "package_observations.py",
            "check_recorded_workflow.py",
            "hermes_usage_observations.py",
            "quickcheck.py",
            "quickcheck_pack.py",
            "quickcheck_observation.py",
            "hermes_quickcheck.py",
            "hermes_quickcheck_native.py",
            "hermes_quickcheck_report.py",
            "pydantic_quickcheck.py",
            "pydantic_quickcheck_native.py",
            "pydantic_quickcheck_report.py",
        )
    },
    **{
        f"integrations/pydantic_quickcheck/{name}": f"integrations/pydantic_quickcheck/{name}"
        for name in (
            ".dockerignore",
            "Dockerfile.arm64",
            "Dockerfile.amd64",
            "requirements-arm64.txt",
            "requirements-amd64.txt",
        )
    },
    **{
        f"examples/contracts/{name}": f"examples/contracts/{name}"
        for name in (
            "support-ticket/run.py",
            "incident-routing/README.md",
            "incident-routing/candidate.py",
            "incident-routing/draft.json",
            "incident-routing/fixtures.json",
            "incident-routing/requirements.lock",
            "incident-routing/run.py",
            "observer-packaging/record.py",
            "observer-packaging/README.md",
            "hermes-usage/prepare_demo.py",
            "hermes-usage/README.md",
            "document-routing/draft.json",
            "document-routing/profile.json",
            "document-routing/example-evidence.json",
            "document-routing/observations-pass.json",
            "document-routing/observations-fail.json",
            "document-routing/observations-blocked.json",
        )
    },
}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def member(name, raw, archive):
    info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    info.create_system = 3
    info.external_attr = 0o100644 << 16
    archive.writestr(info, raw, compress_type=zipfile.ZIP_STORED)


def build(output):
    files = {}
    for name, source in FILES.items():
        path = ROOT / source
        if path.resolve() != path or not path.is_file():
            raise ValueError(f"Missing or nonregular bundle input: {source}")
        files[name] = path.read_bytes()
    manifest = {
        "schema_version": 1,
        "files": {name: digest(raw) for name, raw in sorted(files.items())},
    }
    files["manifest.json"] = (
        json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    ).encode()
    with zipfile.ZipFile(output, "x") as archive:
        for name, raw in sorted(files.items()):
            member(name, raw, archive)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    build(args.out)
    print(f"{digest(args.out.read_bytes())}  {args.out.name}")


if __name__ == "__main__":
    main()
