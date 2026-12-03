"""Spike: where does a table's header string sit, for tables _table_of does not see at offset 0?

Usage: python find_table.py <model.esa> <progid part> [<progid part> ...]
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from llsm.scia.esa_file import iter_tables, names_in  # noqa: E402

path, parts = sys.argv[1], sys.argv[2:]
for i, chunk in enumerate(iter_tables(Path(path).read_bytes())):
    for part in parts:
        needle = part.encode("utf-16le")
        at = chunk.find(needle)
        if at >= 0:
            first = names_in(chunk[:400])
            print(f"chunk {i} len {len(chunk)} '{part}' at {at}; first string: {first[:1]}")
            print("   around:", ascii(chunk[max(0, at - 120):at + 2 * len(part) + 40].decode("utf-16le", "replace")[:200]))
