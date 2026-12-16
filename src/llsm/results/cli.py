"""``llsm results-at <model.esa> --x 3 --y 2 --z 0 [--cases ...] [--key "1.35*BG1 + 1.5*BG06-3"] [--combination N]``.

Calculates a copy of the model (linear) with a result class per load case, exports the model's own XML document, and
prints the internal forces per case at the point: only rows SCIA printed there, with their place and distance. A key
(or a Linear combination) is summed as factor x case; an Envelope combination needs its key. The model is only read.
"""
from __future__ import annotations

import argparse
import json
import sys

from ..contents.cli import _text
from ..scia import model_lookup
from .point import PointRequest, results_at_point


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="llsm results-at",
        description="Internal forces per load case at a point of a saved SCIA model, from a linear calculation of a "
                    "copy; a combination key summed there.")
    parser.add_argument("model", help="Saved SCIA model (.esa): a path or a file name under Documents.")
    parser.add_argument("--x", type=float, required=True, help="x of the point in m (a negative value: --x=-1.5).")
    parser.add_argument("--y", type=float, required=True, help="y in m.")
    parser.add_argument("--z", type=float, required=True, help="z in m.")
    parser.add_argument("--cases", nargs="*", default=[], help="Load cases (default: the key's, else every case).")
    parser.add_argument("--key", help='Cases and factors to sum, e.g. "1.35*BG1 + 1.5*BG06-3".')
    parser.add_argument("--combination", help="A Linear combination to sum, or the combination a key belongs to.")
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
    request = PointRequest(args.x, args.y, args.z, tuple(args.cases), args.key, args.combination)
    result = results_at_point(found.path, request, progress=lambda step: print(f"... {step}", file=sys.stderr))
    if args.json:
        json.dump(result, sys.stdout, indent=1, ensure_ascii=False)
        print()
    else:
        print("\n".join(_text(result)))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
