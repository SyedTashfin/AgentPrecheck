"""One local command: diagnose a saved OTLP JSON trace and write a private report.

No agent execution, new inference, uploads, credentials or release authorization.
"""

from __future__ import annotations

from pathlib import Path
import os
import sys

from trace_diagnostics import (
    DiagnosticError,
    SafeParser,
    diagnose,
    local_bytes,
    need,
    print_summary,
    report_template,
    write_report,
)
from render_trace_report import render


def main(argv=None):
    parser = SafeParser(description=__doc__)
    parser.add_argument(
        "--trace", type=Path, required=True, help="Local OTLP JSON trace"
    )
    parser.add_argument(
        "--out-dir", type=Path, required=True, help="New output directory"
    )
    parser.add_argument(
        "--format",
        choices=("json", "jsonl"),
        default="json",
        help="Explicit OTLP file format",
    )
    args = parser.parse_args(argv)
    try:
        try:
            report = diagnose(local_bytes(args.trace), format=args.format)
        except (DiagnosticError, OSError) as exc:
            report = report_template()
            report["reason"] = (
                str(exc) if isinstance(exc, DiagnosticError) else "INPUT_UNAVAILABLE"
            )
        # Validate and render before creating any output. No existing directory
        # can be reused; the two generated files are exclusively created.
        html = render(report).encode("utf-8")
        need(
            not str(args.out_dir).startswith(("//", "\\")),
            "REMOTE_PATH_UNSUPPORTED",
        )
        args.out_dir.mkdir(mode=0o700)
        write_report(args.out_dir / "report.json", report)
        fd = os.open(
            args.out_dir / "report.html",
            os.O_CREAT | os.O_EXCL | os.O_WRONLY,
            0o600,
        )
        with os.fdopen(fd, "wb") as stream:
            stream.write(html)
    except (OSError, ValueError, UnicodeError, RecursionError, OverflowError):
        print(
            "BLOCKED: unable to write a complete diagnostic. Use a fresh local output directory.",
            file=sys.stderr,
        )
        return 2
    print_summary(report)
    print("Open report.html in the new output directory; nothing was uploaded.")
    return 0 if report["status"] == "DIAGNOSTIC_ONLY" else 2


if __name__ == "__main__":
    raise SystemExit(main())
