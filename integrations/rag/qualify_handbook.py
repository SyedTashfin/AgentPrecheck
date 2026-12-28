"""Run scripted, synthetic handbook controls through the pinned RAG gate."""

import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
HANDBOOK = HERE / "handbook-v1"
BASELINE = HANDBOOK / "baseline.jsonl"
TWO_PAGE = HANDBOOK / "two-page.jsonl"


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
        cases=6,
    ):
        report = out / f"{name}.json"
        junit = out / f"{name}.xml"
        command = [sys.executable, HERE / "qualify.py", "--repo", repo]
        command += ["--pages", HANDBOOK / "handbook.txt", "--baseline", baseline]
        command += ["--candidate", inputs, "--out", report, "--junit", junit]
        command += ["--require-all-pages"] if strict else []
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
            assert failed == {*answers, *pages, *(lost if strict else ())}, name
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


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
