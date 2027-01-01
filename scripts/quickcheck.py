"""Choose an explicit Quickcheck runtime adapter; no discovery or inference by default."""

import argparse
import sys
from pathlib import Path


def validate_baseline(adapter, argv):
    """Validate a pinned reference without entering either runtime runner."""
    parser = argparse.ArgumentParser(
        description=validate_baseline.__doc__, allow_abbrev=False
    )
    parser.add_argument(
        "--validate-baseline",
        type=Path,
        metavar="PATH",
        required=True,
        help="Directory of a previously pinned passing Quickcheck reference.",
    )
    if adapter == "pydantic":
        parser.add_argument(
            "--image-id", required=True, help="Reviewed immutable sha256 image ID"
        )
    args = parser.parse_args(argv)
    # Keep even import-time bytecode caches out of this read-only operation.
    # The dispatcher is not part of either adapter's reviewed profile digest;
    # old, still-compatible pinned references therefore remain valid.
    prior_dont_write_bytecode = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        from hermes_quickcheck_report import preflight_baseline

        if adapter == "hermes":
            from hermes_quickcheck_report import profile

            current_profile = profile()
        else:
            from pydantic_quickcheck_report import image_id, profile

            current_profile = profile(image_id(args.image_id))
        preflight_baseline(args.validate_baseline, current_profile)
    except (OSError, ValueError, TypeError, RecursionError, OverflowError):
        print(
            "BLOCKED: baseline missing, invalid or incompatible. "
            "Choose a passing reference pinned with the current Quickcheck profile "
            "and, for Pydantic AI, its reviewed immutable image ID."
        )
        return 2
    finally:
        sys.dont_write_bytecode = prior_dont_write_bytecode

    print(
        "Baseline validated against the current reviewed Quickcheck profile. "
        "No agent was run or qualified; runtime readiness is unverified."
    )
    return 0


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(
        description=__doc__, add_help=False, allow_abbrev=False
    )
    parser.add_argument("--adapter", choices=("hermes", "pydantic"), required=True)
    if not args or args in (["--help"], ["-h"]):
        parser.print_help()
        print(
            "Hermes: built-in pinned image. Pydantic: experimental reviewed local image."
        )
        print(
            "Select an adapter and use --help for its options. Plan performs no inference."
        )
        print(
            "Use --adapter ADAPTER --validate-baseline PATH for offline validation "
            "(Pydantic also requires --image-id)."
        )
        return 0
    selected, remaining = parser.parse_known_args(args)
    if any(arg.split("=", 1)[0] == "--validate-baseline" for arg in remaining):
        return validate_baseline(selected.adapter, remaining)
    if selected.adapter == "hermes":
        from hermes_quickcheck import main as run
    else:
        from pydantic_quickcheck import main as run
    return run(remaining)


if __name__ == "__main__":
    sys.exit(main())
