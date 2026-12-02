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
| `variation2_fixture.py` | a line load and a line hinge positioned absolute and from the edge's end | read with their extent "not read": that layout is not decoded |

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

**Not compared with SCIA's own tables.** The plan was to print a stored engineering report of bridge N01 on a
copy (`llsm report write ... --format xlsx`) and compare its combination and support tables. It failed twice:
with the name as the engineer reads it ("Engineering report ontwerpwijziging") the report tool refuses it, and
with the name as SCIA stores it ("Engineering.20report.20ontwerpwijziging") ESA_XML worked 35 minutes on the
770 MB model and then said "Unable to open existing document with name Engineering.20report.20ontwerpwijziging"
(TODO: the report tool's handling of report names with spaces). Whether that report prints the input tables
was therefore not seen either. The ground truth above is the batch tool's own write of known values, plus the
count and consistency checks on the real models.

**For the owner, in SCIA's GUI** (open N01, Belastingen > Combinaties, one combination at a time). What LLSM
reads, grouped by factor (a range "A .. B (n)" is n cases in the model's order):

- **6.10a volledig neerwaartse belasting** (Envelope - ultimate, 48 cases): 1.5: BG08 .. BG11 (10); 1.3: BG01 .. BG04-1 (9); 1.08: BG06-1 .. BG10-4 (27); 1.0: BG02-7; 0.9: BG04-2
- **6.10b gr1a met waterpeil** (Envelope - ultimate, 49 cases): 1.5: BG08 .. BG11 (10); 1.35: BG06-1 .. BG10-4 (21); 1.2: BG01 .. BG04-1 (9); 1.08: BG07-1 .. BG07-6 (6); 1.0: BG02-7; 0.9: BG04-2, BG05
- **BGT-karakteristiek gr2** (Envelope - serviceability, 47 cases): 1.0: BG01 .. BG11 (25); 0.9: BG04-2; 0.8: BG06-1 .. BG10-4 (21)
- **BGT-freq gr1a situatie 1** (Envelope - serviceability, 47 cases): 1.0: BG01 .. BG04-1 (9); 0.9: BG04-2, BG13; 0.8: BG06-1 .. BG12-2 (21); 0.676: BG02-7; 0.64: BG07-1 .. BG07-6 (6); 0.0: BG09-1 .. BG09-8 (8)
- **Combi1** (Linear - ultimate, 21 cases): 1.5: BG08, BG09-3, BG09-8; 1.35: BG06-3, BG06-12, BG10-2, BG12-1; 1.2: BG01 .. BG03-2 (10); 1.08: BG07-1; 1.0: BG02-8; 0.9: BG04-2; 0.0: BG05

`llsm contents model_ontwerpwijzigingv3.esa --part combinations --name "<name>"` prints the full list per case.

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

## Existing tools unharmed

`read_esa`, `read_loads` and their tools are not changed: the new reader is a module of its own and calls
read_esa's record parsers on the member and line-support table blocks only. On LBG and N01: `report_preview`, `moving_load_preview` (rule) and `bedding_preview` give the same
answers as before (N01: "say which report" and "say which deck", which is right for that model). Their time on
N01 is unchanged and long (bedding 173 s, moving load 197 s): `read_esa` scans every block of the file; the new
reader reads members and line supports from their own table blocks only (33 s in all).

## Not verified / not read

- Point moments in nodes: by name only (the batch tool would not write one with known values).
- Free line loads: read only for a two-point line (the measured layout); others by name.
- Positions along a plate edge given absolute or from the end: "not read". Relative from the start: read.
- Line loads on internal edges: the same record as on a plate edge, with a reference to the internal edge;
  the values are plausible (railings -1.0 kN/m) but no fixture wrote one.
- The coordinate system of a line load on an edge (only GCS was written); a point support's angle in its
  node's LCS.
- Nonlinear combinations: by name only (none in the models). A result class member that is not a combination
  (a load case, a nonlinear combination): such a class is read by name only (none in the models).
- Loads on members (`EP_LineForceLine`): none in any model; counted from SCIA's log only.
- Other SCIA versions than 19.1 and 24.0: names and counts only.
