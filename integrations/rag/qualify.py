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
import re
from pathlib import Path
import stat
import subprocess
import sys
import tarfile
import tempfile

from agent_release_gate.compare_external import load_report, write_report_no_clobber
from agent_release_gate.ci_report import write_junit

PIN = "8318e3cec6d3aeda2ca1201d471a9d3c6dd1280d"
MAX_INPUT = 2 * 1024 * 1024
MODULES = {"integration.import_ragas", "integration.report"}


class StalePagePolicy(ValueError):
    """The page policy was written for a different baseline file."""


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


def read_page_policy(path):
    """Read the baseline a policy is written for and its "all" or "any" per question ID.

    The importer numbers questions by baseline row, so the same IDs can mean other
    questions in another file. The policy therefore names one exact baseline.
    """
    document, digest = load_report(path)
    if (not isinstance(document, dict) or set(document) != {"schema_version", "baseline_sha256", "questions"}
            or type(document["schema_version"]) is not int or document["schema_version"] != 1):
        raise ValueError("invalid page policy")
    baseline, questions = document["baseline_sha256"], document["questions"]
    if not isinstance(baseline, str) or not re.fullmatch("[0-9a-f]{64}", baseline):
        raise ValueError("invalid page policy")
    if (not isinstance(questions, dict) or not questions
            or any(value not in ("all", "any") for value in questions.values())):
        raise ValueError("invalid page policy")
    return questions, baseline, digest


def evidence_coverage(bundle, required, policy=None):
    """Count each question's retrieved reference pages in the imported evidence.

    A loss is a reference page the baseline retrieved and the candidate did not.
    Unless the operator requires every page, a loss is reported but does not gate.
    An "any" question accepts each reference page, so it only loses its last one.
    """
    policy = policy or {}
    if not policy.keys() <= {question["id"] for question in bundle["questions"]}:
        raise ValueError("page policy names an unknown question")
    retrieved = {(row["group_id"], row["question_id"]): set(row["retrieved_pages"])
                 for row in bundle["observations"]}
    cases, losses, incomplete = [], [], []
    for question in bundle["questions"]:
        ident, reference = question["id"], set(question["evidence_pages"])
        old, new = (reference & retrieved[group, ident] for group in ("baseline", "candidate"))
        cases.append({"id": ident, "reference_pages": len(reference),
                      "baseline_retrieved": len(old), "candidate_retrieved": len(new)})
        if policy:
            cases[-1]["policy"] = policy.get(ident, "unlisted")
        either = policy.get(ident) == "any"
        if (old and not new) if either else old - new:
            losses.append(ident)
        if not old if either else old != reference:
            incomplete.append(ident)
    return {"all_pages_required": required, "cases": cases, "losses": losses,
            "incomplete_baseline": incomplete}


def gated(coverage, field):
    """Questions in a coverage list for which every reference page is required."""
    required = {case["id"] for case in coverage["cases"]
                if coverage["all_pages_required"] or case.get("policy") == "all"}
    return required & set(coverage[field])


def qualify(repo, baseline, candidate, pages, require_all_pages=False, page_policy=None):
    policy, policy_baseline, policy_hash = (read_page_policy(page_policy) if page_policy
                                            else (None, None, None))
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
        if policy and policy_baseline != hashes["baseline.jsonl"]:
            raise StalePagePolicy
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
                                     require_all_pages, policy)
        if policy:
            hashes["page_policy"] = policy_hash
        n = report["expected_cases"]
        metrics = report["baseline_paired_metrics"]
        baseline_safe = (type(n) is int and n > 0 and report["paired_cases"] == n
                         and report["complete_pairs"] is True and report["comparable_standard_scope"] is True
                         and metrics["correct"] == n and metrics["gold_page_hits"] == n
                         and metrics["gold_page_total"] == n
                         and not gated(coverage, "incomplete_baseline"))
        if not baseline_safe:
            code, decision = 2, "blocked_incomplete_or_unsafe_baseline"
        elif report["decision"] == "review_observed_regression" and reviewed.returncode == 2:
            code, decision = 1, "regression"
        elif report["decision"] == "no_observed_regression_on_recorded_cases" and reviewed.returncode == 0:
            code, decision = ((1, "regression") if gated(coverage, "losses")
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
    page_rule = parser.add_mutually_exclusive_group()
    page_rule.add_argument("--require-all-pages", action="store_true",
                           help="Fail if the candidate misses any annotated reference page; "
                                "the baseline must retrieve all of them")
    page_rule.add_argument("--page-policy", type=Path,
                           help='JSON file that sets "all" or "any" for individual question IDs '
                                "of one exact baseline")
    args = parser.parse_args()
    if os.path.lexists(args.out):
        print("BLOCKED: choose a fresh report path", file=sys.stderr)
        return 2
    try:
        code, result = qualify(args.repo, args.baseline, args.candidate, args.pages,
                               args.require_all_pages, args.page_policy)
        write_report_no_clobber(args.out, result)
        if args.junit:
            native, coverage = result["native_review"], result["evidence_coverage"]
            if code == 2:
                cases = [("rag-suite", "error", "incomplete or unsafe reference evidence")]
            else:
                failures = set(native["correctness_regressions"]) | set(native["gold_page_losses"]) | set(native["substantive_output_losses"])
                failures |= gated(coverage, "losses")
                ids = failures | set(native["unchanged_correctness"]) | set(native["correctness_improvements"])
                if len(ids) != native["expected_cases"]:
                    raise ValueError("RAG per-case report count mismatch")
                cases = [(case, "failure" if case in failures else "pass", "retrieval or exact-output regression") for case in sorted(ids)]
            write_junit(args.junit, "rag-release-gate", cases)
    except (OSError, ValueError, TypeError, KeyError, RecursionError, subprocess.SubprocessError, tarfile.TarError) as error:
        if isinstance(error, StalePagePolicy):
            print("BLOCKED: the page policy was written for a different baseline. Check its question IDs "
                  "against this baseline, then update baseline_sha256.", file=sys.stderr)
        else:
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
    if any("policy" in case for case in coverage["cases"]):
        scope = f"{len(gated(coverage, 'losses'))} required by page policy"
    else:
        scope = "required" if coverage["all_pages_required"] else "reported only"
    return (f"{result['decision']}: exact-output losses={len(report['correctness_regressions'])}, "
            f"gold-page losses={len(report['gold_page_losses'])}, "
            f"page-coverage losses={len(coverage['losses'])} ({scope}); no production authorization")


if __name__ == "__main__":
    sys.exit(main())
