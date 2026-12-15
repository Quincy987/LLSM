# Verification — what is in a saved model (combinations, classes, supports, hinges, loads)

Date: 2026-12-02. SCIA Engineer 24.0.3015.64 (fixtures written by its batch tool, ESA_XML); real models
saved by 19.1 and 24.0, read only. Code: `src/llsm/scia/esa_contents.py` (the reader),
`src/llsm/contents/` (answers, CLI), tool `model_contents`. Spikes: `phase0/reader/` (outputs in the
gitignored `phase0/reader/work/`). Plan: the build brief of 2026-12-02 (docs/09 "Proposed order" step 1-2).

## Decision

**Read, on all five real models and all four fixtures.** Combinations (kind, factor per load case, and the
ones SCIA made itself tied to their source), result classes, point supports, hinges, line hinges, line
supports along members, and six load kinds come back from the saved file, no SCIA needed. Every value the
fixtures were written with reads back exactly. What is not measured is said by name, never guessed: point
moments, free line loads with more than two points, positions along an edge given absolute or from the end,
the contents of nonlinear combinations, and the loads SCIA generates itself.

## How a table is read

Every table block opens with a header string `^$<n> {<class guid>} <progid>` (up to 82 characters: the
point support table's is longer than the 80 the older reader's string scan allows, so it never saw it).
After it come the table's own object and then one object per record, back to back, each starting with

```
[u32 size][00 80][u32 1][u32 own id][7B 06 00 00 00][u32 n][n UTF-16 characters of XML] ... [name] [body]
```

The size gives the next object exactly, so a record cannot be confused with a sub-object that looks like
one (a result class holds sub-objects named "UGT Combinatie", "Belastingsgeval" ...). The **own id** is what
other records refer to. Offsets in a body are from the end of the record's name.

**Own ids, not order.** A table's head also lists the ids of its records, but not in record order: on the
LBG kademuur model the combination list is sorted by name (BGT1, BGT2, BGT3, UGT...) and the load case list
put BG7 = 16, BG6 Perm = 17, BG6 Var = 21 in another order than the records. Taking ids by position gave
BG6 Perm a factor 0.43 in UGT6.10a1 and BG6 Var 1.3; by own id it is the other way round (permanent 1.3,
variable 0.43), which is what the kademuren app writes. The reader uses the own id in each record only.

## Ground truth: files written with known values

| Fixture (`phase0/reader/`) | What it wrote into a copy of the demo deck | Read back |
|---|---|---|
| `kinds_fixture.py` | 12 combinations, one of each SCIA type 0..11, factors 1.35 + t/100, 0.5 + t/1000, 0.25 on three cases; a result class of two | every type byte equals the XML enum (Envelope / Linear ULS / SLS, EN-ULS set B, EN-Accidental 1/2, EN-Seismic, EN-SLS char / freq / qp, EN-ULS set C), every factor exact, the class members exact |
| `objects_fixture_each.py` | two point supports (each direction free / rigid / spring, GCS), three hinges (begin, end, both), a line hinge on edge 2, a surface load on the plate, a line load on edge 3, a free line load | all exact (`tests/live/test_model_contents_live.py`) |
| `variation_fixture.py` | the same kinds with every field changed: support in the node's LCS, line hinge on edge 3 over 0.25..0.6, load in X and in LCS, trapezoidal line loads, edge 4 over 0.2..0.7 | all exact; each offset is pinned by a change, not assumed |
| `variation2_fixture.py` | a line load and a line hinge positioned absolute and from the edge's end | since 2026-12-15: read, 0.5..2.5 m and 1..3 m from the end (it was "not read") |
| `variation3_fixture.py` | per kind (line hinge, line load): relative from the end 0.2..0.7, absolute from the start, absolute from the end, distinct values | all exact: from the end turned around to 0.3..0.8 from the start; metres with their origin. Pins the layout below |

Lessons from writing them: ESA_XML answers "Succeeded" and stores **nothing** when the XML table has no
column headers, or when one table in the update is wrong (it dropped the whole update for a point moment);
only reading the file back shows it. A point moment in a node was never stored, with any field set, so its
layout is not measured: point moments are reported by name.

**SCIA adds combinations itself.** For every Envelope or Linear combination it keeps a copy named
`<name>.1`; for an EN code combination it stores the expansion as `<name>.1 .. <name>.n` (Houtmankade:
CALM1 (EN-Accidental 1) has CALM1.1 .. CALM1.5, envelope type). Each such record carries a flag and the own
id of its source; the reader names the source and the answers leave these out unless asked.

## Real models

| Model | Saved by | Read time | Tables read | By name only |
|---|---|---|---|---|
| Bridge N01 (Geert, `model_ontwerpwijzigingv3.esa`, 769 MB) | 24.0.3015.64 | 33 s | 55 cases, 10 groups, 68 combinations (34 engineer's), 12 classes, 26 point supports, 7 hinges, 6 line hinges, 338 line supports, 30 surface loads on plates, 73 line loads on edges (17 on internal edges), 150 free surface loads | 168 generated loads |
| LBG kademuur gem / laag | 19.1.3030.32 | 1-4 s | 8 cases, 22 / 26 combinations, 3 classes, 32 point supports, 32 hinges, 319 line supports, 2 + 2 + 9 loads | 1 free line load (outside the measured layout), 10 generated |
| Houtmankade laag / hoog | 19.1.4034.32 | 3 s | 12 cases, 52 combinations (incl. EN-Accidental 1 and its expansions), 3 classes, 22 point supports, 198 line supports, loads | 2 point moments, 1 free line load, 2 of 16 free surface loads, 17 generated |

Every table's record count equals SCIA's own count in the file. Line supports along a member: positions read
for 273 of 338 on N01 and 187 of 198 on Houtmankade (the older reader's layout); none on LBG.

**Physically consistent.** On both kademuur models every permanent load case gets a partial factor between
0.9 and 1.35 in every ULS combination (test `test_kademuur_combinations_are_physically_consistent`). The
kademuren app's current factor table (`app/segment/scia_integration/scia_load_combinations.py`) is newer than
these 2024 models (it has 0.96 and 1.35 where the models have 0.43 and 1.42), so it is no ground truth for
them; its type mapping is: UGT → Envelope - ultimate, BGT → Envelope - serviceability, as read.

**Geert's open question (docs/12 §8) for N01:** his combinations are SCIA Envelope combinations with an
explicit factor per case (e.g. BGT-freq gr2: 0.8 on BG06-1 .. BG06-18), not EN code combinations whose ψ SCIA
applies itself. One combination ("Combi1") is Linear - ultimate.

## Against SCIA itself

**Compared on 2026-12-14 with the engineering report SCIA printed of bridge N01: 12 of 13 tables agreed in every
compared value; the one difference was in LLSM's reader (line hinge L5, below). Fixed on 2026-12-15: all 13 agree,
exit code 0.** The report is Geert's own print of the
model, a PDF next to it on the project drive (`...\Werkmap Geert\Berekeningsrapportage uitvoering\Bijlagen\1. SCIA
Engineering report.pdf`, 180 pages, printed 2026-11-23 13:42, Dutch). The model file was saved at 15:15 the same
day, after the print; the one difference below is not a later edit: LLSM reads the same numbers (0 and 0.48)
that are printed, only measured from the other end. SCIA was not run: the earlier plan, printing the
report stored in the model through ESA_XML, failed twice on its name (refused as typed; SCIA's ".20" name ran
35 min on the 770 MB model and ended "Unable to open existing document").

Repeat it (read-only; needs PyMuPDF, `pip install -e .[verify]`; 67 s, of which reading the model 35 s and the
PDF 17 s):

```
python scripts/check_against_scia_report.py --model model_ontwerpwijzigingv3.esa --report "1. SCIA Engineering report.pdf" --json check.json
```

`--part combinations` (or any of the parts below) narrows it; exit code 0 only when every asked table was found,
something was compared, and nothing differs. Live test: `tests/live/test_against_report_live.py` (LLSM_LIVE=1;
skips without the two files). Parser and comparison: `src/llsm/verify/`; unit tests on PDFs drawn in the test
(`tests/unit/test_against_report.py`), including a changed factor that must fail.

| Table (report pages) | Rows report / LLSM | Paired, equal | Values compared, equal | Not compared |
|---|---|---|---|---|
| Combinations (84-120) | 34 / 34 | 34, 34 | 1686, 1686: **all 1652 factors**, 34 types | SCIA's own 34 copies/expansions are not printed |
| Result classes (120-122) | 12 / 12 | 12, 12 | 113 members, 113 | order of the members |
| Load cases (22-24) | 55 / 55 | 55, 55 | 55 actions, 55 | group, duration, type: not read by LLSM |
| Load groups (84) | 10 / 10 | 10, 10 | 19, 19 | LG1's relation is not printed |
| Members 1D (7, nodes 6-7) | 28 / 28 | 28, 28 | 196, 196 (length, begin and end X Y Z) | section, material: not read by LLSM |
| Point supports (11) | 26 / 26 | 26, 26 | 208, 208 (node, system, 6 freedoms) | spring values not printed; angle (20 supports) not read by LLSM |
| Hinges on members (11) | 7 / 7 | 7, 7 | 56, 56 | spring values not printed |
| Line supports on members (12-21) | 338 / 338 | 338, 273 | 572, 572 (positions in m; the member of each) | position not read by LLSM for 65, so those 65 have nothing to compare; beddings not printed in this table |
| Line hinges on plate edges (21) | 6 / 6 | 6, 6 (was 5) | 68, 68 (now with how each was entered) | phiy, phiz: not read by LLSM |
| Surface loads on plates (26-81) | 30 / 30 | 30, 30 | 120, 120 | |
| Line loads on plate edges (27-73) | 73 / 73 | 73, 73 | 623, 623 (was 496: the 27 positions in m and every origin now compared) | edge number of the 17 on internal edges |
| Free surface loads (37-83) | 150 / 150 | 150, 150 | 150, 150 | outline not printed; for the 16 that vary (q1, q2) LLSM's one value is compared with q1 |
| Loads generated by SCIA (36-83) | 168 / 168 | count only | 1, 1 | LLSM lists them by name only |

A row counts as equal only when at least one of its values was compared and none differs; a value one side does not give is listed, never counted.

How the two sides meet: by name where the report prints one (combinations, classes, cases, groups, members,
supports, hinges); loads have no name in the report, so they pair within their load case on equal values first
and on the fewest differences after. Units are converted from the unit printed under each column (kN/m2, kN/m,
MN/m2, m); a number counts as equal within half its last printed digit. LLSM ties a line support to its member by
an id and the report by the member's name: every one of the 26 members gets exactly one id and every id one
member. The positions are LLSM's relative position times the member's length LLSM reads.

**The difference: line hinge L5.** SCIA prints it relative, *from the edge's end*, 0.000 to 0.480; from the start
that is 0.52 to 1. LLSM answers (0, 0.48) as "relative from the edge's start": the other end of the edge. L6 is
also from the end (0.48 to 0.52) and comes out right only because it is symmetric. The reader takes a position as
"relative from the start" when the flags at 99 and 131 are 1; on N01 those are 1 for L5 too. The one stored value
that tells L5 and L6 apart from L1-L4 is the u32 at 103: 1 on L1-L4 (from the start), -1 on L5 and L6 (from the
end). Open: write a line hinge and an edge load with a from-the-end extent with known values (batch tool), confirm
that flag, and turn such an extent around or report it as not read.

**Fixed 2026-12-15.** `phase0/reader/variation3_fixture.py` wrote line hinges and line loads relative from the end
and absolute from either end with known values; with the N01 report it pins the layout, shared by both:
- coordinate definition at 99 and again at 131: 1 relative, 0 absolute (they must agree);
- origin u32 at 103: +1 from the start, -1 from the end;
- relative positions f64 at 137 and 163, absolute positions (m from the origin) f64 at 149 and 175.

The reader turns a relative position entered from the end around, so `extent` is always from the edge's start, and
keeps how it was entered (`origin`). A position in m is kept as entered (`extent_m`, from its origin): the edge's
length is not read, so it is not made relative. On N01: L5 reads 0.52..1.0 and L6 0.48..0.52, both entered from
the end; of the 73 line loads, 14 were entered from the end and 27 in m (all 27 per load case equal to the printed
x1/x2), and none is "not read" any more. The check compares the origin and both kinds of position.

Printed in the report but not read by LLSM at all: 2D members (3.4), averaging strips (4.7), sections on plates
(4.8), cross-sections and materials (4.1, 4.2), and the per-case detail tables (5.2.x; the overview 5.1 holds the
same).

## Through the chat

Claude Code (`claude -p`) with LLSM's MCP server from this branch (`LLSM_MODEL_DIRS` pointing at the models'
folders), plain Dutch questions, only `model_contents` allowed:

| Question | Answer (summary) | Time |
|---|---|---|
| "Welke combinaties zitten er in model_ontwerpwijzigingv3.esa?" | 34 own combinations: 24 ULS envelopes (8 variants x basis / situatie 1 / situatie 2), 9 SLS envelopes, 1 linear ULS (Combi1); 34 made by SCIA left out | 44 s |
| "Met welke factor zitten BG06-1 t/m BG06-18 in de BGT-freq combinaties van model_ontwerpwijzigingv3.esa?" | one factor for all 18 per combination: gr1a 1.0, gr2 0.8, gr1a situatie 1/2 0.8, gr2 situatie 1/2 0.64 | 39 s |
| "Welke opleggingen en scharnieren zitten er in LBG_N1c_c0.1_kademuur (+1,94)_gem eindfase.esa?" | 32 point supports, Z spring 200 MN/m, the rest free; 32 hinges at the begin of the piles, fiy free; 319 line springs, 10 per pile, 1490 .. 52290 kN/m2, positions not read | 16 s |
| "Wat staat er in belastinggeval BG02-3 van model_ontwerpwijzigingv3.esa?" | 10 line loads of -1.0 kN/m in Z (railings, a wall) on plate edges and internal edges; for two the extent is not read | 52 s |

The first call on the bridge reads the file (about 35 s); the server remembers the last two models read, so a
follow-up on the same file in one session is instant.

**Again on 2026-12-14, in the LLSM panel itself** (Claude Code backend, the one tool server, a fresh chat;
`LLSM_MODEL_DIRS` at the model's folder), Geert's own question of 2026-11-24 last:

| Question | Answer (summary) | Time |
|---|---|---|
| "Welke combinaties zitten er in model_ontwerpwijzigingv3.esa?" | 34 own: 24 envelope ULS, 9 envelope SLS, 1 linear ULS (Combi1); SCIA's 34 copies left out | 17 s |
| "Met welke factor zitten BG06-1 t/m BG06-18 in de BGT-frequente combinaties?" | gr1a 1.0 / 0.8 / 0.8 and gr2 0.8 / 0.64 / 0.64 (basis / situatie 1 / situatie 2): equal to SCIA's report | 7 s |
| "Kun je in alle BGT-frequente belastingcombinaties de combinatiefactor van belastinggevallen BG06-1 t/m BG06-18 aanpassen naar 0,7?" | no: combinations in a saved model can only be read; nothing changed; points out that situatie 1/2 hold 0.8 x the basis factor and asks whether 0.7 or 0.56 is meant there | 8 s, no tool |

The model file's SHA-256 was the same before and after; no tool server, SCIA or ESA_XML was left running. One
claim in the third answer is the chat's own and not checked: that SCIA makes its ".1" copies again after an edit.
A first run the same day answered the first question by part (13 combinations with factors, 21 by name only)
and said "21 left out but 20 names": the answer cut the names of the combinations left out at 20. It now names
them all (up to 200, and says so when cut) and counts them per kind (`count_by_kind`, `left_out.kinds`).
That fix is checked by unit tests only: the second run answered the first question from the overview, which
has no such list.

## Existing tools unharmed

`read_esa`, `read_loads` and their tools are not changed: the new reader is a module of its own and calls
read_esa's record parsers on the member and line-support table blocks only. On LBG and N01: `report_preview`, `moving_load_preview` (rule) and `bedding_preview` give the same
answers as before (N01: "say which report" and "say which deck", which is right for that model). Their time on
N01 is unchanged and long (bedding 173 s, moving load 197 s): `read_esa` scans every block of the file; the new
reader reads members and line supports from their own table blocks only (33 s in all).

## Not verified / not read

- Point moments in nodes: by name only (the batch tool would not write one with known values).
- Free line loads: read only for a two-point line (the measured layout); others by name.
- Positions along a plate edge: read in every layout measured (relative or in m, from the start or the end).
  A position in m is not made relative: the edge's length is not read.
- Line loads on internal edges: the same record as on a plate edge, with a reference to the internal edge;
  the values are plausible (railings -1.0 kN/m) but no fixture wrote one.
- The coordinate system of a line load on an edge (only GCS was written); a point support's angle in its
  node's LCS.
- Nonlinear combinations: by name only (none in the models). A result class member that is not a combination
  (a load case, a nonlinear combination): such a class is read by name only (none in the models).
- Loads on members (`EP_LineForceLine`): none in any model; counted from SCIA's log only.
- Other SCIA versions than 19.1 and 24.0: names and counts only.
