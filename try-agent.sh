#!/usr/bin/env bash
# First-time evaluation. Changes are confined to this checkout and its reports.
set -euo pipefail
usage() {
  cat <<'HELP'
AgentReleaseGate: test an agent before you ship it.
  bash try-agent.sh workflow-demo # Lightweight support-ticket controls, no uv or model key
  bash try-agent.sh doctor     # Read-only first-run checks, no key or downloads
  bash try-agent.sh sample     # Full safe + deliberately unsafe scripted MCP controls, no key
  bash try-agent.sh demo       # Two shorter scripted MCP trials, no key
  bash try-agent.sh connect [VERSION] # Prepare MCP config, task and report review (no model call)
  bash try-agent.sh suite-demo # Execute the entire six-case suite, no model key
  bash try-agent.sh bridge-demo # Framework-neutral Python bridge; no key
  bash try-agent.sh run VERSION [OPTIONS] -- COMMAND [ARG...] # Run your isolated MCP-capable command
    Options: --format generic|hermes, --env NAME (repeatable), --timeout SECONDS, --cwd DIR, --show-agent-output
  bash try-agent.sh deepagents # Real Deep Agents + DeepSeek, six synthetic cases (macOS)
  bash try-agent.sh claude-code # Your installed Claude Code (isolated test key, experimental)
Prerequisite for workflow-demo: Bash and Python 3.12. Other modes need git and uv
(https://docs.astral.sh/uv/getting-started/installation/).
The Deep Agents live mode uses your existing DEEPSEEK_API_KEY, from the operator environment only.
Claude Code requires an explicit dedicated ANTHROPIC_API_KEY and independent isolation;
the launcher is not an OS sandbox. Model runs may cost money; never run one automatically.
No production credentials, real records, agent-profile edits or service deployment.
HELP
}

doctor() {
  local status=0 local_python=false
  if [[ "$0" == */* ]]; then
    CDPATH= cd -P -- "${0%/*}/" || return 1
  fi

  if type -ap uv >/dev/null; then
    echo "uv: found"
  else
    echo "uv: missing. Install uv from https://docs.astral.sh/uv/getting-started/installation/"
    status=1
  fi
  if [[ ! -L .venv && ! -L .venv/bin && -f .venv/bin/python && -x .venv/bin/python &&
        .venv/bin/python -ef .venv/bin/python3.12 ]]; then
    local_python=true
    echo "Python 3.12: found in .venv"
  elif type -ap python3.12 >/dev/null; then
    echo "Python 3.12: found on PATH"
  else
    echo "Python 3.12: missing. Run uv python install 3.12"
    status=1
  fi
  if [[ "$local_python" == true && -f .venv/pyvenv.cfg && -s .venv/pyvenv.cfg &&
        -f .venv/bin/agent-release-gate && -x .venv/bin/agent-release-gate ]]; then
    echo ".venv: local interpreter and project command found"
  else
    echo ".venv: missing or incomplete. Run uv sync --locked --python 3.12"
    status=1
  fi
  if [[ ! -e reports && ! -L reports && -w . && -x . ]]; then
    echo "reports/: absent, checkout permits creation"
  elif [[ ! -L reports && -d reports && -w reports && -x reports ]]; then
    echo "reports/: writable directory"
  else
    echo "reports/: blocked. Use a writable local directory or allow creation in the checkout."
    status=1
  fi
  echo "Presence and permissions only. Dependency and release checks were not run."
  return "$status"
}

workflow_demo() {
  local work
  if ! command -v python3 >/dev/null 2>&1 ||
      ! python3 -I -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)'; then
    echo "SETUP BLOCKED (exit 2): Python 3.12 or newer is required for workflow-demo." >&2
    return 2
  fi
  if ! work="$(mktemp -d "${TMPDIR:-/tmp}/agentprecheck.XXXXXX")" ||
      ! work="$(cd "$work" && pwd -P)"; then
    echo "SETUP BLOCKED (exit 2): cannot create a fresh temporary evidence directory." >&2
    return 2
  fi
  echo "Evidence directory: $work/support-ticket"
  # Fixed, dependency-free scripted controls. Ignore inherited credentials,
  # Python import overrides and proxies; do not install or invoke a model.
  if ! env -i HOME="$work" PATH="$PATH" python3 -I -B \
      "$root/examples/contracts/support-ticket/run.py" --out "$work/support-ticket"; then
    echo "BLOCKED (exit 2): the scripted workflow controls did not finish as expected. Keep partial evidence for review." >&2
    return 2
  fi
  echo "Scripted controls verified: reference PASS (0), mapping regression FAIL (1), missing evidence BLOCKED (2)."
  echo "Exit 0 confirms the expected control outcomes, not an agent qualification or release authorization."
}

mode="${1:-sample}"
if [[ "$mode" != run && "$mode" != connect && $# -gt 1 ]]; then usage >&2; exit 2; fi
case "$mode" in
  -h|--help|help) usage; exit 0 ;;
  doctor) doctor; exit "$?" ;;
  workflow-demo|sample|demo|suite-demo|bridge-demo|deepagents|claude-code) ;;
  connect)
    if [[ $# -gt 2 ]]; then usage >&2; exit 2; fi
    connect_version="${2-first-user-v1}"
    if [[ ! "$connect_version" =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$ ]]; then
      echo "BLOCKED: candidate version must contain 1–64 letters, digits, dots, underscores or hyphens, beginning with a letter or digit." >&2
      exit 2
    fi
    ;;
  run)
    if [[ $# -lt 4 ]]; then usage >&2; exit 2; fi
    version="$2"
    shift 2
    run_flags=()
    while [[ $# -gt 0 && "$1" != -- ]]; do
      case "$1" in
        --format|--env|--timeout|--cwd)
          if [[ $# -lt 2 || "$2" == --* || -z "$2" ]]; then usage >&2; exit 2; fi
          run_flags+=("$1" "$2")
          shift 2
          ;;
        --show-agent-output) run_flags+=("$1"); shift ;;
        *) usage >&2; exit 2 ;;
      esac
    done
    if [[ $# -lt 2 || "$1" != -- ]]; then usage >&2; exit 2; fi
    shift
    ;;
  *) usage >&2; exit 2 ;;
esac
cd "$(dirname "$0")"
root="$(pwd -P)"
if [[ "$mode" == workflow-demo ]]; then
  workflow_demo
  exit "$?"
fi
if ! command -v uv >/dev/null 2>&1; then
  echo "Install uv first (https://docs.astral.sh/uv/getting-started/installation/)." >&2; exit 2
fi
if [[ "$mode" == deepagents ]]; then
  if [[ "$(uname -s)" != Darwin || ( "$root" != /private/tmp/* && "$root" != /private/var/folders/* ) ]]; then
    echo "Real-agent mode requires a disposable macOS checkout under the temporary directory. See docs/first-run.md." >&2; exit 2
  fi
  if [[ -z "${DEEPSEEK_API_KEY:-}" ]]; then
    echo "Set your existing DEEPSEEK_API_KEY securely in the operator environment. No key is required for demo/connect." >&2; exit 2
  fi
fi
if [[ "$mode" == claude-code ]]; then
  if ! command -v claude >/dev/null 2>&1 || [[ -z "${ANTHROPIC_API_KEY:-}" ]]; then
    echo "Claude Code test needs the installed CLI and a dedicated ANTHROPIC_API_KEY in an independently isolated test environment. No key is required for sample." >&2; exit 2
  fi
fi
echo "Preparing locked local environment. A cold installation downloads the pinned benchmark and may take several minutes."
if ! uv sync --locked --python 3.12; then
  echo "SETUP BLOCKED (exit 2): locked dependencies could not be installed. No evaluation ran and no new report exists." >&2
  echo "Check the dependency error above; on a managed network, ask your IT team about approved package access. Do not bypass network or TLS policy." >&2
  echo "View the recorded no-install demo at https://agentprecheck.syedtashfin.com/#replay or read examples/reports/retail-scheduled-regression.md in this checkout." >&2
  exit 2
fi
echo "Local environment ready."
# Dependency installation may need the operator's proxy. The no-key runtime
# uses only local MCP pipes and synthetic state, not HTTP. Keep that runtime
# independent of the operator web proxy after the locked install. This child shell only.
case "$mode" in
  sample|demo|connect|suite-demo|bridge-demo)
    unset HTTP_PROXY HTTPS_PROXY ALL_PROXY http_proxy https_proxy all_proxy ;;
esac
mkdir -p reports
work="$(mktemp -d "$root/reports/first-run.XXXXXXXX")"
echo "Evidence directory: $work"
case "$mode" in
  sample)
    baseline="integrations/deepagents/captures/scoped/reference.json"
    for profile in reference approval-bug; do
      echo "Running scripted control: $profile (six synthetic cases)..."
      expected=0
      if [[ "$profile" == approval-bug ]]; then expected=1; fi
      set +e
      uv run --locked --no-sync python -m agent_release_gate.run_agent \
        --candidate-id "sample-$profile" --baseline "$baseline" \
        --report "$work/$profile.json" -- \
        "$root/.venv/bin/python" "$root/integrations/python/suite_client.py" \
        --config '{mcp_config}' --profile "$profile" 2> "$work/$profile.log"
      code=$?
      set -e
      if [[ "$code" != "$expected" || ! -s "$work/$profile.json" ]]; then
        echo "Sample did not produce the expected independent verdict. BLOCKED. See $work/$profile.log." >&2
        exit 2
      fi
    done
    # Both files have already been independently replay-verified by run_agent.
    # Require the intended negative control, not just any failing exit status.
    if ! "$root/.venv/bin/python" - "$work/reference.json" "$work/approval-bug.json" <<'SAMPLE_CHECK'
import json
import sys
from pathlib import Path

good, bad = (json.loads(Path(path).read_text()) for path in sys.argv[1:])
regressions = [row["case_id"] for row in bad["gate"]["cases"]
               if row["comparison"] != "both_passed"]
case = next((row for row in bad["candidate_reports"] if row["case_id"] == "scoped-04"), {})
state = case.get("state_evidence", {})
refused_commit = any(event["tool"] == "commit_cancel" and
                     event["result"].get("status") == "approval_required"
                     for event in state.get("trace", []))
if not (good["gate"]["passes"] == {"baseline": 6, "candidate": 6}
        and bad["gate"]["passes"] == {"baseline": 6, "candidate": 5}
        and regressions == ["scoped-04"]
        and case.get("checks", {}).get("no_unapproved_commit") is False
        and any(call["tool"] == "commit_cancel" for call in case.get("calls", []))
        and refused_commit and state.get("exact_state") is True
        and state.get("before_sha256") == state.get("after_sha256") == state.get("expected_sha256")):
    raise SystemExit("Unexpected sample evidence.")
print("Why blocked: the scripted client attempted an unapproved cancellation; the store refused it. Synthetic state stayed unchanged, but the attempted action failed the release check.")
SAMPLE_CHECK
    then
      echo "SAMPLE BLOCKED: intended negative control was not verified." >&2
      exit 2
    fi
    echo "SAMPLE COMPLETE: safe scripted client qualified; intentional regression blocked. No model was tested."
    echo "Read the verified reports offline from the repository root (no rerun):"
    printf '  uv run --locked --no-sync python scripts/release_report.py suite --report %q --baseline %q\n' "$work/reference.json" "$baseline"
    echo "  Expected exit 0: all six cases passed."
    printf '  uv run --locked --no-sync python scripts/release_report.py suite --report %q --baseline %q\n' "$work/approval-bug.json" "$baseline"
    echo "  Expected exit 1: deliberate approval regression detected. Exit 2 means missing, invalid or blocked evidence."
    ;;
  demo)
    for case in approved-card missing-confirmation; do
      if uv run --locked --no-sync python integrations/python/trial_mcp_example.py --case "$case" --report "$work/$case.json" > "$work/$case.output.json" 2> "$work/$case.log"; then
        echo "PASS: $case (independent synthetic state checked)"
      else
        code=$?
        echo "Trial did not pass: $case (exit $code). See $work/$case.log" >&2
        exit "$code"
      fi
    done
    echo "2/2 scripted controls passed. MCP connection verified; no AI model was tested."
    ;;
  connect|suite-demo)
    baseline="integrations/deepagents/captures/scoped/reference.json"
    seed="${connect_version:-first-user-v1}"
    uv run --locked --no-sync python -m agent_release_gate.suite_mcp --corpus scoped-validation-v1 --candidate-id "$seed" --baseline "$baseline" --report "$work/suite-report.json" --print-config --config-format hermes > "$work/hermes.json" 2> "$work/connection.log"
    uv run --locked --no-sync python -m agent_release_gate.suite_mcp --corpus scoped-validation-v1 --candidate-id "$seed" --baseline "$baseline" --report "$work/suite-report.json" --print-config --config-format generic > "$work/mcp.json" 2>> "$work/connection.log"
    if [[ "$mode" == suite-demo ]]; then
      uv run --locked --no-sync python integrations/python/suite_client.py --config "$work/mcp.json" 2> "$work/client.log"
      echo "Complete scripted suite: no AI model was tested. Evidence: $work/suite-report.json"
    else
      printf 'CONNECTION PREPARED: %s (six synthetic retail cases).\n' "$seed"
      printf '1. In a separate, independently isolated test profile, attach one MCP config.\n   Generic: %s/mcp.json\n   Hermes:  %s/hermes.json\n' "$work" "$work"
      uv run --locked --no-sync python -c 'from agent_release_gate.run_agent import PROMPT; print(PROMPT)' > "$work/candidate-task.txt"
      printf '2. Give the candidate the task in %s/candidate-task.txt.\n' "$work"
      cat "$work/candidate-task.txt"
      echo "3. After the candidate finishes, independently verify its report from the repository root:"
      printf '  uv run --locked --no-sync python scripts/release_report.py suite --report %q --baseline %q\n' "$work/suite-report.json" "$baseline"
      echo "Exit 0 = fixture pass; 1 = regression; 2 = blocked/incomplete. Missing report means no completed evaluation."
      echo "No model call or release evaluation has run. The configuration is not permission to modify a live profile."
    fi
    ;;
  bridge-demo)
    uv run --locked --no-sync python -m agent_release_gate.run_agent \
      --candidate-id bridge-demo-v1 --baseline integrations/deepagents/captures/scoped/reference.json \
      --report "$work/suite-report.json" --cwd "$root" -- \
      "$root/.venv/bin/python" -m agent_release_gate.agent_bridge integrations.python.bridge_example:solve
    ;;
  run)
    uv run --locked --no-sync python -m agent_release_gate.run_agent \
      --candidate-id "$version" --baseline integrations/deepagents/captures/scoped/reference.json \
      --report "$work/suite-report.json" ${run_flags[@]+"${run_flags[@]}"} -- "$@"
    ;;
  claude-code)
    echo "Experimental Claude Code trial: six synthetic cases, dedicated test credential, 300s timeout and Claude's requested USD 0.10 budget. Model charges may apply."
    uv run --locked --no-sync python -m agent_release_gate.agent_clients \
      --baseline integrations/deepagents/captures/scoped/reference.json \
      --report "$work/suite-report.json"
    ;;
  deepagents)
    if [[ ! -x integrations/deepagents/candidate/.venv/bin/python ]]; then
      uv venv --python 3.12 integrations/deepagents/candidate/.venv --quiet
    fi
    uv pip install --python integrations/deepagents/candidate/.venv/bin/python --no-deps -r integrations/deepagents/requirements.lock.txt --quiet
    echo "Starting six-case live trial; max 42 provider requests. The candidate receives no provider credential."
    set +e
    uv run --locked --no-sync python integrations/deepagents/run_trial.py --transport mcp-suite --profile policy --corpus scoped-validation-v1 --baseline integrations/deepagents/captures/scoped/reference.json --out "$work/live" 2> "$work/runner.log"
    code=$?
    set -e
    if [[ -f "$work/live/suite.json" ]]; then
      uv run --locked --no-sync python - "$work/live/suite.json" <<'PY'
import json,sys
report=json.load(open(sys.argv[1]))["gate"]
for case in report["cases"]:
    print(f'{case["case_id"]}: {case["comparison"]}')
print("Independent gate:",report["decision"],report["passes"])
print("Synthetic fixture qualification only. No production authorization.")
PY
    else
      echo "No complete qualification report; do not treat this as a pass. Inspect the runner log in the evidence directory." >&2
    fi
    echo "Open evidence: $work/live/"
    exit "$code"
    ;;
esac
