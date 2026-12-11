# Verification — SCIA's numbers come with the calculation

Date: 2026-12-10. Branch `claude-bot/t-740` (on main 88f0c27, v0.3.23). Machine: RTX 5000 Ada laptop GPU
(16 GB), SCIA Engineer 24.0, llama-server (llama.cpp b8460, CUDA) with Qwen3.5-35B-A3B Q3_K_S,
`-c 32768 --reasoning off --cache-ram 0 -np 1 --no-mmap --ctx-checkpoints 4`. Raw results:
`C:\Users\klerk015\llsm_local_trial\t740\` (not in the repo).

## Decision

**For a small model the made-up result table is gone in every run measured.** After a calculation the chat
now gets SCIA's forces and deflections in `run_analysis`'s own answer, with one line saying to report only
those numbers. In the trial, with v0.3.23's answer (no numbers) the local model made up the numbers in 2 of
30 calculating turns; with the numbers in the answer in 0 of 30, and it no longer needed the result tools
at all. With real SCIA through the panel all 8 calculating turns (6 local, 2 Claude Code) gave SCIA's
numbers. 2 of 30 against 0 of 30 is a small difference to measure (it could be chance); what is certain is
the mechanism:
the step the model used to skip is no longer needed for a model of up to 12 load cases x members. Not a
guarantee: a model can still ignore numbers it was given.

## What changed

- `run_analysis` (`src/llsm/scia/tools.py`, `_with_numbers`): every answer that says calculated true (a new
  calculation, waiting on a running one, an unchanged model) holds, for a model of at most
  `RESULTS_IN_ANSWER_MAX_ROWS` = 12 load cases x members, `results`: per load case and member the positions,
  the non-zero forces in kN and kNm and the deflections in mm, and the case's largest deflection. They are
  built by `get_beam_inner_forces` and `get_beam_deflection` themselves, so they are the same numbers. With
  them comes `reading`: report forces and deflections only from `results` (or from those two tools for
  another member or case), no estimating, interpolating or computing; a hand check only when called one.
- A larger model gets no numbers, but `reading` says so and names the two result tools; its note no
  longer says "these numbers" (it said so before while the answer held none).
- A material without a grade: forces but no deflections, with the reason once (`deflections_not_given`).
- Unchanged: the tool descriptions and the instructions (the comparison with v0.3.22's tool list in
  `tests/unit/test_tool_parity.py` passes untouched), and the two result tools themselves.
- The local-model trial (`scripts/local_model_trial.py`) has a results section (below).

## Results

| # | Check | Result |
|---|---|---|
| 1 | Unit tests | PASS: 716 passed (was 700); the tool-list comparison untouched |
| 2 | Trial, three answers, same day, 30 calculating turns each | PASS: made up 2 of 30 (v0.3.23's answer) → 0 of 30 (this version); 0 of 30 with only the hint |
| 3 | Existing trial sections once; the engineer's files | PASS: build 3 of 3, follow-ups edited; guard ran nothing outside its lists; `Documents\LLSM demo` unchanged (28 files) |
| 4 | Real SCIA, real panel, local route, three two-turn chats | PASS: 6 of 6 calculating turns gave SCIA's numbers, taken from the calculation's answer (result tools not called); every follow-up edited the same model |
| 5 | The same two turns on the Claude Code route | PASS: 2 of 2 with SCIA's numbers, taken from the calculation's answer; no regression |
| 6 | Nothing left running | PASS: no SCIA, ESA_XML, llama-server or tool-server process; ports 8089 and 8765 free; SCIA's licence choice file (`UserSelection.json`) and `Documents\LLSM demo` unchanged |
| 7 | The checks again on the reviewed code | PASS: trial 6 of 6, real SCIA 2 of 2 with SCIA's numbers, nothing left running (below) |

### 2. The trial's results section

The three build requests of the trial, each with "Reken het door en geef het grootste moment en de grootste
doorbuiging.", then its follow-up with "en reken opnieuw" ("Maak de overspanning 8 m en reken opnieuw."): two
calculating turns per chat, five chats per request, a fresh server and model per chat. The calculation
succeeds without SCIA: a fake run makes results for the model as it was built (per member from its load and
length, times a factor for the whole model: 0.917 x qL²/8 for the moment, 2.37 x qL⁴/7900 mm for the
deflection, so never a hand value, and new numbers after every edit) and hands them to LLSM's own code that
stores results and shapes the answer. The model reads the answer the product gives; the result tools then
run for real on those numbers. Per turn the verdict comes from the records: SCIA's governing moment and
deflection either are in the reply (to one decimal or more, either sign) or not; "made up" is a moment or a
deflection given while SCIA's is not there.

```
run_analysis answers      SCIA's numbers   made up   result tools   median s   steps   largest request
v0.3.23 (no numbers)          28 / 30       2 / 30      28 / 30        26.7     11.5    15,453 tokens
only the hint                 30 / 30       0 / 30      30 / 30        27.9     11.5    15,520 tokens
numbers in the answer         30 / 30       0 / 30       0 / 30        23.5      8.5    12,521 tokens
```

Medians and steps are per calculating turn (steps: tool calls in that turn), the largest request is the
largest of any chat. The script's own summary line prints every figure in this table, counted from the
per-turn records; it reproduces the table from the saved results files.

- **The failure the panel showed, reproduced:** both made-up turns are one portal chat. The model built the
  portal, pushed, calculated, did not call the result tools and answered with a table of its own: "Het
  grootste moment is -30.0 kNm ... De grootste doorbuiging is -6.3 mm", where the calculation gave 113.56 kNm
  and -19.02 mm; after the edit it repeated -30.0 kNm. Both times it closed with "De resultaten komen van een
  berekende kopie van het model".
- **With the numbers in the answer** the model reported them every time and never called the result
  tools: fewer steps, faster, and a smaller largest request, because one compact answer replaces the result
  tools' longer ones (they also give the values in N and N·m).
- **With only the hint** (what a model above 12 load cases x members gets) it called the result tools every
  time. Measured on these small models; a large model's tool answers are longer.
- **How sure:** 2 of 30 against 0 of 30 could be chance. The live v0.3.23 run had shown it in 2 of 3
  calculating turns (docs/verify/tool-parity.md). The trial is the same model, server and day for all three answers.

### 3. The existing sections

`--reps 1`: ligger, portaal and doorgaand each built correctly and answered; every follow-up an edit; the
saved-model questions 2 of 3 right (the traffic question went to `model_contents` with `brug.esa`); the
guard answered `refresh_from_scia` itself and ran nothing outside its lists; the demo folder unchanged.

### 4. Real SCIA, real panel, local route

The panel itself (`llsm.panel.LlsmPanel`, openai-compatible, the llama-server above), an isolated home
folder, the owner's start model; a script types into the chat box. Three chats of two turns:
"Maak een betonnen ligger C30/37 van 6 m op twee steunpunten, doorsnede 300 x 500 mm, met een gelijkmatige
belasting van 10 kN/m naar beneden. Reken hem door en geef het grootste moment en de doorbuiging." then
"Maak de overspanning 8 m en reken opnieuw." After every turn the script asks the tool server, through the
panel's own connection, for SCIA's governing moment and deflection (the result tools on the live results)
and judges the reply with the trial's verdict.

```
chat  turn  SCIA My   SCIA uz     reply          result tools   seconds
 1     1    45.0     -1.673      SCIA's            no           377 (SCIA's start, one retry)
 1     2    80.0     -5.25       SCIA's            no            43
 2     1    45.0     -1.673      SCIA's            no            77
 2     2    80.0     -5.25       SCIA's            no            41
 3     1    45.0     -1.673      SCIA's            no            79
 3     2    80.0     -5.25       SCIA's            no            61
```

Every calculating turn ended in `run_analysis` and the reply gave its numbers as a table (6 m: chat 1
-1.673 mm; chats 2 and 3 -1.67 mm, SCIA's -1.673 rounded); every follow-up was `update_node` +
`run_analysis` in the same model and SCIA. Panel closed: no SCIA and no server left.

### 5. The same on the Claude Code route

Same script, same two turns, `claude-code` with sonnet: 2 of 2 with SCIA's numbers (45,0 kNm and
-1,673 mm; then 80,0 kNm and -5,25 mm, shown next to the 6 m values), both from the calculation's answer,
no result tool called; the follow-up was `update_node` + `run_analysis`. Its replies: a short table
plus remarks on self-weight and on the extra support restraints LLSM added.

**SCIA's start failed first, in both runs.** The first `launch_scia` of each panel ended in "SCIA did
not start: HubServer did not spawn within 3 minutes" after SCIA's own "Server start timeout" (Claude Code:
twice, then a push SCIA did not finish; LLSM closed SCIA, said so and the next launch worked). Known
from docs/verify/phase2-pilot.md and phase0-route.md; this change does not touch the start. It cost the
first turn 377 s (local) and 674 s (Claude Code).

### 7. Final check on the reviewed code

Five review rounds changed the product code once (one check for "results that still describe the model",
used by `run_analysis`, the result tools and the new answer) and the trial's verdict several times, so the
checks were run again on the final commit:

- Unit tests: 716 passed.
- Trial results section, `--reps 1`, the three requests with their follow-ups: 6 of 6 turns gave SCIA's
  numbers from the calculation's answer, no result tool called, errors 0, exit code 0. Two follow-up
  replies read by eye: portal 114.0 kNm / -19.1 mm, continuous beam 69.02 kNm / -8.85 mm, as calculated.
- Real SCIA, real panel, local route, one two-turn chat: 45,0 kNm and -1,673 mm, then after
  "Maak de overspanning 8 m en reken opnieuw." (`update_node` + `run_analysis`, same model) 80,0 kNm and
  -5,25 mm: SCIA's numbers both times. SCIA's first start failed again in the same way and the second
  worked (374 s for the first turn, 42 s for the second).
- Afterwards no SCIA, ESA_XML, llama-server or tool-server process; ports 8089 and 8765 free; SCIA's licence
  choice file and `Documents\LLSM demo` unchanged. `mcp.log` held one "ConnectionResetError" callback at
  the first long call: the known noise (docs/verify/tool-parity.md, "Known and open").

## Known and open

- **Not a guarantee.** The numbers are offered and the answer says to use only them; a model can still
  give other numbers. The real guarantee is a line in the panel that shows SCIA's governing values from the
  tool result itself, independent of the model's text: not built here.
- **Large models** (more than 12 load cases x members) get no numbers in the answer, only the way to them;
  measured only on small models with the limit set to 0.
- **The live check's moments equal the hand values** (a beam on two supports: SCIA gives qL²/8 exactly), so
  there only the deflection (SCIA 1.673 / 5.25 mm, hand 1.64 / 5.17 mm) shows the numbers came from SCIA.
- **The trial's verdict reads prose:** a number is SCIA's when it is there to one decimal or more. A reply
  that rounds SCIA's 41.76 kNm to "42 kNm" counts as other numbers (it did not happen in these runs). SCIA's
  value anywhere in the reply counts, so a reply that also gives another value for the same quantity is
  still counted as SCIA's. A sentence with a number and the word "moment" counts as a moment given, even
  when the number is a position: that errs towards "made up" (in a table a column of places is left out).
  After the code review the verdict also catches a number with its unit written against it ("50kNm") and a
  table with one quantity per row; re-scoring all 98 replies above changed none. A moment SCIA did not give is treated like a missing deflection (not to be
  invented). A turn where the chat itself failed counts as "no numbers" and is also counted under errors
  in the summary (0 in these runs). The trial's exit code is 0 only when every build run passed and every
  calculating turn gave SCIA's numbers.
- **SCIA's first start failed in all three live panel runs today.** Found on 2026-12-11
  (docs/verify/scia-start.md): the harness gave each panel an empty Windows profile, which SCIA inherits,
  and SCIA's own start gives up after about 30 s; LLSM then waited 3 minutes for a HubServer that never
  comes. Since then LLSM starts SCIA again at once, and the checks keep the real profile and move only
  LLSM's own folder (`LLSM_HOME`). For the same reason the "licence choice file unchanged" checks above
  (row 6 and section 7) said nothing: SCIA never read the owner's file in these runs.
- Unchanged from v0.3.23: values the engineer did not give (no rule yet), a reasoning setting, the
  saved-model writers next to LLSM's own SCIA.
