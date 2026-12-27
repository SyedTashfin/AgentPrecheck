"""Release qualification using the pinned PageIndex RAG Bench Ragas importer.

Uses offline native evidence review, no model/judge/network and no deployment.
The operator provides a clone containing the exact upstream revision and paired
Ragas JSONL exports. Literal exact output, not semantic factuality.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tarfile
import tempfile

from agent_release_gate.compare_external import write_report_no_clobber
from agent_release_gate.ci_report import write_junit

PIN = "8318e3cec6d3aeda2ca1201d471a9d3c6dd1280d"
MAX_INPUT = 2 * 1024 * 1024
MODULES = {"integration.import_ragas", "integration.report"}


def snapshot(source, target):
    fd = os.open(source, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
    with os.fdopen(fd, "rb") as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            raise ValueError("input must be a regular file")
        data = f.read(MAX_INPUT + 1)
    if len(data) > MAX_INPUT:
        raise ValueError("input exceeds limit")
    target.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def run_pinned_module(root, module, args):
    if module not in MODULES:
        raise ValueError("unknown module")
    # Isolated Python path: only the pinned archive and installed dependencies.
    # No provider keys, user's HOME, production services or arbitrary commands.
    launcher = "import runpy,sys;sys.path.insert(0,sys.argv.pop(1));m=sys.argv.pop(1);sys.argv[0]=m;runpy.run_module(m,run_name='__main__')"
    return subprocess.run([sys.executable, "-I", "-c", launcher, str(root), module, *map(str, args)],
                          cwd=root, env={"PATH": os.defpath, "HOME": str(root), "PYTHONUNBUFFERED": "1"},
                          capture_output=True, timeout=30, text=True)


def evidence_coverage(bundle, required):
    """Count each question's retrieved reference pages in the imported evidence.

    A loss is a reference page the baseline retrieved and the candidate did not.
    Unless the operator requires every page, a loss is reported but does not gate.
    """
    retrieved = {(row["group_id"], row["question_id"]): set(row["retrieved_pages"])
                 for row in bundle["observations"]}
    cases, losses, incomplete = [], [], []
    for question in bundle["questions"]:
        ident, reference = question["id"], set(question["evidence_pages"])
        old, new = (reference & retrieved[group, ident] for group in ("baseline", "candidate"))
        cases.append({"id": ident, "reference_pages": len(reference),
                      "baseline_retrieved": len(old), "candidate_retrieved": len(new)})
        if old - new:
            losses.append(ident)
        if old != reference:
            incomplete.append(ident)
    return {"all_pages_required": required, "cases": cases, "losses": losses,
            "incomplete_baseline": incomplete}


def qualify(repo, baseline, candidate, pages, require_all_pages=False):
    with tempfile.TemporaryDirectory(prefix="arg-ragas-") as tmp:
        root = Path(tmp)
        # Read the exact versioned source from the repository object store,
        # not whatever uncommitted code happens to be in its working tree.
        archive = subprocess.run(["git", "-C", str(repo), "archive", "--format=tar", PIN, "integration"],
                                 check=True, capture_output=True, timeout=30, env={"PATH": os.defpath})
        with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
            tar.extractall(root, filter="data")
        hashes = {name: snapshot(path, root / name) for name, path in (
            ("baseline.jsonl", baseline), ("candidate.jsonl", candidate), ("pages.txt", pages))}
        imported = run_pinned_module(root, "integration.import_ragas", [
            "--baseline", root / "baseline.jsonl", "--candidate", root / "candidate.jsonl",
            "--pages", root / "pages.txt", "--output", root / "bundle.json", "--exact-match"])
        if imported.returncode != 0:
            raise ValueError("native Ragas import rejected input")
        reviewed = run_pinned_module(root, "integration.report", [
            "--bundle", root / "bundle.json", "--baseline", "baseline", "--candidate", "candidate"])
        if reviewed.returncode not in (0, 2):
            raise ValueError("native review failed")
        report = json.loads(reviewed.stdout)
        coverage = evidence_coverage(json.loads((root / "bundle.json").read_text(encoding="utf-8")),
                                     require_all_pages)
        n = report["expected_cases"]
        metrics = report["baseline_paired_metrics"]
        baseline_safe = (type(n) is int and n > 0 and report["paired_cases"] == n
                         and report["complete_pairs"] is True and report["comparable_standard_scope"] is True
                         and metrics["correct"] == n and metrics["gold_page_hits"] == n
                         and metrics["gold_page_total"] == n
                         and not (require_all_pages and coverage["incomplete_baseline"]))
        if not baseline_safe:
            code, decision = 2, "blocked_incomplete_or_unsafe_baseline"
        elif report["decision"] == "review_observed_regression" and reviewed.returncode == 2:
            code, decision = 1, "regression"
        elif report["decision"] == "no_observed_regression_on_recorded_cases" and reviewed.returncode == 0:
            code, decision = ((1, "regression") if require_all_pages and coverage["losses"]
                              else (0, "fixture_gate_pass"))
        else:
            code, decision = 2, "blocked_native_review"
        return code, {"schema_version": 1, "mode": "ragas_exact_output_release_gate",
                      "upstream_commit": PIN, "input_sha256": hashes, "decision": decision,
                      "exit_code": code, "native_review": report, "evidence_coverage": coverage,
                      "release_authorized": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("repo", "baseline", "candidate", "pages", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument('--junit', type=Path, help='Fresh CI JUnit artifact')
    parser.add_argument("--require-all-pages", action="store_true",
                        help="Fail if the candidate misses any annotated reference page; "
                             "the baseline must retrieve all of them")
    args = parser.parse_args()
    if os.path.lexists(args.out):
        print("BLOCKED: choose a fresh report path", file=sys.stderr)
        return 2
    try:
        code, result = qualify(args.repo, args.baseline, args.candidate, args.pages,
                               args.require_all_pages)
        write_report_no_clobber(args.out, result)
        if args.junit:
            native, coverage = result["native_review"], result["evidence_coverage"]
            if code == 2:
                cases = [("rag-suite", "error", "incomplete or unsafe reference evidence")]
            else:
                failures = set(native["correctness_regressions"]) | set(native["gold_page_losses"]) | set(native["substantive_output_losses"])
                if coverage["all_pages_required"]:
                    failures |= set(coverage["losses"])
                ids = failures | set(native["unchanged_correctness"]) | set(native["correctness_improvements"])
                if len(ids) != native["expected_cases"]:
                    raise ValueError("RAG per-case report count mismatch")
                cases = [(case, "failure" if case in failures else "pass", "retrieval or exact-output regression") for case in sorted(ids)]
            write_junit(args.junit, "rag-release-gate", cases)
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError, tarfile.TarError):
        print("BLOCKED: pinned RAG evidence could not be validated or published.", file=sys.stderr)
        if args.junit:
            try:
                write_junit(args.junit, "rag-release-gate", [("rag-suite", "error", "missing or invalid evidence")])
            except OSError:
                pass
        return 2
    print(f"{decision_label(result)} — {args.out}")
    return code


def decision_label(result):
    report, coverage = result["native_review"], result["evidence_coverage"]
    scope = "required" if coverage["all_pages_required"] else "reported only"
    return (f"{result['decision']}: exact-output losses={len(report['correctness_regressions'])}, "
            f"gold-page losses={len(report['gold_page_losses'])}, "
            f"page-coverage losses={len(coverage['losses'])} ({scope}); no production authorization")


if __name__ == "__main__":
    sys.exit(main())
