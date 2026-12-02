"""``llsm contents <model.esa>``: what is in a saved SCIA model, without a chat and without SCIA.

Same answers as the chat tool ``model_contents``; ``--json`` prints them as they are, otherwise as text.
"""
from __future__ import annotations

import argparse
import json
import sys

from ..scia import model_lookup
from . import overview


def _text(value, indent: int = 0) -> list[str]:
    pad = "  " * indent
    if isinstance(value, dict):
        lines = []
        for key, item in value.items():
            if isinstance(item, (dict, list)) and item:
                lines.append(f"{pad}{key}:")
                lines.extend(_text(item, indent + 1))
            else:
                lines.append(f"{pad}{key}: {item}")
        return lines
    if isinstance(value, list):
        lines = []
        for item in value:
            if isinstance(item, dict):
                parts = [f"{k}={v}" for k, v in item.items() if not isinstance(v, (dict, list))]
                nested = {k: v for k, v in item.items() if isinstance(v, (dict, list))}
                lines.append(f"{pad}- " + ", ".join(parts))
                for key, sub in nested.items():
                    if isinstance(sub, dict) and all(not isinstance(v, (dict, list)) for v in sub.values()):
                        lines.append(f"{pad}    {key}: " + ", ".join(f"{k} {v}" for k, v in sub.items()))
                    else:
                        lines.append(f"{pad}    {key}: {sub}")
            else:
                lines.append(f"{pad}- {item}")
        return lines
    return [f"{pad}{value}"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="llsm contents",
        description="What is in a saved SCIA model: combinations, result classes, supports, loads. Reads the "
                    "file only; SCIA is not needed and nothing is written.")
    parser.add_argument("model", help="Saved SCIA model (.esa): a path or a file name under Documents.")
    parser.add_argument("--part", default="overview", choices=overview.PARTS)
    parser.add_argument("--name", help="Part of a name, or a glob, of the combinations, classes or supports.")
    parser.add_argument("--kind", help="Combination kind: ULS/UGT, SLS/BGT, linear, envelope, or a SCIA type name.")
    parser.add_argument("--cases", help="Load cases: names, globs or a range 'A..B', comma-separated.")
    parser.add_argument("--include-generated", action="store_true", help="Also the combinations SCIA made itself.")
    parser.add_argument("--json", action="store_true", help="Print the answer as JSON.")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):  # redirected output on Windows is cp1252; names may hold any character
        sys.stdout.reconfigure(errors="replace")

    found = model_lookup.resolve_model(args.model)
    if found.path is None:
        print(f"PROBLEM: {found.problem}")
        for candidate in found.candidates or []:
            print(f"  candidate: {candidate}")
        return 1
    result = overview.model_contents(found.path, args.part, args.name, args.kind, args.cases, args.include_generated)
    if args.json:
        json.dump(result, sys.stdout, indent=1, ensure_ascii=False)
        print()
    else:
        print("\n".join(_text(result)))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
