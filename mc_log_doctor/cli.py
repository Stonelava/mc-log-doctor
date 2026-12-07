"""Command-line entry point."""

from __future__ import annotations

import argparse
import gzip
import sys
from typing import Iterator, List, Optional

from . import __version__
from .analyzer import analyze
from .report import FORMATS


def _read(path: str) -> Iterator[str]:
    if path == "-":
        yield from sys.stdin
    elif path.endswith(".gz"):
        with gzip.open(path, "rt", encoding="utf-8", errors="replace") as handle:
            yield from handle
    else:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            yield from handle


def _all_lines(paths: List[str]) -> Iterator[str]:
    for path in paths:
        yield from _read(path)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mc-log-doctor",
        description="Summarize a Minecraft server log: plugin errors, lag, and common startup failures.")
    parser.add_argument("logs", nargs="+", metavar="LOG",
                        help="log file(s) to read, in order; .gz is supported; '-' reads stdin")
    parser.add_argument("-f", "--format", choices=sorted(FORMATS), default="text",
                        help="output format (default: text)")
    parser.add_argument("-n", "--top", type=int, default=10,
                        help="show at most this many findings (default: 10)")
    parser.add_argument("--min-repeat", type=int, default=5,
                        help="report a warning as repeated after this many occurrences (default: 5)")
    parser.add_argument("--fail-on-error", action="store_true",
                        help="exit with status 1 if any error-level finding exists")
    parser.add_argument("--version", action="version", version="%(prog)s " + __version__)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        report = analyze(_all_lines(args.logs), min_repeat=args.min_repeat)
    except OSError as exc:
        print("mc-log-doctor: {}".format(exc), file=sys.stderr)
        return 2
    sys.stdout.write(FORMATS[args.format](report, top=args.top))
    return 1 if args.fail_on_error and report.has_errors else 0
