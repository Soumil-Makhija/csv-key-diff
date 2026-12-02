"""Command line interface; input values are hidden unless explicitly requested."""

import argparse
import json
import sys

from . import __version__
from .core import InputError, compare, load_snapshot


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Compare CSV exports by key. Exit 0: equal, 1: drift, 2: input error.",
    )
    parser.add_argument("before", help="baseline UTF-8 CSV file")
    parser.add_argument("after", help="current UTF-8 CSV file")
    parser.add_argument("--key", action="append", required=True, metavar="COLUMN",
                        help="row identity column; repeat for a composite key")
    parser.add_argument("--ignore", action="append", default=[], metavar="COLUMN",
                        help="exclude this non-key column; repeatable")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--show-values", action="store_true",
                        help="include changed cell/row values (may reveal sensitive data)")
    parser.add_argument("--version", action="version", version=__version__)
    args = parser.parse_args(argv)
    try:
        changes = compare(load_snapshot(args.before), load_snapshot(args.after),
                          keys=args.key, ignore=args.ignore, show_values=args.show_values)
    except InputError as error:
        print(f"csv-key-diff: {error}", file=sys.stderr)
        return 2
    if args.format == "json":
        print(json.dumps({
            "schema_version": 1, "equal": not changes, "change_count": len(changes),
            "changes": [change.to_dict() for change in changes],
        }, indent=2, ensure_ascii=True))
    elif not changes:
        print("No CSV drift.")
    else:
        for change in changes:
            print(f"{change.kind} column={json.dumps(change.column, ensure_ascii=True)} "
                  f"before_record={json.dumps(change.before_record)} "
                  f"after_record={json.dumps(change.after_record)}")
            if args.show_values:
                for side in ("before", "after"):
                    value = getattr(change, side)
                    if value is not None:
                        print(f"  {side}: {json.dumps(value, ensure_ascii=True, sort_keys=True)}")
        print(f"{len(changes)} change(s).")
    return int(bool(changes))
