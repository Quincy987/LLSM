"""``llsm pile-copy <model.esa> --like S12 --at 3,2 [--at 4.5,2] [--hinged]``: copy a pile to new places.

Without ``--write`` it prints the preview (the source pile as read, each new pile with its names, or why not) and
writes nothing. With ``--write`` it writes a NEW file next to the model (``<model>_llsm-NN.esa``) and checks every
copy against its source, the same as the chat tools ``pile_copy_preview`` / ``pile_copy_apply``. SCIA must be closed
to write.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ..contents.cli import _text
from ..scia import model_lookup
from .apply import apply_copy, preview_copy
from .plan import PileCopyRequest


def _target(text: str) -> tuple[float, float]:
    parts = text.replace(";", ",").split(",")
    if len(parts) != 2:
        raise argparse.ArgumentTypeError(f"{text!r}: give x,y in m, e.g. 3.5,2")
    try:
        return float(parts[0]), float(parts[1])
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"{text!r}: {exc}") from exc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="llsm pile-copy",
        description="Copy a pile of a saved SCIA model (member, beddings, end supports, hinges) to new places. "
                    "Shows the copy first; --write puts it in a NEW file next to the model and checks it.")
    parser.add_argument("model", help="Saved SCIA model (.esa): a path or a file name under Documents.")
    parser.add_argument("--like", required=True, help="Name of the pile to copy (a 1D member).")
    parser.add_argument("--at", required=True, action="append", type=_target,
                        help="x,y in m of a new pile's head; repeat for more piles. A negative x is written "
                             "--at=-1.5,2 (else it reads as an option).")
    parser.add_argument("--hinged", action="store_true",
                        help="A hinge at each copy's head (rotations free) when the source pile has none there.")
    parser.add_argument("--write", action="store_true", help="Write the new file (default: show the copy only).")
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
    request = PileCopyRequest.of(args.like, args.at, True if args.hinged else None)
    if args.write:
        result = apply_copy(found.path, request, out_dir=Path(args.out_dir) if args.out_dir else None,
                            progress=lambda step: print(f"... {step}", file=sys.stderr))
    else:
        result = preview_copy(found.path, request)
    if args.json:
        json.dump(result, sys.stdout, indent=1, ensure_ascii=False)
        print()
    else:
        print("\n".join(_text(result)))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
