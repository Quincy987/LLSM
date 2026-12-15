"""``llsm move <model.esa> --dz 2``: move a whole saved model by a vector in m, with its supports and loads.

Without ``--write`` it prints the preview (what moves, what follows the nodes, the extent before and after, or why
the model is refused) and writes nothing. With ``--write`` it writes a NEW file next to the model
(``<model>_llsm-NN.esa``) and reads it back, the same as the chat tools ``model_move_preview`` /
``model_move_apply``. SCIA must be closed to write.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ..contents.cli import _text
from ..scia import model_lookup
from .apply import apply_move, preview_move
from .plan import MoveRequest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="llsm move",
        description="Move a whole saved SCIA model by a vector in m, with its supports and loads. Shows the move "
                    "first; --write puts it in a NEW file next to the model and reads it back.")
    parser.add_argument("model", help="Saved SCIA model (.esa): a path or a file name under Documents.")
    parser.add_argument("--dx", type=float, default=0.0, help="Shift in global X, in m.")
    parser.add_argument("--dy", type=float, default=0.0, help="Shift in global Y, in m.")
    parser.add_argument("--dz", type=float, default=0.0, help="Shift in global Z, in m (positive is up).")
    parser.add_argument("--write", action="store_true", help="Write the new file (default: show the move only).")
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
    request = MoveRequest(args.dx, args.dy, args.dz)
    if args.write:
        result = apply_move(found.path, request, out_dir=Path(args.out_dir) if args.out_dir else None,
                            progress=lambda step: print(f"... {step}", file=sys.stderr))
    else:
        result = preview_move(found.path, request)
    if args.json:
        json.dump(result, sys.stdout, indent=1, ensure_ascii=False)
        print()
    else:
        print("\n".join(_text(result)))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
