# 14 — What the constructeurs asked for, and where it stands

Date: 2026-11-25. One register of every wish from the replies to "LLSM: is er behoefte aan een
chat-assistent voor SCIA Engineer?" (2026-10-30 and 2026-11-06) and "Drie vragen uit je SCIA-werk voor een
chat-assistent" (2026-11-06 to 2026-11-24). Each row points at the plan that covers it; the plans
keep the detail. Quotes are from the mails, in Dutch. A status is what the code on `main` does
today, not what a plan proposes.

Status: **works** (built and verified) · **partly** (part of the wish is built) · **not yet** (no
code) · **rule** (a constraint every tool follows, not a feature) · **open question** (we do not
know yet what is wanted).

## 1. The register

| Who, date | Wish | Status | Backed by / plan | What blocks the rest |
|---|---|---|---|---|
| Sebastiaan, 10-30 | "beddingen uit een geotechnisch rapport/som/excel-export toepassen op de palen in een model" | works | `src/llsm/bedding/`, tools `bedding_preview` / `bedding_apply`, CLI `llsm bedding`; `docs/verify/phase1-bedding.md`; [09](09-plan-v0.4-existing-models.md) Phase 1 | Input is a layer table: in the chat the AI fills it from what the engineer pastes or attaches; the CLI takes .csv or .json. No reader for a geo calculation file or GEF ([09](09-plan-v0.4-existing-models.md) Phase 4) |
| Sophie, 11-06 | "Ik haat echt beddingen invoeren" … lagen "meer om de meter. Met een duidelijke omschrijving" … "met 1 druk op de knop" | partly | Same bedding tool: a layer table (NAP, k, description) goes on every pile in one write | Merging the kademuur tool's 20 cm steps from her "gif file" (probably GEF, to confirm: TODO People) into ~1 m layers is not built and needs a geotechnician's rule ([09](09-plan-v0.4-existing-models.md) Phase 4) |
| Sebastiaan, 10-30 | "belastinggevallen en -combinaties genereren conform de normen" … "Herkennen waar bepaalde belastinggevallen wel en niet van toepassing zijn, (vrijwel) foutloos de juiste belasting- en combinatiefactoren uit de norm overnemen" | not yet | [12](12-plan-combinations.md) (proposal) | The reader has each load group's relation and permanent/variable, not its load type (domestic, snow, traffic …) that decides ψ, nor existing combination names (`src/llsm/scia/esa_file.py`); a factor other than 1 was never written; the factor table needs a senior sign-off ([12](12-plan-combinations.md) §2) |
| Sophie, 11-06 (against) | "Belastingsgevallen aanmaken of combinaties doe ik toch liever zelf … Ga niet alle combis maken." | rule | [12](12-plan-combinations.md) §0: opt-in, propose first, never "all" | — |
| Sophie, 11-06 (against) | "Geometrie zie ik ook niet geautomatiseerd worden" | rule | The saved-model tools never create geometry. The chat builder that makes a new model from a sentence exists; the plan puts existing models first ([09](09-plan-v0.4-existing-models.md) §1, "Deferred") | Geert's moves and pile copies (below) edit geometry the engineer made, on his instruction; they do not generate it |
| Berber, 11-12 | "Jouw voorbeeld van de belastingcombinaties + beddingen zouden erg handig zijn." | partly | Beddings: as Sebastiaan's bedding row; combinations: as his combinations row | Combinations: as that row |
| Sebastiaan, 10-30 | "resultaten in een excelbestand zetten die makkelijk in IDEA gekopieerd kan worden" | not yet | [11](11-plan-results-to-idea.md) (proposal) | See Berber and Geert below |
| Sebastiaan, 11-06 | Forces often go into IDEA by hand: "je moet altijd rekening houden met pieken in krachtswerking" | open question | [11](11-plan-results-to-idea.md) §3 (peaks flagged, never smoothed) | How engineers treat peaks: nobody has answered yet. Geert (11-24, §2 item 5) says what goes into IDEA, not how peaks are handled |
| Berber, 11-12 | "Momenten en krachten in platen van SCIA naar IDEA overzetten" … "vx en vy staan in IDEA en SCIA niet op dezelfde plek" … "Zowel de omhullende resultaten als de niet-omhullende" | not yet | [11](11-plan-results-to-idea.md) (proposal) | Her own Excel and IDEA screen decide the columns; route spike ([11](11-plan-results-to-idea.md) §2) |
| Sophie, 11-06; Tom, 11-12 | Traffic as "een soort treintje"; Tom: "zelf het voertuig bepalen, de stapgrootte" | works | `src/llsm/moving_load/`, tools `moving_load_preview` / `moving_load_apply`; `docs/verify/phase3-moving-load.md`, `docs/verify/phase4-traffic-rules.md`; [10](10-plan-moving-load.md) | — |
| Tom, 11-12 | "ter vervanging van de 2D verkeerslastenmodule" | partly | [10](10-plan-moving-load.md) §0: positions are stepped, as in the toetsmodel | SCIA's module searches governing positions on influence surfaces; LLSM does not |
| Tom, 11-12 | Then "uitlezen van de krachten en exporteren naar Excel, in excel er een grafiek van maken" | partly | `src/llsm/report/`: with `calculate` and `cases_group`, a copy is calculated and SCIA's report prints a chapter per moving-load case, also as XLSX (`docs/verify/report.md`) | The model must already carry a report; no table or graph of one force over the positions |
| Geert, 11-12 | Reuse the toetsmodel: "De broncode in python zouden we eventueel ook om kunnen bouwen" | works | Traffic rules reused, 0 mismatches over 455 cases (`docs/verify/phase4-traffic-rules.md`) | — |
| Sebastiaan, 11-12 | "Het voordeel van de componenten is weer dat je precies weet wat ze doen" | rule | Every tool is a tested component; the AI fills in the input ([10](10-plan-moving-load.md) §0) | — |
| Sebastiaan, 11-12; Berber, 11-12 | Sebastiaan: "een SCIA Engineering report … alle resultaten van de verschillende belastingsgevallen en resultaatklassen op alle onderdelen van de constructie geordend"; Berber: "het maken van een engineeringsreport" is "handmatig altijd veel werk" | partly | Tools `report_preview` / `report_write` / `report_status`, CLI `llsm report`; `docs/verify/report.md`; [13](13-plan-report.md) | The standard LLSM template and its gate ([13](13-plan-report.md) §2, §4.1) need SCIA's GUI |
| Sebastiaan, 10-30 | "geen licentie op een LLM" | partly | CLI `llsm bedding`, `llsm moving-load`, `llsm report` and `llsm contents` work without a chat; a local model from the menu builds new models (`docs/verify/local-models.md`) | The local chat has 19 tools: `model_contents`, but no beddings, traffic or report. Not run on Ollama or with a real SCIA push and calculation (`docs/verify/local-models.md`, "Not verified") |
| Geert, 11-24 | Move the whole model "inclusief alle belastingen en opleggingen met {x} meter" | partly | Tools `model_move_preview` / `_apply` / `_status`, CLI `llsm move`: nodes and free surface loads moved, the rest follows the nodes; a new file version, read back; the calculation of a moved fixture gave the same forces (`docs/verify/model-move.md`) | A model holding any other kind of object is refused, named with the measured reason: bridge N01 for 7 kinds (was 14; measured 2026-12-17: averaging strips and sections on plates keep their old place, storeys, selections and mesh points are not proven, ...), and 9 of its plate outlines are not read. Buckling data, generated loads and 3D mesh data are rebuilt by SCIA's next calculation (buckling data equal to the original per member on N01), so a calculated deck moves |
| Geert, 11-24 | Two piles at {x}, {y} "met dezelfde lengte, doorsnede, beddingen en opleggingen", "scharnierend … zodat ze enkel een axiale kracht opnemen" | partly | Tools `pile_copy_preview` / `_apply` / `_status`, CLI `llsm pile-copy`: the pile with its beddings, end supports and hinges, each copy checked against its source; on the demo deck the copies carry load (`docs/verify/pile-copy.md`) | Models whose members carry SCIA's buckling data are refused: the kademuur and N01. Three routes measured 2026-12-17, none passes: a pile drawn in SCIA holds data the batch tool cannot write (244 bytes on the kademuur, among them its own place; SCIA's own "Type" column is ignored), and SCIA's OpenAPI rewrote every member when one pile was added. SCIA's own Copy and Multicopy (measured the same day) cannot be run without its window: only 'select all' can be called, Copy then changes nothing, and Multicopy waits for its dialog to be filled in. A head hinge leaves shear at the head: "enkel axiale kracht" needs more than a hinge |
| Geert, 11-24 | Read the new belastingnota for kademuren, then "alle belastinggevallen aan je kademuur model toevoegt"; or a reference design's report | not yet | — | See §2 |
| Geert, 11-24 | "in alle BGT-frequente belastingcombinaties de combinatiefactor van belastinggevallen {x} t/m {x} aanpassen naar {x}" | works | Tools `combination_factors_preview` / `_apply` / `_status`, CLI `llsm combinations`: per combination old -> new, a new file version, read back; on a copy of bridge N01 108 factors in 101 s (`docs/verify/combination-edit.md`) | Envelope and Linear combinations only; recalculate in SCIA afterwards |
| Geert, 11-24 | "op mogelijk maatgevende locaties voor een doorsnedetoets in UGT, de combinaties van optredende momenten, normaalkrachten en dwarskrachten klaarzetten om in IDEA" | partly | SCIA's own report of a saved model, calculated on a copy if needed (`docs/verify/report.md`); [11](11-plan-results-to-idea.md) §8 | See §2 |
| Geert, 12-02 | IDEA from the combination key: per peak of mxD+/-, myD+/- and shear the governing combination key, expanded linearly to all basic quantities at that spot, then the same for SLS char and freq; start: "dat je bijvoorbeeld hebt achterhaald dat de piek van MxD- in UGT optreedt op bepaalde x,y,z coördinaten" and LLSM gives the basic quantities there | partly | Tools `results_at_point` / `_status`, CLI `llsm results-at`: per load case the rows SCIA prints at a point (a linear calculation of a copy), and a key or a linear combination summed there; the sum equals SCIA's own value (`docs/verify/results-at-point.md`) | The model's XML document must print every point: on the demo deck only a plate's extremes, on N01 no document at all; a one-time step in SCIA's GUI. An envelope's key comes from the engineer: SCIA's label NAME/n does not name the same cases everywhere |

**Calculation from the chat** (behind every results wish of a chat-built model): on `main`,
`run_analysis` reports `ok` only when SCIA returns forces, and on the gemeente licence it does not:
the OpenAPI's calculation is SCIA-internal only (`docs/verify/calc-run.md`). A route through a
start model and one ESA_XML batch run is on branch `claude-bot/t-626`, not merged as of this date.
For a saved model that already carries a report, the report route prints the forces, and can
calculate a copy first (`calculate`, linear only).

## 2. Geert's five (mail 2026-11-24), checked against the code

What the saved-model reader (`src/llsm/scia/esa_file.py`) knows: beams, line supports on beams
(counted per pile, their position along the pile not decoded), nodes, plates, load groups, load
cases, free point forces, point forces on beams, free surface loads (in the measured layout). It
does **not** read point supports in nodes, hinges, line loads on beams, loads on plates, or what is
inside a combination. **Update 2026-12-02:** a second reader (`src/llsm/scia/esa_contents.py`, tool
`model_contents`) reads combinations with their factors, result classes, point supports, hinges, line
hinges, line supports with their position along a pile where stored in the measured layout, and loads
on plates, plate edges and internal edges (`docs/verify/model-contents.md`). Line loads on beams are in
no model yet; point moments by name only. Blocker (a) of item 1 below is therefore gone for everything
but line loads on beams and point moments. LLSM writes point supports only into models it builds itself
(`src/llsm/scia/builder.py`). What LLSM writes into a saved model: line supports on beams (the
bedding tool, `src/llsm/scia/esa_xml.py`); variable load groups with their cases, point forces and
free surface loads, and linear combinations of one case each for the report route
(`src/llsm/scia/load_xml.py`). Nothing else: no nodes, members, hinges, permanent groups, line
loads or loads on plates.

1. **Move the model: partly (2026-12-15).** A node written under its own name moves in place, and
   members, plates, supports, hinges and the loads on members, plates and edges follow; free surface
   loads are written whole at their new place. A model of only those kinds moves, is read back, and
   calculates the same (`docs/verify/model-move.md`). A model holding any other kind is refused with
   the kinds named; bridge N01 held 14 such kinds. Measured on a copy (2026-12-17): internal edges,
   intersections, boundaries on plates and the tendon table follow the nodes (identical after a move,
   and a calculated deck holding them gives the same forces); generated loads and 3D mesh data are
   removed by SCIA's write and made again by its next calculation. Buckling data too (second build,
   same day): one record per member holding only its length in parts, its section's moments of inertia and
   its material's E; removed from N01 by the write, SCIA's next calculation made all 28 equal to the
   original. 7 kinds still refuse N01, each with what was measured: averaging strips, sections on
   plates, a dimension line and 4 graphic records keep their old coordinates; storeys, selections and
   mesh points are unchanged but not proven. Behind them, 9 plate outlines LLSM does not read. So N01
   is still refused; a calculated deck moves.
2. **Copy piles: partly (2026-12-16).** A pile is copied to new places with its beddings, the
   supports in its end nodes and its hinges, and each copy is checked against its source record by
   record; on the demo deck the copies carry load when their head lies inside the plate
   (`docs/verify/pile-copy.md`). Both real models on this computer are refused. Measured 2026-12-17:
   the buckling data are not the problem (SCIA's calculation makes them for the copy too), but a pile
   drawn in SCIA holds data the batch tool cannot write (244 bytes on the kademuur, among them its own
   place), the member's "Type" column from SCIA's metadata is ignored, and SCIA's OpenAPI rewrote every
   member when one pile was pushed. SCIA's own Copy and Multicopy commands can be started without
   its window, but only 'select all' can be called, Copy then changes nothing and Multicopy waits for
   its dialog (number of copies, vector) to be filled in. A hinge at the head frees the moments, not
   the shear.
3. **Belastingnota: not yet.** The chat can read a document. The load writer only takes variable
   groups with point forces and free surface loads, and only the moving-load tool uses it; a
   kademuur's loads also need permanent groups, line loads and loads on plates or walls. Any route
   must show the cases from the document as a table the engineer confirms before writing.
4. **Combination factors: works (2026-12-15).** The factor of a range of cases in the engineer's
   combinations can be changed: preview old -> new per combination, then a new file version, read
   back. Envelope and Linear combinations; EN code combinations are refused. SCIA keeps a combination
   written under its own name and rebuilds its `.1` copy; it replaces the rows by position, so LLSM
   writes every entry (`docs/verify/combination-edit.md`). New combinations are still a proposal ([12](12-plan-combinations.md)).
5. **Forces for IDEA: partly.** SCIA's own report prints the forces of a saved model that carries a
   report, on a copy calculated first if needed.
   Choosing the sections and putting the concurrent M, N and V together is not built
   ([11](11-plan-results-to-idea.md) §8).

## 2b. Geert's answer (mail 2026-12-02)

1. **A model copy**: bridge N01, `model_ontwerpwijzigingv3.esa` on the G: share (Tennispark, Brug N01,
   Werkmap Geert). Read with `model_contents`: 55 cases, 68 combinations (34 his own), 12 result
   classes, 26 point supports, 7 hinges, 6 line hinges, 338 line supports, loads on plates and edges.
2. **Forces to IDEA**: the quick way he used (maxima of all six quantities in one section) mixes basic
   and design quantities and forces that never occur together; wanted is the toetsmodel's method per
   combination key ([11](11-plan-results-to-idea.md) §8). This also answers how peaks are treated: by
   the key at the peak, not by smoothing.
3. **Belastingnota 3.1** for kademuren: forwarded by Lester Neijzing the same day; not yet formally
   approved by V&OR.

## 3. What recurs
- **Combinations**: Sebastiaan (10-30), Berber (11-12), Geert (11-24); Sophie against generating
  them all (11-06). With three asking, reading combination contents is the next piece to build
  ([09](09-plan-v0.4-existing-models.md), update 2026-11-25).
- **Piles and beddings**: Sebastiaan (10-30), Sophie (11-06), Berber (11-12), Geert (11-24, copying
  piles).
- **Forces to IDEA**: Sebastiaan (10-30, 11-06), Berber (plates, 11-12), Geert (1D members, 11-24).
- **Consistent edits to an existing model** (new with Geert): move everything, copy piles, hinge.
  The value is that nothing is forgotten, which only holds once LLSM can read back every object
  that has to follow. Sophie's "geometrie … niet geautomatiseerd" is about generating geometry, not
  about these edits; worth checking with her once a move works.
