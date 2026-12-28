"""Choose an explicit Quickcheck runtime adapter; no discovery or inference by default."""

import argparse
import sys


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
        return 0
    selected, remaining = parser.parse_known_args(args)
    if selected.adapter == "hermes":
        from hermes_quickcheck import main as run
    else:
        from pydantic_quickcheck import main as run
    return run(remaining)


if __name__ == "__main__":
    sys.exit(main())
