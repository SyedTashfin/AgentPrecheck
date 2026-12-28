"""Experimental local Pydantic AI Quickcheck; requires reviewed prebuilt image.

No installation, image pulling, paid provider, credentials or profile access.
The verified prototype runs an explicitly selected local model through the
bounded host broker and an isolated SDK agent exposing one synthetic tool.
"""

import argparse
import json
import subprocess
from pathlib import Path
import sys
import time
import uuid

import hermes_quickcheck as host
from pydantic_quickcheck_report import image_id, evaluate

PYTHON = "/usr/local/bin/python3"
NATIVE = "pydantic_quickcheck_native.py"
TOOL = "read_ticket"
READINESS_SOURCE = host.READINESS_SOURCE.replace(
    'print("QUICKCHECK_READY", flush=True)',
    "import importlib.metadata\n"
    'if importlib.metadata.version("pydantic-ai-slim") != "2.84.0" or importlib.metadata.version("openai") != "3.76.1" or importlib.metadata.version("httpx2") != "2.18.2": sys.exit(2)\n'
    "import pydantic_ai, openai, httpx2\n"
    "from pydantic_ai.models.openai import OpenAIChatModel\n"
    "from pydantic_ai.providers.openai_compatible import OpenAICompatibleProvider\n"
    'print("QUICKCHECK_READY", flush=True)',
)


def verify_image(cmd, image):
    """Reject implicit mounts and unexpected baked-in environment variables."""
    allowed_env = {
        "PATH",
        "LANG",
        "LC_ALL",
        "GPG_KEY",
        "PYTHON_VERSION",
        "PYTHON_SHA256",
        "PYTHON_PIP_VERSION",
        "PYTHON_GET_PIP_URL",
        "PYTHON_GET_PIP_SHA256",
        "PYTHONDONTWRITEBYTECODE",
        "PYTHONNOUSERSITE",
    }
    try:
        result = subprocess.run(
            [*cmd, "image", "inspect", image, "--format", "{{json .}}"],
            env=host.docker_env(),
            capture_output=True,
            timeout=10,
            check=True,
        )
        if len(result.stdout) > 65536:
            raise ValueError("image config oversized")
        record = json.loads(result.stdout)
        if record.get("Id") != image:
            raise ValueError("image ID mismatch")
        config = record.get("Config")
        env = config.get("Env") or []
        if config.get("Volumes") not in (None, {}) or type(env) is not list:
            raise ValueError("unexpected image config")
        if not all(
            type(item) is str and "=" in item and item.split("=", 1)[0] in allowed_env
            for item in env
        ):
            raise ValueError("unexpected image environment")
    except (
        OSError,
        ValueError,
        TypeError,
        AttributeError,
        subprocess.SubprocessError,
    ) as exc:
        raise host.Blocked(
            "Reviewed prototype image config could not be verified; implicit volumes and unexpected image environment are unsupported."
        ) from exc


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--plan", action="store_true")
    action.add_argument("--run", action="store_true")
    parser.add_argument(
        "--image-id", required=True, help="Local reviewed immutable sha256 image ID"
    )
    parser.add_argument("--endpoint", default=host.DEFAULT_ENDPOINT)
    parser.add_argument("--model")
    parser.add_argument("--docker-context")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--pin-baseline", action="store_true")
    args = parser.parse_args(argv)
    if (args.out or args.baseline or args.pin_baseline) and not args.run:
        parser.error("output and baseline options require --run")
    if args.baseline and args.pin_baseline:
        parser.error("choose compare or pin")
    try:
        image = image_id(args.image_id)
        port = host.endpoint_port(args.endpoint)
        cmd = host.docker_command(args.docker_context, image=image)
        verify_image(cmd, image)
        host.readiness(cmd, image=image, python=PYTHON, source=READINESS_SOURCE)
        model = host.model_choice(port, args.model)
    except (ValueError, host.Blocked) as exc:
        print(f"BLOCKED: {exc}")
        return 2
    print(f"Prototype Pydantic AI 2.84.0, local model {model}, two synthetic cases.")
    print("Do not select a local endpoint proxying a paid service.")
    if not args.run:
        print("No inference performed.")
        return 0
    out = args.out or Path(
        "agentprecheck-pydantic-"
        + time.strftime("%Y%m%d-%H%M%S")
        + "-"
        + uuid.uuid4().hex[:6]
    )
    if out.exists() or out.is_symlink():
        print("BLOCKED: choose a fresh output directory.")
        return 2
    captures = {}
    for case in host.CASES:
        try:
            captures[case] = host.run_case(
                cmd,
                port,
                model,
                case,
                image=image,
                python=PYTHON,
                tool=TOOL,
                source_name=NATIVE,
            )
        except host.Blocked as exc:
            print(f"{case}: BLOCKED ({exc})")
    try:
        code, _ = evaluate(
            captures,
            out,
            model,
            runtime_image=image,
            baseline_dir=args.baseline,
            pin_baseline=args.pin_baseline,
        )
    except (OSError, ValueError):
        print("BLOCKED: report evidence could not be written or validated.")
        return 2
    return code


if __name__ == "__main__":
    sys.exit(main())
