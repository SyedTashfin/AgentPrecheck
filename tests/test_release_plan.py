import json
from itertools import permutations
from pathlib import Path

import pytest

from agent_release_gate.release_plan import qualify, read_plan

ROOT = Path(__file__).resolve().parents[1]
CAPTURE = ROOT / "integrations/deepagents/captures/mcp-suite"
RETAIL = {
    "id": "retail",
    "kind": "mcp-suite",
    "report": str(CAPTURE / "suite.json"),
    "baseline": str(CAPTURE / "reference.json"),
}


def plan(tmp_path, packs):
    p = tmp_path / "plan.json"
    p.write_text(
        json.dumps({"schema_version": 1, "release_id": "test-version", "packs": packs})
    )
    return p


def test_replay_real_suite_pass(tmp_path):
    code, result = qualify(plan(tmp_path, [RETAIL]))
    assert code == 0 and result["release_authorized"] is False
    assert result["packs"][0]["passes"] == {"baseline": 6, "candidate": 6}
    assert result["release_id_is_operator_declared"] is True


@pytest.mark.parametrize(
    "order, expected_code, expected_decision",
    [
        (("retail", "matched"), 0, "fixture_gate_pass"),
        *((order, 1, "regression") for order in permutations(("retail", "loss"))),
        *(
            (order, 2, "blocked")
            for order in permutations(("retail", "loss", "missing"))
        ),
    ],
    ids=lambda value: "-".join(value) if isinstance(value, tuple) else None,
)
def test_pack_precedence_and_order(
    tmp_path, monkeypatch, order, expected_code, expected_decision
):
    documents = {"kind": "document-intake", "baseline": "baseline.json"}
    packs = {
        "retail": RETAIL,
        "matched": {**documents, "id": "matched", "candidate": "baseline.json"},
        "loss": {**documents, "id": "loss", "candidate": "loss.json"},
        "missing": {**RETAIL, "id": "missing", "report": "absent.json"},
    }
    outcomes = {
        "retail": (0, "fixture_gate_pass"),
        "matched": (0, "fixture_gate_pass"),
        "loss": (1, "regression"),
        "missing": (2, "blocked_missing_or_invalid_evidence"),
    }

    def review_documents(pack, base, temporary):
        assert pack["kind"] == "document-intake"
        code, decision = outcomes[pack["id"]]
        return code, {"decision": decision}

    monkeypatch.setattr("agent_release_gate.release_plan.native_pack", review_documents)
    code, result = qualify(plan(tmp_path, [packs[name] for name in order]))

    assert code == result["exit_code"] == expected_code
    assert result["decision"] == expected_decision
    assert result["release_authorized"] is False
    assert [(p["id"], p["exit_code"], p["decision"]) for p in result["packs"]] == [
        (name, *outcomes[name]) for name in order
    ]


def test_missing_or_changed_suite_cannot_pass(tmp_path):
    p = plan(tmp_path, [{**RETAIL, "report": "absent.json"}])
    assert qualify(p)[0] == 2
    tampered = tmp_path / "tampered.json"
    obj = json.loads((CAPTURE / "suite.json").read_text())
    obj["candidate_reports"].pop()
    tampered.write_text(json.dumps(obj))
    assert qualify(plan(tmp_path, [{**RETAIL, "report": str(tampered)}]))[0] == 2


def test_arbitrary_commands_not_supported(tmp_path):
    p = plan(tmp_path, [{**RETAIL, "command": "run arbitrary shell"}])
    with pytest.raises(ValueError):
        read_plan(p)
