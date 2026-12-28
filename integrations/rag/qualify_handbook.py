"""Run scripted, synthetic handbook controls through the pinned RAG gate."""

import hashlib
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
HANDBOOK = HERE / "handbook-v1"
BASELINE = HANDBOOK / "baseline.jsonl"
TWO_PAGE = HANDBOOK / "two-page.jsonl"
EITHER_PAGE = HANDBOOK / "either-page.jsonl"


def main(repo, out):
    if not __debug__:
        sys.exit("Run without Python optimization to enable qualification assertions")
    out.mkdir()
    rows = [json.loads(line) for line in BASELINE.read_text().splitlines()]

    def candidate(name, samples):
        path = out / f"{name}.jsonl"
        with path.open("x") as file:
            for sample in samples:
                print(json.dumps(sample), file=file)
        return path

    def check(
        name,
        inputs,
        code,
        decision=None,
        *,
        baseline=BASELINE,
        answers=(),
        pages=(),
        coverage=None,
        strict=False,
        policy=None,
        gated=(),
        cases=6,
    ):
        report = out / f"{name}.json"
        junit = out / f"{name}.xml"
        command = [sys.executable, HERE / "qualify.py", "--repo", repo]
        command += ["--pages", HANDBOOK / "handbook.txt", "--baseline", baseline]
        command += ["--candidate", inputs, "--out", report, "--junit", junit]
        command += ["--require-all-pages"] if strict else []
        command += ["--page-policy", policy] if policy else []
        result = subprocess.run(command)
        assert result.returncode == code, (name, result.returncode)
        suite = ET.parse(junit).getroot()
        assert suite.get("errors") == ("1" if code == 2 else "0"), name
        if decision is None:
            assert not report.exists(), name
            return
        data = json.loads(report.read_text())
        assert data["exit_code"] == code and data["decision"] == decision, name
        assert data["release_authorized"] is False, name
        review = data["native_review"]
        assert review["expected_cases"] == review["paired_cases"] == cases, name
        assert tuple(review["correctness_regressions"]) == answers, name
        assert tuple(review["gold_page_losses"]) == pages, name
        assert review["substantive_output_losses"] == [], name
        measured = data["evidence_coverage"]
        assert measured["all_pages_required"] is strict, name
        assert len(measured["cases"]) == cases, name
        # Losing the only reference page is also a coverage loss.
        lost = pages if coverage is None else coverage
        assert tuple(measured["losses"]) == lost, name
        if code != 2:
            failed = {
                row.get("name") for row in suite if row.find("failure") is not None
            }
            assert failed == {*answers, *pages, *(lost if strict else gated)}, name
        # The applied rule is shown per question, and only when a policy is used.
        rules = json.loads(policy.read_text())["questions"] if policy else {}
        for case in measured["cases"]:
            rule = rules.get(case["id"], "unlisted") if policy else None
            assert case.get("policy") == rule, (name, case)
        return measured["cases"][-1]

    check("clean", BASELINE, 0, "fixture_gate_pass")

    wrong_answer = rows.copy()
    wrong_answer[2] = rows[2] | {"response": "20 minutes"}
    answer = candidate("wrong-answer", wrong_answer)
    check("wrong-answer", answer, 1, "regression", answers=("Q003",))

    mismatched = rows.copy()
    mismatched[0] = rows[0] | {"retrieved_context_ids": [2]}
    wrong_page = mismatched.copy()
    wrong_page[0] = mismatched[0] | {
        "retrieved_contexts": rows[1]["reference_contexts"]
    }
    page = candidate("wrong-page", wrong_page)
    check("wrong-page", page, 1, "regression", pages=("Q001",))
    check(
        "unsafe-baseline",
        page,
        2,
        "blocked_incomplete_or_unsafe_baseline",
        baseline=page,
    )

    check("missing-row", candidate("missing-row", rows[:-1]), 2)
    check("mismatched-page", candidate("mismatched-page", mismatched), 2)

    # Q007 needs pages 3 and 4. The six single-page questions stay unchanged.
    two_page = json.loads(TWO_PAGE.read_text())

    def retrieving(name, *numbers):
        ids = two_page["reference_context_ids"]
        texts = dict(zip(ids, two_page["reference_contexts"], strict=True))
        row = two_page | {
            "retrieved_context_ids": list(numbers),
            "retrieved_contexts": [texts[number] for number in numbers],
        }
        return candidate(name, [*rows, row])

    def counts(baseline, candidate):
        return {
            "id": "Q007",
            "reference_pages": 2,
            "baseline_retrieved": baseline,
            "candidate_retrieved": candidate,
        }

    both = retrieving("both-pages", 3, 4)
    one = retrieving("one-page", 3)
    neither = retrieving("no-pages")
    q007 = ("Q007",)
    for strict in (False, True):
        mode = "required" if strict else "reported"
        options = {"baseline": both, "strict": strict, "cases": 7}
        found = check(f"both-{mode}", both, 0, "fixture_gate_pass", **options)
        assert found == counts(2, 2), found
        # Only this control depends on the mode: the any-page hit is unchanged.
        code, decision = (1, "regression") if strict else (0, "fixture_gate_pass")
        found = check(f"one-lost-{mode}", one, code, decision, coverage=q007, **options)
        assert found == counts(2, 1), found
        found = check(
            f"both-lost-{mode}", neither, 1, "regression", pages=q007, **options
        )
        assert found == counts(2, 0), found

    options = {"baseline": one, "cases": 7}
    check("one-page-baseline-reported", one, 0, "fixture_gate_pass", **options)
    check(
        "one-page-baseline-required",
        both,
        2,
        "blocked_incomplete_or_unsafe_baseline",
        strict=True,
        **options,
    )

    # One run, two rules: Q007 needs both pages, Q008 is answered by either one.
    either_page = json.loads(EITHER_PAGE.read_text())

    def mixed(name, *retrieved):
        extra = []
        for question, numbers in zip((two_page, either_page), retrieved, strict=True):
            ids = question["reference_context_ids"]
            texts = dict(zip(ids, question["reference_contexts"], strict=True))
            extra.append(
                question
                | {
                    "retrieved_context_ids": list(numbers),
                    "retrieved_contexts": [texts[number] for number in numbers],
                }
            )
        return candidate(name, [*rows, *extra])

    def rules(name, text):
        path = out / f"{name}.policy.json"
        path.write_text(text)
        return path

    def bound(name, baseline, questions):
        """Write a policy for one exact baseline file."""
        digest = hashlib.sha256(baseline.read_bytes()).hexdigest()
        document = {"schema_version": 1, "baseline_sha256": digest}
        return rules(name, json.dumps(document | {"questions": questions}))

    all_or_any = {"Q007": "all", "Q008": "any"}
    full = mixed("mixed-full", (3, 4), (3, 4))
    alternative = mixed("mixed-alternative", (3, 4), (4,))
    required_lost = mixed("mixed-required-lost", (3,), (4,))
    required_gone = mixed("mixed-required-gone", (), (4,))
    either_gone = mixed("mixed-either-gone", (3, 4), ())
    policy = bound("full", full, all_or_any)
    options = {"baseline": full, "policy": policy, "cases": 8}
    passed, blocked = "fixture_gate_pass", "blocked_incomplete_or_unsafe_baseline"
    check("policy-full", full, 0, passed, **options)
    check("policy-alternative", alternative, 0, passed, **options)
    check(
        "policy-required-lost",
        required_lost,
        1,
        "regression",
        coverage=q007,
        gated=q007,
        **options,
    )
    check(
        "policy-either-gone", either_gone, 1, "regression", pages=("Q008",), **options
    )
    # The baseline may use one alternative page, but not one of two required pages.
    # The candidate may then answer from the other alternative.
    swapped = mixed("mixed-swapped", (3, 4), (3,))
    options["baseline"] = alternative
    options["policy"] = bound("alternative", alternative, all_or_any)
    check("policy-alternative-baseline", swapped, 0, passed, **options)
    options["baseline"] = required_lost
    options["policy"] = bound("required-lost", required_lost, all_or_any)
    check("policy-incomplete-baseline", full, 2, blocked, **options)

    # Question IDs follow the baseline's row order. After swapping its last two rows,
    # the same policy would require both pages of the wrong question and miss this loss.
    page_lost = mixed("mixed-page-lost", (3,), (3, 4))
    options = {"baseline": full, "policy": policy, "cases": 8}
    check(
        "policy-page-lost",
        page_lost,
        1,
        "regression",
        coverage=q007,
        gated=q007,
        **options,
    )
    lines = full.read_text().splitlines()
    reordered = out / "mixed-reordered.jsonl"
    reordered.write_text("\n".join([*lines[:-2], lines[-1], lines[-2]]) + "\n")
    check("policy-reordered-baseline", page_lost, 2, baseline=reordered, policy=policy)
    # A policy written for the new order finds the same lost page, now under Q008.
    options = {"baseline": reordered, "cases": 8}
    options["policy"] = bound("reordered", reordered, {"Q007": "any", "Q008": "all"})
    q008 = ("Q008",)
    check(
        "policy-rebound",
        page_lost,
        1,
        "regression",
        coverage=q008,
        gated=q008,
        **options,
    )
    # Candidate rows are paired by question text, so their order does not matter.
    options = {"baseline": full, "policy": policy, "cases": 8}
    check("policy-reordered-candidate", reordered, 0, passed, **options)

    digest = hashlib.sha256(full.read_bytes()).hexdigest()

    def questions(text, baseline=f'"baseline_sha256": "{digest}", '):
        return f'{{"schema_version": 1, {baseline}"questions": {{{text}}}}}'

    # Unlisted Q007 only reports a partial loss, but still fails without any page.
    options = {"baseline": full, "cases": 8}
    options["policy"] = rules("unlisted", questions('"Q008": "any"'))
    check("unlisted-one-lost", required_lost, 0, passed, coverage=q007, **options)
    check("unlisted-both-lost", required_gone, 1, "regression", pages=q007, **options)

    for name, text in {
        "unknown-id": questions('"Q007": "all", "Q099": "any"'),
        "duplicate-id": questions('"Q007": "all", "Q007": "any"'),
        "invalid-value": questions('"Q007": "some"'),
        "no-questions": questions(""),
        "wrong-version": questions('"Q007": "all"').replace(": 1,", ": 2,"),
        "no-baseline": questions('"Q007": "all"', ""),
        "invalid-baseline": questions('"Q007": "all"', '"baseline_sha256": "", '),
        "not-json": "Q007: all",
    }.items():
        check(name, full, 2, baseline=full, policy=rules(name, text))
    check("missing-policy", full, 2, baseline=full, policy=out / "absent.json")

    both_rules = out / "both-rules.json"
    command = [sys.executable, HERE / "qualify.py", "--repo", repo, "--out", both_rules]
    command += ["--pages", HANDBOOK / "handbook.txt", "--baseline", full]
    command += ["--candidate", full, "--require-all-pages", "--page-policy", policy]
    assert subprocess.run(command).returncode == 2
    assert not both_rules.exists()


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
