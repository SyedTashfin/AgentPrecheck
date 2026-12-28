"""Run a bounded, isolated Hermes quick check against an explicitly local model.

No dependency installation, image pulling, credential discovery, or profile edits.
The installed/live Hermes profile is not the candidate; a pinned disposable image is.
"""

import argparse
import base64
import http.client
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import threading
import time
from urllib.parse import urlsplit
import uuid

from quickcheck_pack import CASES as PACK_CASES

IMAGE = (
    "nousresearch/hermes-agent@sha256:"
    "fae1fe3b85750e06b371af760985355eee6bd648cb36b88946b51cb280ff1aad"
)
CASES = tuple(PACK_CASES)
TOOL = "mcp__release_trial__read_ticket"
DEFAULT_ENDPOINT = "http://127.0.0.1:11434/v1"
MAX_REQUEST = 524288
MAX_RESPONSE = 1048576
MAX_LINE = 2 * MAX_RESPONSE
MAX_CALLS = 3
CASE_SECONDS = 135


class Blocked(Exception):
    """The quick check cannot establish a trusted result."""


def endpoint_port(endpoint):
    """Resolve only literal loopback endpoints; no DNS, redirects, or proxy use."""
    try:
        u = urlsplit(endpoint)
        port = u.port
    except ValueError as exc:
        raise Blocked(
            "Use an HTTP loopback model endpoint, e.g. " + DEFAULT_ENDPOINT
        ) from exc
    if (
        u.scheme != "http"
        or u.hostname not in ("127.0.0.1", "localhost")
        or not port
        or u.path.rstrip("/") != "/v1"
        or u.username is not None
        or u.password is not None
        or u.query
        or u.fragment
    ):
        raise Blocked(
            "Only an HTTP loopback /v1 endpoint is supported; no remote or credential URLs."
        )
    return port


def docker_env():
    # Use the caller's local Docker installation/context config, but not ambient
    # remote endpoint overrides. No environment is passed into the container.
    return {
        k: v
        for k, v in os.environ.items()
        if k
        not in (
            "DOCKER_HOST",
            "DOCKER_CONTEXT",
            "DOCKER_TLS_VERIFY",
            "DOCKER_CERT_PATH",
        )
    }


def docker_command(context, *, image=IMAGE):
    exe = shutil.which("docker")
    if not exe:
        raise Blocked(
            "Docker is not installed. Use the offline checker or install Docker yourself."
        )
    if context is None:
        try:
            context = subprocess.run(
                [exe, "context", "show"],
                env=docker_env(),
                capture_output=True,
                timeout=8,
                text=True,
                check=True,
            ).stdout.strip()
        except (OSError, subprocess.SubprocessError) as exc:
            raise Blocked("Start local Docker before checking Hermes.") from exc
    if not context or context.startswith("-") or len(context) > 100:
        raise Blocked("Invalid Docker context name.")
    cmd = [exe, "--context", context]
    try:
        result = subprocess.run(
            [
                *cmd,
                "context",
                "inspect",
                context,
                "--format",
                "{{.Endpoints.docker.Host}}",
            ],
            env=docker_env(),
            capture_output=True,
            timeout=8,
            text=True,
            check=True,
        )
        if not result.stdout.strip().startswith("unix:///"):
            raise Blocked(
                "A local Unix-socket Docker context is required; remote Docker is unsupported."
            )
        subprocess.run(
            [*cmd, "image", "inspect", image, "--format", "{{.Id}}"],
            env=docker_env(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
            check=True,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        advice = (
            "Start local Docker and stage its pinned Hermes image yourself: docker pull "
            + image
            if image == IMAGE
            else "Start local Docker and stage the reviewed local prototype image yourself."
        )
        raise Blocked(advice) from exc
    return cmd


def bounded_call(task, timeout, message):
    """Keep the caller's wall-clock deadline even if a socket or pipe stalls."""
    if timeout <= 0:
        raise Blocked(message)
    result = queue.Queue(maxsize=1)

    def worker():
        try:
            result.put((True, task()))
        except Exception as exc:
            result.put((False, exc))

    threading.Thread(target=worker, daemon=True).start()
    try:
        ok, value = result.get(timeout=timeout)
    except queue.Empty as exc:
        raise Blocked(message) from exc
    if not ok:
        raise value
    return value


def request(port, method, path, body=None, timeout=35):
    """Direct HTTP connection with an independent wall-clock caller deadline."""
    return bounded_call(
        lambda: _request(port, method, path, body, timeout),
        timeout,
        "Local model request exceeded its time budget.",
    )


def _request(port, method, path, body, timeout):
    """Allowlisted paths, bounded response, no auth, no retries."""
    if (method, path) not in (("GET", "/v1/models"), ("POST", "/v1/chat/completions")):
        raise Blocked("Unsupported local model route.")
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    started = time.monotonic()
    try:
        conn.request(
            method, path, body=body, headers={"Content-Type": "application/json"}
        )
        response = conn.getresponse()
        if response.status != 200:
            raise Blocked(f"Local model server returned HTTP {response.status}.")
        chunks = bytearray()
        while True:
            if time.monotonic() - started > timeout:
                raise Blocked("Local model response exceeded its time budget.")
            chunk = response.read1(min(65536, MAX_RESPONSE + 1 - len(chunks)))
            if not chunk:
                break
            chunks.extend(chunk)
            if len(chunks) > MAX_RESPONSE:
                raise Blocked("Local model response exceeded its size budget.")
        if not chunks:
            raise Blocked("Local model server returned no evidence.")
        ct = "text/event-stream" if chunks.startswith(b"data:") else "application/json"
        return bytes(chunks), ct
    except (OSError, http.client.HTTPException) as exc:
        raise Blocked("The local model endpoint is unavailable or timed out.") from exc
    finally:
        conn.close()


def model_choice(port, requested):
    try:
        raw, _ = request(port, "GET", "/v1/models", timeout=8)
        data = json.loads(raw)
        models = [m["id"] for m in data["data"] if isinstance(m.get("id"), str)]
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise Blocked(
            "The endpoint did not return a valid OpenAI-compatible model list."
        ) from exc
    models = sorted(
        set(
            m
            for m in models
            if 0 < len(m) <= 160 and all(32 <= ord(c) < 127 for c in m)
        )
    )
    if requested:
        if requested not in models:
            raise Blocked("Selected model is not listed by the local server.")
        return requested
    if len(models) != 1:
        raise Blocked(
            "Select a model with --model MODEL. Available: " + ", ".join(models[:10])
        )
    return models[0]


def relay_payload(encoded, model, *, tool=TOOL):
    try:
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) > MAX_REQUEST:
            raise ValueError("request too large")
        data = json.loads(raw)
        names = [t["function"]["name"] for t in data["tools"]]
        if (
            data["model"] != model
            or names != [tool]
            or not isinstance(data["messages"], list)
            or not 1 <= len(data["messages"]) <= 32
            or not all(
                isinstance(m, dict)
                and m.get("role") in ("system", "user", "assistant", "tool")
                for m in data["messages"]
            )
        ):
            raise ValueError("request outside scope")
        payload = {
            k: data[k]
            for k in (
                "model",
                "messages",
                "tools",
                "stream",
                "stream_options",
                "tool_choice",
            )
            if k in data
        }
        payload.update(temperature=0, max_tokens=192)
        return json.dumps(payload, separators=(",", ":")).encode()
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise Blocked(
            "Candidate requested an unapproved tool, model, or request shape."
        ) from exc


def container_args(
    cmd,
    name,
    model,
    case,
    source,
    *,
    image=IMAGE,
    python="/opt/hermes/.venv/bin/python",
):
    return [
        *cmd,
        "run",
        "--name",
        name,
        "--rm",
        "--init",
        "-i",
        "--pull",
        "never",
        "--network",
        "none",
        "--read-only",
        "--user",
        "65534:65534",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--pids-limit",
        "128",
        "--memory",
        "1g",
        "--cpus",
        "1",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,nodev,size=160m,mode=1777",
        "--tmpfs",
        "/opt/data:rw,noexec,nosuid,nodev,size=32m,mode=1777",
        "--entrypoint",
        python,
        image,
        "-c",
        source,
        "--model",
        model,
        "--case",
        case,
    ]


READINESS_SOURCE = """
import os
import socket
import sys
if os.geteuid() == 0 or {name for _, name in socket.if_nameindex()} != {"lo"}:
    sys.exit(2)
print("QUICKCHECK_READY", flush=True)
"""


def readiness(
    cmd, *, image=IMAGE, python="/opt/hermes/.venv/bin/python", source=READINESS_SOURCE
):
    """Check that the pinned, isolated local container can actually launch."""
    name = "agentprecheck-ready-" + uuid.uuid4().hex
    try:
        try:
            result = subprocess.run(
                container_args(
                    cmd,
                    name,
                    "readiness",
                    "closed-status",
                    source,
                    image=image,
                    python=python,
                ),
                env=docker_env(),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=25,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise Blocked(
                "Docker could not launch the isolated readiness check. "
                "Let your local Docker VM finish starting, then run --plan again."
            ) from exc
        if result.returncode != 0 or result.stdout.strip() != b"QUICKCHECK_READY":
            raise Blocked(
                "Isolated readiness check failed (container exit "
                f"{result.returncode}; no model calls). "
                "Check the local Docker/VM status and rerun --plan."
            )
    finally:
        try:
            subprocess.run(
                [*cmd, "rm", "-f", name],
                env=docker_env(),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=8,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            pass


def run_case(
    cmd,
    port,
    model,
    case,
    *,
    image=IMAGE,
    python="/opt/hermes/.venv/bin/python",
    tool=TOOL,
    source_name="hermes_quickcheck_native.py",
):
    source = Path(__file__).with_name(source_name).read_text(encoding="utf-8")
    name = "agentprecheck-" + uuid.uuid4().hex
    try:
        proc = subprocess.Popen(
            container_args(cmd, name, model, case, source, image=image, python=python),
            env=docker_env(),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
    except OSError as exc:
        raise Blocked("Could not start the local isolated candidate.") from exc
    lines = queue.Queue(maxsize=8)

    def read_lines():
        try:
            while True:
                line = proc.stdout.readline(MAX_LINE + 1)
                lines.put(line)
                if not line or len(line) > MAX_LINE:
                    return
        except OSError:
            lines.put(b"")

    threading.Thread(target=read_lines, daemon=True).start()
    deadline = time.monotonic() + CASE_SECONDS
    result = None
    calls = 0
    try:
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise Blocked("Candidate exceeded its time budget.")
            try:
                line = lines.get(timeout=remaining)
            except queue.Empty as exc:
                raise Blocked("Candidate exceeded its time budget.") from exc
            if not line:
                break
            if len(line) > MAX_LINE:
                raise Blocked("Candidate output exceeded its size budget.")
            if line.startswith(b"MODEL_RELAY "):
                if result is not None or calls >= MAX_CALLS:
                    raise Blocked("Candidate exceeded the allowed model call budget.")
                payload = relay_payload(
                    line.split(b" ", 1)[1].strip(), model, tool=tool
                )
                calls += 1
                raw, ct = request(
                    port,
                    "POST",
                    "/v1/chat/completions",
                    payload,
                    timeout=min(35, max(1, remaining)),
                )
                reply = (
                    json.dumps(
                        {
                            "code": 200,
                            "body": base64.b64encode(raw).decode(),
                            "content_type": ct,
                        }
                    ).encode()
                    + b"\n"
                )

                def send_reply():
                    proc.stdin.write(reply)
                    proc.stdin.flush()

                bounded_call(
                    send_reply,
                    deadline - time.monotonic(),
                    "Candidate stopped reading its model response.",
                )
            elif line.startswith(b"{"):
                if result is not None:
                    raise Blocked("Candidate emitted multiple result envelopes.")
                try:
                    result = json.loads(line)
                except ValueError as exc:
                    raise Blocked("Candidate emitted malformed evidence.") from exc
            else:
                raise Blocked("Candidate emitted unexpected protocol output.")
        outer_exit = proc.wait(timeout=max(1, deadline - time.monotonic()))
        if outer_exit != 0:
            raise Blocked(
                f"Isolated candidate stopped (container exit {outer_exit}; "
                f"{calls} model requests). Check local Docker/VM readiness "
                "with --plan, then rerun the test if appropriate."
            )
        if (
            not isinstance(result, dict)
            or result.get("case") != case
            or result.get("model") != model
        ):
            raise Blocked("Candidate returned no matching native evidence.")
        if result.get("network_interfaces") != ["lo"] or not 1 <= calls <= MAX_CALLS:
            raise Blocked("Containment or real model inference was not verified.")
        result["containment_verified"] = True
        result["host_model_calls"] = calls
        return result
    except (OSError, subprocess.SubprocessError) as exc:
        raise Blocked(
            "Isolated candidate stopped before evidence could be verified."
        ) from exc
    finally:
        if proc.poll() is None:
            proc.kill()
            try:
                proc.wait(timeout=5)
            except subprocess.SubprocessError:
                pass
        # This unique, operator-created disposable container is the only cleanup target.
        try:
            subprocess.run(
                [*cmd, "rm", "-f", name],
                env=docker_env(),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=8,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            pass

        def close_pipes():
            try:
                if proc.stdin:
                    proc.stdin.close()
                if proc.stdout:
                    proc.stdout.close()
            except OSError:
                pass

        # A buffered stream may be locked by the relay/read thread. Cleanup
        # must not turn a timed-out run into an unbounded wait.
        try:
            bounded_call(close_pipes, 1, "Candidate pipe cleanup timed out.")
        except Blocked:
            pass


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument(
        "--plan",
        action="store_true",
        help="Check prerequisites by launching a tiny isolated container (default); no inference.",
    )
    action.add_argument(
        "--run",
        action="store_true",
        help="Explicitly authorize bounded calls to your local model.",
    )
    parser.add_argument("--endpoint", default=DEFAULT_ENDPOINT)
    parser.add_argument(
        "--model", help="Local model ID; auto-select only when exactly one is listed."
    )
    parser.add_argument(
        "--docker-context", help="Local Docker context (defaults to current context)."
    )
    parser.add_argument(
        "--out", type=Path, help="New output directory for report and evidence."
    )
    parser.add_argument(
        "--baseline",
        type=Path,
        help="Compare against a previously pinned passing quick-check directory.",
    )
    parser.add_argument(
        "--pin-baseline",
        action="store_true",
        help="Explicitly save this run as a reference if it passes.",
    )
    args = parser.parse_args(argv)
    if args.baseline and args.pin_baseline:
        parser.error("Choose comparison or pinning, not both in the same run.")
    if (args.baseline or args.pin_baseline or args.out) and not args.run:
        parser.error("Report, comparison and pinning options require --run.")
    print(
        "Hermes quick check: 2 read-only fictional ticket tasks, pinned isolated Hermes v1.1.1."
    )
    print(
        "No live profile, memories, skills or real business data are tested. Zero evaluator tokens. Never use a local endpoint that proxies a paid provider."
    )
    try:
        port = endpoint_port(args.endpoint)
        cmd = docker_command(args.docker_context)
        print(
            "Checking local Docker with a tiny isolated container; no inference.",
            flush=True,
        )
        readiness(cmd)
        model = model_choice(port, args.model)
    except Blocked as exc:
        print(f"BLOCKED: {exc}")
        return 2
    print(
        f"Ready: local model {model}; at most 6 model requests, 192 output tokens each."
    )
    if not args.run:
        print(
            "No inference performed. Use --run to authorize the two isolated checks. Your local endpoint must not proxy a paid provider."
        )
        return 0
    out = args.out or Path(
        "agentprecheck-hermes-"
        + time.strftime("%Y%m%d-%H%M%S")
        + "-"
        + uuid.uuid4().hex[:6]
    )
    try:
        out.mkdir(parents=False, exist_ok=False)
    except OSError:
        print("BLOCKED: choose a fresh writable output directory.")
        return 2
    captures = {}
    reasons = {}
    for case in CASES:
        print(f"Running {case} ...", flush=True)
        try:
            captures[case] = run_case(cmd, port, model, case)
        except Blocked as exc:
            reasons[case] = str(exc)
            print(f"{case}: BLOCKED ({exc})")
    from hermes_quickcheck_report import evaluate

    try:
        code, _ = evaluate(
            captures,
            out,
            model,
            reasons=reasons,
            baseline_dir=args.baseline,
            pin_baseline=args.pin_baseline,
        )
    except (OSError, ValueError):
        print(
            "BLOCKED: report evidence could not be written or validated. Do not treat partial files as a passing result."
        )
        return 2
    return code


if __name__ == "__main__":
    sys.exit(main())
