# TODO

Plan: `docs/09-plan-v0.4-existing-models.md` (order) + `docs/08-plan-v0.4-vibemodel-parity.md` (trust/verify detail) + `docs/07-vibemodel-lessons-for-scia.md` (why).

## Phase 0 — route spike on a copy of a real model (gate)
- [x] Read members+nodes: works from the `.esa` directly (undocumented reader); `ESA_XML.exe -x` has no model tables in these projects
- [x] Write 2 line supports on an existing beam by name via `ESA_XML.exe NONE copy.esa upd.xml -tESA -oout.esa`; read back; diff against a re-save
- [ ] Same via OpenAPI `UpdateProject(TypeXML)` (not reached: HubServer did not start, twice; not needed for the decision)
- [x] Edge cases: duplicate name, missing member, decimal comma, older file (`-r`)
- [x] Decision in `docs/verify/phase0-route.md`: GO, with conditions
- [ ] Find out what the one setting is that an update changes in the code manager table (100 to 0)
- [ ] Hand export of model tables, as fallback for the reader

## Phase 1 — bedding core (no chat required)
- [x] `llsm.bedding`: layers (NAP, value+unit, description) x piles (begin/end z) -> segments; variant laag/gem/hoog explicit
- [x] Clip straddling layer; abort on any pile error; skip/replace piles that already have supports
- [x] Preview table -> write new file version -> read back -> compare
- [x] Unit tests (vertical, inclined, split pile, datum shift) + one hand-calculated pile in docs/verify
- [ ] Decode where existing supports sit on a pile (now only counted)

## Phase 2 — pilot readiness
- [x] Only manage SCIA PIDs LLSM started; auto-clicker whitelist, report unknown dialogs
- [x] ESA_XML: timeout, file-lock check, licence errors verbatim
- [x] `dontAsk` + `mcp__llsm__*` allowlist; token on every MCP HTTP request
- [x] install.cmd + Diagnose; CLI entry point for colleagues without an LLM licence
- [x] Fix test env leak in `test_credentials.py`
- [ ] Rotate the API key that test once printed (owner)

## Phase 3 — moving load positions (docs/10, verify: docs/verify/phase3-moving-load.md)
- [x] Spike S1–S8 on the plate fixture and the pile model: write, units, loads land (column forces = loads), beam loads, diff, read-back, same-name overwrite, envelope written
- [x] Reader for nodes, plates, load groups, load cases, point forces (`read_loads`), checked against SCIA's object log
- [x] `llsm moving-load` + MCP tools; hand case end to end, 12/12 loads and 3/3 cases confirmed
- [ ] Find the UCS value that an update sets from 1012 to 0 (same mechanism as the code-manager 100 → 0?)
- [x] Decode combinations in the reader (`model_contents`, docs/verify/model-contents.md)
- [ ] Write the moving-load envelope (S8), now that it can be read back
- [ ] Mail Tom and Sophie the five questions (docs/10 §5): model copy, vehicle, deck type, skew, naming

## Report (docs/13, verify: docs/verify/report.md)
- [x] Spike: SCIA's own engineering report prints headless; old-type items found from the printed XLSX
- [x] `llsm report` + MCP tools: print on a copy, XLSX check, chapter per moving-load case (copy only)
- [ ] Standard LLSM report template made in SCIA 24, and gate 4.1: does it pick up another model's members and classes (needs the GUI)
- [ ] Ask Sebastiaan and Berber the questions of docs/13 section 6 (chapters, per part or per class, extremes or full tables, Word or PDF)

## People
- [ ] Reply to the hands-on engineer: real geo table + model copy; confirm GEF; k variant/units
- [x] Ask constructeurs how forces go to IDEA / peaks (Berber for plates, Geert for 1D members; peaks: Geert 2026-12-02, by the combination key at each peak, docs/11 §8)
- [ ] Remind the other engineers; mail the one not yet asked
- [ ] Geotechnical colleague for layer rule + units
- [x] Geert: model copy (bridge N01), IDEA method, belastingnota 3.1 (answer 2026-12-02, docs/14 §2b)
- [ ] Geert: which of his five saves most time; open his IDEA screenshot (inline in the 2026-12-02 mail) and the belastingnota 3.1 attachment

## Wishes from Geert (docs/14, order in docs/09 update 2026-11-25)
- [x] Read combination contents (type, case, factor) from a saved model (`model_contents`, docs/verify/model-contents.md)
- [ ] Edit factors in existing combinations of one kind (docs/12 §8): the reader is there, the writer is not
- [x] Read point supports, hinges, line hinges and loads on plates and edges; checked against SCIA's object log and fixtures with known values
- [ ] Line loads on beams: in no model yet; read them once a model has them (and point moments: SCIA's batch tool would not write one to measure)
- [ ] Free line loads with more than two points, and edge positions given absolute or from the end: by name / "not read" now
- [ ] IDEA from the combination key at a given point (Geert's simple start, docs/11 §8): reuse the toetsmodel's code; needs results at a point per case
- [ ] Bedding and moving-load previews take ~3 min on a 770 MB model (read_esa scans every block): read members and line supports from their own tables, as esa_contents does
- [ ] Report tool: a report name with spaces fails both ways: refused as typed, and ESA_XML "Unable to open existing document" (after 35 min) with SCIA's stored ".20" name (bridge N01, docs/verify/model-contents.md)
- [ ] Geometry spike on a copy: move nodes, add members and hinges via the XML update; do supports and loads follow (read back)
- [ ] Copy piles with length, section, beddings and supports; hinged connection
- [ ] Concurrent M, N, V at candidate sections of a 1D member for IDEA (docs/11 §8)
- [ ] Belastingnota to load cases, via a confirmed table

## Calculation from the chat (verify: docs/verify/calc-run.md)
- [x] Find why results stay empty: hidden calculation is SCIA-internal only; variable case had load type Standard (now Static)
- [x] run_analysis ok only with results; plain message otherwise
- [ ] Rerun phase0/calc try07 and try13 when "Professional Edition EN" is free: does SCIA's own Calculate then make results?
- [ ] Ask SCIA whether the hidden linear calculation can be enabled for the gemeente licence
- [x] Numbers back in the chat: start model with an XML export, batch LIN + -x on a saved copy, SCIA stays open
- [x] Materials with their own stiffness and weight: grade from SCIA's library as ADM Quality, sections in SCIA's [height, width] order, free motions held or refused (calc-run.md, try 19-20); deflections and steel calculate
- [ ] Deflections at every tenth of a member: the start model's export gives a few sections per member
- [ ] Free motions with hinges or springs, once LLSM writes them (stability.py assumes rigid connections)
- [ ] Support reactions: not in the kademuren start model's export; a start model made in SCIA 24 with reactions in its XML IO document
- [ ] A small purpose-made start model (36 MB now, with SCIA's whole material library), made once in SCIA's GUI
- [ ] The builder checks every name against the whole model: 117 s to build 200 members x 10 cases

## Housekeeping
- [x] Rebase branch on main (mcp<2 pin, install fixes)
- [x] Known bugs: load cases always `ActionType.Permanent`; duplicate names overwrite (fixed, unit + in-memory ADM check; live SCIA run still open: docs/verify/builder-rules.md)
- [ ] Live run `tests/live/test_builder_rules_live.py` on a free desktop; check SCIA keeps a variable case's duration on push
- [x] README stale
