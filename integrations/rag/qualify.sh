#!/usr/bin/env bash
# Run the upstream and synthetic handbook controls offline.
set -euo pipefail
repo="${1:?path to pinned upstream RAG checkout}"
out="${2:?fresh output directory}"
mkdir -p "$out"
repo="$(cd "$repo" && pwd -P)"
inputs="$repo/integration/examples/ragas"
run() {
  uv run --locked python integrations/rag/qualify.py --repo "$repo" --baseline "$1" --candidate "$2" --pages "$inputs/handbook.txt" --out "$3" --junit "$3.xml"
}
run "$inputs/baseline.jsonl" "$inputs/baseline.jsonl" "$out/pass.json"
set +e
run "$inputs/baseline.jsonl" "$inputs/candidate.jsonl" "$out/regression.json"
rc=$?
set -e
test "$rc" = 1
set +e
run "$inputs/candidate.jsonl" "$inputs/candidate.jsonl" "$out/unsafe-baseline.json"
rc=$?
set -e
test "$rc" = 2
head -1 "$inputs/candidate.jsonl" > "$out/incomplete.jsonl"
set +e
run "$inputs/baseline.jsonl" "$out/incomplete.jsonl" "$out/incomplete-report.json"
rc=$?
set -e
test "$rc" = 2
test ! -e "$out/incomplete-report.json"
uv run --locked python - "$out" <<'PY'
import json,sys,pathlib,xml.etree.ElementTree as ET
p=pathlib.Path(sys.argv[1])
a,b,c=[json.loads((p/name).read_text()) for name in ("pass.json","regression.json","unsafe-baseline.json")]
assert a["decision"]=="fixture_gate_pass" and a["native_review"]["expected_cases"]==2
assert b["decision"]=="regression" and len(b["native_review"]["correctness_regressions"])==2 and len(b["native_review"]["gold_page_losses"])==1
assert c["decision"]=="blocked_incomplete_or_unsafe_baseline"
assert all(r["release_authorized"] is False for r in (a,b,c))
assert ET.parse(p/"pass.json.xml").getroot().get("failures")=="0"
assert ET.parse(p/"regression.json.xml").getroot().get("failures")=="2"
assert ET.parse(p/"incomplete-report.json.xml").getroot().get("errors")=="1"
PY
echo "PASS: actual pinned Ragas importer and RAG reviewer distinguish all four controls"

uv run --locked python integrations/rag/qualify_handbook.py "$repo" "$out/handbook"
echo "PASS: synthetic handbook isolates exact-answer and evidence-page regressions"
