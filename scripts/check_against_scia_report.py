"""Check what LLSM reads from a saved SCIA model against the engineering report SCIA printed of it.

  python scripts/check_against_scia_report.py --model brug.esa --report "SCIA Engineering report.pdf"
  python scripts/check_against_scia_report.py --model brug.esa --report rapport.pdf --part combinations --json out.json

The report is the PDF SCIA prints of the model (its input chapters: members, supports, hinges, load cases,
groups, combinations, result classes and loads). Nothing is written and SCIA is not needed. Per table it says how
many rows each side has, how many pair up and are equal, every difference, what only one side has, and what one
side does not say at all. Exit code 0 when every asked table was compared and agrees; 1 when a table differs or
could not be compared (not found in the report, a column missing, or nothing compared); 2 on a usage problem
(an unknown part, a model that is not a saved SCIA model, a report that is not a PDF, PyMuPDF missing).

Needs PyMuPDF (pip install pymupdf, or pip install -e .[verify]). docs/verify/model-contents.md, "Against SCIA
itself".
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from llsm.scia.esa_file import EsaFormatError  # noqa: E402
from llsm.verify.against_report import PARTS, check_against_report, render  # noqa: E402
from llsm.verify.scia_report_pdf import INSTALL_HINT  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--model", required=True, type=Path, help="the saved model (.esa); read only")
    ap.add_argument("--report", required=True, type=Path, help="the PDF SCIA printed of that model")
    ap.add_argument("--part", action="append", default=[],
                    help=f"only these tables (repeat, or comma separated): {', '.join(PARTS)}; default all")
    ap.add_argument("--json", type=Path, help="write every finding (all rows, not only the first ones) here")
    ap.add_argument("--limit", type=int, default=20, help="rows per list in the text output (default 20)")
    args = ap.parse_args(argv)
    parts = [p.strip() for chunk in args.part for p in chunk.split(",") if p.strip()] or None
    for path in (args.model, args.report):
        if not path.is_file():
            print(f"not found: {path}", file=sys.stderr)
            return 2
    try:
        result = check_against_report(args.model, args.report, parts)
    except ImportError as exc:  # PyMuPDF missing: the message says how to install it
        print(exc if INSTALL_HINT in str(exc) else f"{exc}; {INSTALL_HINT}", file=sys.stderr)
        return 2
    except (ValueError, EsaFormatError) as exc:  # an unknown part, a PDF that does not open, not a saved model
        print(exc, file=sys.stderr)
        return 2
    print(render(result, args.limit))
    if args.json:
        args.json.write_text(json.dumps(result.to_json(), indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"\nAll findings: {args.json}")
    return 0 if result.passed else 1


if __name__ == "__main__":
    sys.exit(main())
