"""Read the input tables of an engineering report that SCIA printed to PDF.

The report is the engineer's own print of a saved model (SCIA's "Engineering report", exported as PDF). It is
used as SCIA's own statement of what is in the model, to check what :mod:`llsm.scia.esa_contents` reads from the
.esa file. Read-only; the PDF is data and nothing in it is executed.

How SCIA draws a table (measured on SCIA 24's Dutch report of bridge N01, docs/verify/model-contents.md): every
header cell is a rectangle filled mid grey, side by side; the body cells below are white rectangles (one per row,
or one per column with thin lines between the rows). The header is repeated on every page a table runs over. A
record with several sub-rows (a load case: name on the first, its kind on the second) prints one label per sub-row
in the header cell ("Omschrijving" over "Spec"); a unit sits under its label as "[kN/m2]". Text that does not fit
wraps inside its cell, so a row is closed by its cell's border, never by a line of text.

So no page numbers or x positions are hard-coded: columns come from the grey header cells, rows from the white
cells and lines of column 0, the section from the numbered heading above the table (a table with no heading above
it on its page continues the previous page's section).

PyMuPDF is an optional dependency (``pip install pymupdf`` or ``pip install -e .[verify]``).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

INSTALL_HINT = "PyMuPDF is needed to read the PDF: pip install pymupdf (or pip install -e .[verify])"

# Section titles per kind of table, in the languages measured. A title is the heading without its number.
# To read a report in another language, add its titles here (and its header labels in against_report.py).
KINDS: dict[str, tuple[str, ...]] = {
    "members": ("Staven",),
    "point_supports": ("Knoopsteunpunten",),
    "hinges": ("Scharnieren",),
    "line_supports": ("Lijnsteunpunten op staven",),
    "line_hinges": ("Scharnieren op 2D-elementranden",),
    "cases": ("Overzicht belastingsgevallen",),
    "groups": ("Belastinggroepen",),
    "combinations": ("Combinaties",),
    "result_classes": ("Resultaatklasses",),
    "plate_loads": ("Vlaklast",),
    "edge_loads": ("Lijnlast op 2D-elementrand",),
    "free_surface_loads": ("Vrije oppervlakte last",),
    "generated_loads": ("Genereer vrije lasten",),
}
# Printed, but LLSM's reader does not read them: listed as such, never compared.
NOT_READ_BY_LLSM: dict[str, tuple[str, ...]] = {
    "nodes": ("Knopen",),
    "plates": ("2D-elementen",),
    "cross_sections": ("Doorsneden",),
    "materials": ("Materialen",),
    "averaging_strips": ("Middelingsstrook",),
    "sections_on_plates": ("Snede op plaat",),
    "case_details": ("Belastingsgevallen - *",),  # one table per case; the overview table holds the same
}

_HEADING = re.compile(r"^(\d+(?:\.\d+)*)\.\s+(\S.*)$")
_UNIT = re.compile(r"^\[[^\]]*\]$")
_NUMBER = re.compile(r"^([-+]?)(\d+)(?:[.,](\d+))?(?:[eE]([-+]?\d+))?$")
_HEADING_MAX_X = 45.0  # headings start at the left margin; table text further right is never a heading


@dataclass(frozen=True)
class Label:
    text: str
    unit: str | None  # the unit printed under the label, without brackets; None when none is printed
    column: int
    sub_row: int  # which sub-row of a record holds this label's value


@dataclass
class Record:
    page: int
    rows: list[list[str]]  # rows[sub_row][column]: the cell's text, wrapped lines joined by a space

    def get(self, label: Label | None) -> str:
        if label is None or label.sub_row >= len(self.rows):
            return ""
        return self.rows[label.sub_row][label.column]


@dataclass
class Section:
    number: str
    title: str
    kind: str | None  # a key of KINDS or NOT_READ_BY_LLSM; None when unknown
    pages: list[int] = field(default_factory=list)
    header: list[list[str]] = field(default_factory=list)  # per column the printed header lines
    labels: list[Label] = field(default_factory=list)
    sub_rows: int = 1
    records: list[Record] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    _pending: list[tuple[int, list[list[str]]]] = field(default_factory=list, repr=False)

    def label(self, *names: str) -> Label | None:
        """The column whose label is one of ``names`` (case and spacing ignored). A printed label may be cut
        short by its cell ("Rich" for "Richting"): a printed label of 3 or more characters that starts a wanted
        name counts too, unless another printed label is that name in full."""
        wanted = [_norm(n) for n in names]
        for lab in self.labels:
            if _norm(lab.text) in wanted:
                return lab
        for lab in self.labels:
            t = _norm(lab.text)
            if len(t) >= 3 and any(w.startswith(t) for w in wanted):
                return lab
        return None


@dataclass
class Report:
    path: Path
    page_count: int
    created: str | None  # the PDF's creation date as written in it (D:YYYYMMDDhhmmss...), if any
    sections: list[Section]

    def of_kind(self, kind: str) -> list[Section]:
        return [s for s in self.sections if s.kind == kind]


@dataclass(frozen=True)
class Number:
    value: float
    tolerance: float  # half the last printed digit


def parse_number(text: str) -> Number | None:
    """A number as SCIA prints it: decimal comma or point, optional exponent ("1,0000e+01")."""
    m = _NUMBER.match(text.strip())
    if not m:
        return None
    sign, whole, frac, exp = m.groups()
    frac = frac or ""
    e = int(exp) if exp else 0
    value = float(f"{sign}{whole}.{frac or '0'}e{e}")
    return Number(value, 0.5 * 10.0 ** (e - len(frac)))


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def kind_of(title: str) -> str | None:
    for table in (KINDS, NOT_READ_BY_LLSM):
        for kind, titles in table.items():
            for t in titles:
                if t.endswith("*") and _norm(title).startswith(_norm(t[:-1])):
                    return kind
                if _norm(title) == _norm(t):
                    return kind
    return None


def _labels(header: list[list[str]]) -> tuple[list[Label], int]:
    """Per column its labels and units; the number of sub-rows is the most labels any column prints. A label too
    long for its cell wraps and counts as two ("'Master'" over "belastingsgeval"); in the tables measured the
    column next to it prints two labels anyway. Where it would not, the rows do not split into records of that
    size and the table is reported as not read in full."""
    labels: list[Label] = []
    depth = 1
    for col, lines in enumerate(header):
        own: list[tuple[str, str | None]] = []
        for line in lines:
            if _UNIT.match(line) and own:
                own[-1] = (own[-1][0], line[1:-1].strip())
            elif not _UNIT.match(line):
                own.append((line, None))
        depth = max(depth, len(own))
        labels.extend(Label(text, unit, col, i) for i, (text, unit) in enumerate(own))
    return labels, depth


def _grey(c, low: float, high: float) -> bool:
    return c is not None and len(c) == 3 and abs(c[0] - c[1]) < 0.01 and abs(c[1] - c[2]) < 0.01 and low <= c[0] <= high


def _cell_lines(words, x0: float, x1: float, y0: float, y1: float) -> list[str]:
    inside = [w for w in words if x0 <= (w[0] + w[2]) / 2 < x1 and y0 <= (w[1] + w[3]) / 2 < y1]
    lines: list[list] = []
    for w in sorted(inside, key=lambda w: (w[1], w[0])):
        if lines and abs(lines[-1][0][1] - w[1]) < 2.0:
            lines[-1].append(w)
        else:
            lines.append([w])
    return [" ".join(x[4] for x in sorted(line, key=lambda w: w[0])) for line in lines]


def _page_tables(page) -> tuple[list[dict], list[tuple[float, str, str]]]:
    """The tables drawn on one page (header cells, rows of cells) and the numbered headings outside them."""
    header_cells, white, rules = [], [], []
    for d in page.get_drawings():
        fill = d.get("fill")
        for item in d["items"]:
            if item[0] == "re":
                r = item[1]
                if _grey(fill, 0.3, 0.7):
                    header_cells.append(r)
                elif _grey(fill, 0.99, 1.0):
                    white.append(r)
            elif item[0] == "l":
                a, b = item[1], item[2]
                if abs(a.y - b.y) < 0.3 and abs(a.x - b.x) > 3:
                    rules.append((min(a.x, b.x), max(a.x, b.x), a.y))
    # A header is a run of grey cells on one band, each starting where the previous ends.
    bands: dict[tuple[int, int], list] = {}
    for r in header_cells:
        bands.setdefault((round(r.y0), round(r.y1)), []).append(r)
    headers = []
    for key in sorted(bands):
        run: list = []
        for r in sorted(bands[key], key=lambda r: r.x0):
            if run and abs(r.x0 - run[-1].x1) > 1.5:
                headers.append(run)
                run = []
            if not run or r.x1 - run[-1].x1 > 0.5:
                run.append(r)
        if run:
            headers.append(run)
    words = page.get_text("words")
    tables = []
    for cells in headers:
        top = max(r.y1 for r in cells)
        c0 = (cells[0].x0, cells[0].x1)
        below = sorted((r for r in white if abs(r.x0 - c0[0]) < 1.5 and abs(r.x1 - c0[1]) < 1.5 and r.y0 >= top - 1.5),
                       key=lambda r: r.y0)
        edges, y = [top], top
        for r in below:
            if r.y0 - y > 2.5:
                break
            if r.y1 - y > 0.5:
                edges.append(r.y1)
                y = r.y1
        bottom = y
        edges += [yy for x0, x1, yy in rules if top + 1 < yy < bottom - 1 and x0 <= c0[0] + 2 and x1 >= c0[1] - 2]
        rows_at = [edges[0]]
        for e in sorted(edges)[1:]:
            if e - rows_at[-1] > 2:
                rows_at.append(e)
        header = [_cell_lines(words, r.x0, r.x1, r.y0, r.y1) for r in cells]
        if not any(header):
            continue
        rows = [[" ".join(_cell_lines(words, r.x0, r.x1, rows_at[k], rows_at[k + 1])) for r in cells]
                for k in range(len(rows_at) - 1)]
        tables.append({"y0": min(r.y0 for r in cells), "y1": bottom, "header": header, "rows": rows})
    headings = []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            text = "".join(s["text"] for s in line["spans"]).strip()
            x0, y0 = line["bbox"][0], line["bbox"][1]
            m = _HEADING.match(text)
            if m and x0 < _HEADING_MAX_X and not any(t["y0"] - 1 <= y0 <= t["y1"] + 1 for t in tables):
                headings.append((y0, m.group(1), m.group(2).strip()))
    return tables, sorted(headings)


def _split_row(previous: list[str], row: list[str]) -> bool:
    """The first row of a page is the rest of the previous page's last row: it has text only where that row has
    text, and none where that row has a number. A row is closed by its number cell, so a real next row (a next
    case with its factor) always has one; a table without number cells never merges."""
    numbers = [i for i, cell in enumerate(previous) if parse_number(cell) is not None]
    if not numbers or any(row[i].strip() for i in numbers):
        return False
    filled = [i for i, cell in enumerate(row) if cell.strip()]
    return bool(filled) and all(previous[i].strip() for i in filled)


def _close(section: Section) -> None:
    """Group the section's rows into records. One sub-row: a record starts where column 0 has text and takes
    the rows below it with an empty column 0 (a combination and its cases). Several sub-rows: every record has
    exactly that many rows, counted from the section's first row. Closing twice changes nothing."""
    if not section._pending:
        return
    rows: list[tuple[int, list[str]]] = []
    for chunk, (page, page_rows) in enumerate(section._pending):
        for i, row in enumerate(page_rows):
            if chunk and i == 0 and section.sub_rows == 1 and rows and _split_row(rows[-1][1], row):
                # SCIA breaks a row over two pages: its wrapped text goes on at the top of the next page.
                rows[-1] = (rows[-1][0], [f"{a} {b}".strip() for a, b in zip(rows[-1][1], row)])
                continue
            rows.append((page, row))
    section._pending = []
    if section.sub_rows == 1:
        for page, row in rows:
            if row[0].strip() or not section.records:
                section.records.append(Record(page, [row]))
            else:
                section.records[-1].rows.append(row)
        if section.records and not section.records[0].rows[0][0].strip():
            section.problems.append("the first row has no text in its first column")
        return
    n = section.sub_rows
    if len(rows) % n:
        section.problems.append(f"{len(rows)} rows do not split into records of {n} sub-rows")
    for i in range(0, len(rows) - len(rows) % n, n):
        section.records.append(Record(rows[i][0], [r for _, r in rows[i:i + n]]))


def read_report(path: Path) -> Report:
    """Every table of the PDF, grouped by the numbered section it is printed under."""
    try:
        import pymupdf
    except ImportError:  # pragma: no cover - depends on the environment
        try:
            import fitz as pymupdf  # older name of the same package
        except ImportError:
            raise ImportError(INSTALL_HINT) from None
    try:
        doc = pymupdf.open(str(path))
    except Exception as exc:  # PyMuPDF's own error types differ per version
        raise ValueError(f"{path}: does not open as a PDF ({exc})") from exc
    if not doc.is_pdf:  # PyMuPDF also opens text and image files
        doc.close()
        raise ValueError(f"{path}: not a PDF")
    sections: list[Section] = []
    current: Section | None = None
    try:
        for index in range(doc.page_count):
            tables, headings = _page_tables(doc[index])
            events = [(t["y0"], 1, t) for t in tables] + [(h[0], 0, h) for h in headings]
            for _, what, item in sorted(events, key=lambda e: (e[0], e[1])):
                if what == 0:
                    current = Section(item[1], item[2], kind_of(item[2]))
                    sections.append(current)
                    continue
                if current is None:
                    current = Section("", "(before the first heading)", None)
                    sections.append(current)
                if not item["rows"]:
                    continue
                labels, depth = _labels(item["header"])
                if not current.header:
                    current.header, current.labels, current.sub_rows = item["header"], labels, depth
                elif [lab.text for lab in labels] != [lab.text for lab in current.labels]:
                    # A second, different table under the same heading: its own section.
                    _close(current)
                    current = Section(current.number, current.title, current.kind)
                    sections.append(current)
                    current.header, current.labels, current.sub_rows = item["header"], labels, depth
                if index + 1 not in current.pages:
                    current.pages.append(index + 1)
                current._pending.append((index + 1, item["rows"]))
        for s in sections:
            _close(s)
        created = (doc.metadata or {}).get("creationDate") or None
        return Report(Path(path), doc.page_count, created, sections)
    finally:
        doc.close()
