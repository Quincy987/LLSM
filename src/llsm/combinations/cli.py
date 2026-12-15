"""``llsm combinations <model.esa> --cases ... --factor ...``: change factors in the engineer's combinations.

Without ``--write`` it prints the preview (per combination every factor old -> new) and writes nothing. With
``--write`` it writes a NEW file next to the model (``<model>_llsm-NN.esa``) and reads it back, the same as the
chat tools ``combination_factors_preview`` / ``combination_factors_apply``. SCIA must be closed to write.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ..contents.cli import _text
from ..scia import model_lookup
from .apply import apply_factors, preview_factors
from .plan import FactorRequest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="llsm combinations",
        description="Change the factor of load cases in the combinations of a saved SCIA model. Shows the change "
                    "first; --write puts it in a NEW file next to the model and reads it back.")
    parser.add_argument("model", help="Saved SCIA model (.esa): a path or a file name under Documents.")
    parser.add_argument("--cases", required=True, help="Load cases: names, globs or a range 'A..B' / 'A t/m B'.")
    parser.add_argument("--factor", required=True, type=float, help="The new factor of each of these cases.")
    parser.add_argument("--name", help="Part of the combinations' names, or a glob such as 'BGT-freq*'.")
    parser.add_argument("--kind", help="ULS/UGT, SLS/BGT, linear, envelope, or a SCIA type name.")
    parser.add_argument("--write", action="store_true", help="Write the new file (default: show the change only).")
    parser.add_argument("--out-dir", help="Folder for the new file (default: next to the model).")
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
    request = FactorRequest(cases=args.cases, factor=args.factor, name=args.name, kind=args.kind)
    if args.write:
        result = apply_factors(found.path, request, out_dir=Path(args.out_dir) if args.out_dir else None,
                               progress=lambda step: print(f"... {step}", file=sys.stderr))
    else:
        result = preview_factors(found.path, request)
    if args.json:
        json.dump(result, sys.stdout, indent=1, ensure_ascii=False)
        print()
    else:
        print("\n".join(_text(result)))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
