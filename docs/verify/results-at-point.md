# Verification: internal forces per load case at a point of a saved model

Date: 2026-12-16. Geert's start for IDEA (mail 2026-12-02, docs/11-plan-results-to-idea.md §8): "dat je
bijvoorbeeld hebt achterhaald dat de piek van MxD- in UGT optreedt op bepaalde x,y,z coördinaten" and LLSM gives the
basic quantities there per load case, then the combination key expanded linearly. Tool `results_at_point` (+
`results_at_point_status`), CLI `llsm results-at`. Built behind a spike gate (`phase0/results_point/spike.py`).

**Outcome in one line:** the method works (a key summed from the per-case rows equals SCIA's own value to the
last printed digit), but SCIA's export only gives the rows the model's XML document is set to print. On the demo
deck that is every member end, but for a plate only its extremes; bridge N01 has no XML document at all. Results at
an arbitrary point of a plate need a one-time step in SCIA's GUI (below), which could not be done from here.

## Decision

- Read only what SCIA printed: one linear calculation of a copy (`ESA_XML LIN`) with a combination and a result
  class per load case, exporting the model's own XML document (`-x`): the route the chat calculation already uses
  (`llsm.scia.calc.lin_with_case_classes`). Before calculating, an export without calculation (`NONE`) checks that
  the model has a document at all, so N01 is answered in 74 s instead of after a full calculation.
- At a point: the rows within 1 mm of it. A 1D row is placed from its member and `dx` (m from the member's begin,
  as the calculation route reads it); a 2D row carries its mesh node's x, y, z. No row within 1 mm: refused, with
  the nearest printed row, its distance, how many rows the document prints per plate, and the GUI step. Never an
  interpolation.
- Only the asked cases count: the export also holds the model's own result classes ("Alle UGT", ...), whose rows
  are no case's and are left out (also from the count of rows a plate prints). A place is a member with SCIA's own
  location label; when a plate node is printed under another element label for another case, that is named, not
  merged (per element the values may differ). A place without a row for every asked case is said as a warning.
- Units once, by the export parser (`llsm.scia.xmlio`): kN, kNm for members, kN/m, kNm/m for plates, the unit in
  every key of the answer.
- A combination is summed only from a **key** the engineer gives (cases and factors) or when it is **Linear**. An
  **Envelope** without its key is refused (an envelope is not a sum), with its cases and factors listed; EN code
  combinations and combinations not read are refused. A key with a case outside the named combination is refused;
  a factor that differs from the combination's is said.
- A key is never taken from SCIA's label "NAME/n": n does not name the same cases everywhere (below).

## Gate

### R1: what the documents print

The demo deck (`brugdek_llsm-01.esa`, plate D1 6 x 4 m on columns C1..C4), a copy calculated with one result class
per load case for BG1 and LLSM-ML TS L1A 01 (103 s): per case 5 tables.

| Table | Rows per case | Columns | Location |
|---|---|---|---|
| Interne 1D-krachten | 8 (4 columns x 2 ends) | Naam, dx, Belasting, N, V_y, V_z, M_x, M_y, M_z, V_r | member and dx |
| 1D-vervormingen | 6 | ... u_x .. U_total | member and dx |
| Interne 2D-krachten basis | 6-7 | Naam, Net, x, y, z, Belasting, m_x, m_y, m_xy, v_x, v_y, n_x, n_y, n_xy | "Element: 12; Knoop: 25" and x, y, z |
| Interne 2D-krachten elementair | 8-9 | ... m_xD+, m_xD-, m_yD+, m_yD-, m_cD+, m_cD-, n_xD, n_yD | as above |
| 2D-verplaatsing | 8-11 | ... u_x .. U_total | as above |

- The 2D tables hold the plate's **extremes only**: 6 rows for BG1 for a plate of several hundred elements, each
  the row of an extreme of some column. The 1D table holds both ends of every column; these columns have no node in
  between, so whether a longer member prints its inner sections is not seen.
- The export carries no setting (no "Extreem" or "Locatie"): it follows the document stored in the model.
- Bridge N01 (a copy, 770 MB): `ESA_XML NONE copy -x...` exit 9 after 40 s, "standaard document wordt gemist": no
  XML document, as phase 0 found. Its 5 engineering reports print what their items are set to (extremes; that is
  how the report check of v0.3.26 compared them).
- The kademuur: known to fail its export ("Error while creating XML outputs"); not run again.

### R2: per load case

One result class per case gives every table per case, as above. 103 s on the deck for 2 cases; 66 s for 3 cases in
the tool. N01 was not calculated: it has no document to export, and the tool says so before calculating. N01 has no
nonlinear combinations (docs/verify/model-contents.md).

### R3: every row without the GUI?

- (a) The batch tool's own help (`ESA_XML.exe` strings, `phase0/xml_route/usage_strings.py`): `-x` exports an XML IO
  document by name (`-m`), `-sd -t... -d` prints an engineering report, `-RunCmd` runs a command by GUID or prompt
  name. No switch changes what a document prints; no document in these models prints every row. Closed.
- (b) Sections on plates: the deck has none; N01 has 2 but no XML document. The plaatbruggen toetsmodel gets every
  row along sections with its own template models ("model_full_sectionsonplane.esa"), whose documents are made in
  the GUI; that does not carry over to an engineer's model. Closed for now.
- (c) The results stored in the file: in N01 they sit in about 2 081 table blocks without a name (1.2 GB of the
  770 MB file once unpacked), next to 28 named "IntForcesAddCases" records of 0.26 MB. Locating and decoding SCIA's
  results store is a research project of its own, not a gate step. Closed.
- (d) The OpenAPI on an opened existing model: tried in docs/verify/calc-run.md (tries 8-11, also on the engineer's
  kademuur.esa with 32 result sets): `InitializeResultsAPI` returns None, `LoadResult` None. Not tried again.

### R4: the one-time GUI step

Not verified (no GUI from this session; keyboard input does not reach a window here). In SCIA, on the model:
*Tabel > XML-document*, add a document with the table *Interne 2D-krachten* (basic magnitudes) for all 2D members
and *Interne 1D-krachten* for all members, *Extreem = Geen* (every mesh node, not only extremes) and the location
the engineer uses for IDEA; save the model. LLSM exports the model's actual XML document; whether a document made
once can be reused in other models (SCIA's document templates) is not known. The tool names this step in every
refusal for a missing document or a missing row.

### R5: the combination key

On a deck copy with an Envelope - ultimate `LLSM-ENV` and a Linear - ultimate `LLSM-LIN` of BG1 x 1.2,
L1A 01 x 1.5, L1A 02 x 1.5 (each in its own result class, with one class per case):
- The export prints the key only as `LLSM-ENV/1`, `/2`, `/3` in the *Belasting* column; the cases and factors
  behind an index are not in it.
- Every printed envelope row of the columns is a linear sum of the per-case rows at that row: `/1` = 1.2 BG1,
  `/2` = 1.2 BG1 + 1.5 L1A 01, `/3` = 1.2 BG1 + 1.5 L1A 02, worst difference 0.0023 N (the printed numbers' own
  rounding). SCIA's envelope never put both traffic positions together.
- On the plate the same holds where the per-case tables print the same node (3 of the 7 envelope rows): worst
  difference 0.026 Nm/m. But there `/1` was 1.2 BG1 + 1.5 L1A 02: **the index does not name the same cases
  everywhere**, so a key's cases must come from the engineer (SCIA's GUI shows them).
- `LLSM-LIN/1` = the sum of all three at every row, same differences.
- In the tool: at (6, 0, 0) with the key 1.2*BG1 + 1.5*LLSM-ML TS L1A 02 the sums are N -75.692 kN, My 42.425 kNm
  at the column end (SCIA: LLSM-ENV/3, -75 691.6 N, 42 424.6 Nm) and m_x -229.795 kNm/m, n_xy 342.566 kN/m at the
  plate node (SCIA: LLSM-ENV/1, -229 795.0, 342 565.7).

### Gate result

- Plate, every point: **FAIL** without the GUI step (extremes only on the deck; no document on N01).
- 1D member ends per case: PASS on the deck (both ends of every column, equal to an independent export).
- A key or a Linear combination summed at a printed row: PASS (equal to SCIA's own value).
- A wrong case, a wrong combination, a point without a row and a model without a document: refused, named.

## The tool

- `llsm results-at <model> --x .. --y .. --z .. [--cases ...] [--key ...] [--combination ...]`; chat tool
  `results_at_point` (x_m, y_m, z_m, cases, key, combination) with `results_at_point_status`.
- On the deck at (6, 0, 0), three cases and the key: the column end C2 (dx 1 m) and the plate node Element 24 /
  Knoop 2, both at distance 0, every case with a row, the key summed as above; 66 s.
- On the deck at (3, 2, 0), BG1: refused in 83 s: no row there, the nearest printed row D1 Element 12 / Knoop 25 at
  (3, 0, 0), 2.0 m away; the document prints at most 6 rows per case for D1; the GUI step.
- On N01 at the head of pile S3 (4.5, 0.342, 0), case BG06-1: refused in 74 s, no XML document, the GUI step. The
  copy's hash is unchanged.
- Live tests `tests/live/test_results_point_live.py` (388 s): per case the tool's values at (6, 0, 0) equal the rows
  of an independent export of the same deck read with the parser alone (every quantity of the column end and the
  plate node for three cases); the key's sum equals SCIA's printed envelope row at both places; (3, 2, 0) refused.
  Again with the document check before the calculation: passed in 391 s.
- Unit tests `tests/unit/test_results_point.py` on a cut of the deck's real export
  (`tests/unit/data/results_point_deck.xml`): rows and units, the point, the key against SCIA's envelope rows,
  every refusal, the document check before any calculation.

## Through the chat

In the LLSM panel itself (Claude Code backend, the one tool server, a fresh chat, `LLSM_MODEL_DIRS` at a folder
holding a copy of the deck named `brugdek.esa`, `LLSM_HOME` at an empty folder; driver
`phase0/geometry/panel_demo.py`):

| Message | What the chat did | Time |
|---|---|---|
| "Wat zijn de snedekrachten per belastinggeval in brugdek.esa in het punt x = 3, y = 2, z = 0, voor BG1 en LLSM-ML TS L1A 02?" | `results_at_point`: no values. It said SCIA printed nothing there, the document gives D1's extremes only (7 rows per case), the nearest row D1 element 12 / node 25 at (3, 0, 0), 2.0 m away, and the GUI step; the model unchanged | 72 s |
| "En in het punt x = 6, y = 0, z = 0, voor dezelfde twee belastinggevallen?" | Per case, as two tables: column C2 at dx 1 m (BG1: N -44.145 kN, Vz 24.034 kN, My 18.370 kNm, ...) and plate D1 element 24 / node 2 (BG1: m_x -101.051 kNm/m, v_x -543.228 kN/m, ...), both 0.0 m from the point | 104 s |
| "Tel daar de sleutel 1,2 x BG1 + 1,5 x LLSM-ML TS L1A 02 bij op." | The sum at both places: N -75.692 kN, My 42.425 kNm; m_x -229.795 kNm/m, n_xy 342.566 kN/m: SCIA's own LLSM-ENV values of the gate (R5) | 71 s |

- Every number in the answers equals the tool's result (and the second and third the values of R5 and of the
  independent export).
- The driver's own clock gave 310 s for the second turn: the panel was still busy for about 3.5 minutes after the
  first answer before the second message went in (not looked into); the turn itself took 104 s by the chat log.
- The hashes of the deck, its copy and N01's copy are unchanged. The driver ended the panel and its server itself;
  no SCIA, ESA_XML, tool server or port 8765 left; no error in the server's or the panel's log.
- Screenshots: `Documents\LLSM demo\LLSM-resultaten-in-punt-{1,2,3}.png`.

**Again with the final code (after the reviews, commit 009d9a1):**
- `llsm results-at` on the deck at (6, 0, 0), BG1 and L1A 02, key 1.2*BG1 + 1.5*LLSM-ML TS L1A 02: ok in 87 s, the
  column end C2 and the plate node at 0 m, every case with a row, the sums N -75.692 kN, My 42.425 kNm, m_x
  -229.795 kNm/m, n_xy 342.566 kN/m (SCIA's own envelope values of R5).
- Refused with exit 1: (3, 2, 0) on the deck (no row, nearest D1 element 12 / node 25, 6 rows per case; 83 s); on
  N01 the envelope "BGT-freq gr2" without a key (its cases listed; 34 s, before SCIA runs) and a point with BG06-1 (no
  XML document; 73 s); a key written without spaces around '+' (1 s).
- The same corner question and the key in the panel: 75 s and 75 s, the same numbers as the command line; the
  hashes of the deck, its copies and N01 unchanged; the driver ended the panel and its server; no SCIA, ESA_XML,
  tool server or port 8765 left; no error in the logs.

## Not verified / not done

- A model whose XML document prints every row (Extreem = Geen): none exists here; the GUI step was not done. The
  rows of such a document are expected in the same table format (the same columns, more rows), not seen.
- Inner sections of longer 1D members.
- Results on sections of plates or integration strips (the toetsmodel's route).
- N01 itself: no document. Nothing of N01 was calculated.
- The OpenAPI and the binary results store: closed for this build (R3 c, d).
