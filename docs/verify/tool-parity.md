# Verification — one tool endpoint for every model route

Date: 2026-12-10. Branch `claude-bot/t-729` (on main 6205c69, v0.3.22). Machine: RTX 5000 Ada laptop GPU
(16 GB), SCIA Engineer 24.0, llama-server (llama.cpp b8460, CUDA) with Qwen3.5-35B-A3B Q3_K_S. Raw results:
`C:\Users\klerk015\llsm_local_trial\t729\` (not in the repo).

## Decision

**Every route now uses the one MCP server, and the local route got better, not worse.** The chat-window
backends (Anthropic API, OpenAI, Gemini, local models) no longer have a tool list or a prompt of their own:
they are clients of the server Claude Code uses (`llm/tool_client.py`), and send its 32 tools and its
instructions. On the same model, server and day, the local route went from 2 of 9 to 8 of 9 runs passed
(5 to 8 of 9 built correctly; with thinking on 0 to 6 of 9), the follow-up request ("maak de overspanning
8 m") left a correct model in 9 of 9 and was a real edit (edit tools only) in 8 of 9, and the trial touched
no saved model and started no SCIA. The trial hosts the server in-process with the panel's own
(persistent) tools and instructions, not the one-shot ones, so it measures what a local chat in the panel
gets. The price: the first request of a chat grew from 3,029 to 8,018 tokens, the largest one in the
trial to 15,297, so a local server needs a context of 32k (16k was nearly full after one request and one
follow-up).

**With real SCIA through the real panel, both routes work the same way:** build, push, calculate, then
"maak de overspanning 8 m" edits the same model in the same SCIA, which stays open; a switch from Claude
Code to a local model keeps one server, one SCIA and the model; Esc, a server stopped by hand and Restart
behave. **One finding to act on:** the local model twice gave force and deflection tables without calling
the result tools, so those numbers were made up (Claude Code called them every time).

## What changed

- `src/llsm/server_tools/` holds every tool once, per topic: `build.py` (14), `edit.py` (5), `calc.py` (5),
  `saved_models.py` (8), `lifecycle.py` (`close_scia`, stdio only). The wrapper bodies moved unchanged and
  still call `scia_tools.<name>` at call time.
- `src/llsm/instructions.py` holds the instructions: the server's (persistent, stdio, one-shot), Claude
  Code's appended prompt, and `chat_system_prompt` for the chat-window backends (role line + the server's
  text + the same session text Claude Code gets). One new sentence for every route: check the state block
  before an edit; an empty model or another chat's model is to be rebuilt, not edited (an instruction:
  the model may not follow it).
- `mcp_server.build_server(mode, ctx)` puts tools, instructions and the model snapshot (a resource,
  `llsm://model/snapshot`, read by the sidebar; no model is offered it) together.
- `llm/tool_client.py`: a synchronous client over an MCP session on its own loop. HTTP for the panel,
  in-process (own server, own model) for `llsm "..."` and the trial. A call never raises: a server that
  cannot be reached is `{"ok": false, "error": "... not reachable ... Restart MCP server ..."}`.
- The panel starts the server for every backend, keeps it across provider switches, offers Restart MCP
  for every backend, and hands the backends one connection. SCIA no longer runs in the panel process.
- `llm/tools.py` (the second list, 19 tools) is gone; `tool_loop` converts the server's list per provider
  (Gemini gets the JSON schema as is, `parameters_json_schema`).
- Esc works in every chat during a long tool call (the API backend had no cancel at all).
- In the chat-window routes a calculation that is still running (`ok: null`) no longer shows as a failed
  step in the activity rows; only `ok: false` does, as on the Claude Code route.
- A turn without tools (tools off, or the server gone) sends only the conversation's text: Anthropic
  refuses earlier tool blocks in a request without tool definitions, and Gemini function calls likewise
  (unit tests with fake clients; `tests/unit/test_turn_without_tools.py`).

## Results

| # | Check | Result |
|---|---|---|
| 1 | Unit tests | PASS: 700 passed (was 665 on main; new: tool parity, the client, the trial guard, turns without tools, the port file) |
| 2 | Tool list before/after (server of v0.3.22, `tests/unit/data/tool_list_v0.3.22.json`) | PASS: same 32/33 names, every description and both instruction texts identical; schemas only gained the allow-listed choices and argument descriptions (18 arguments). The order is now per topic. |
| 3 | Local trial before/after, same server and settings | PASS: thinking off built 5 → 8 of 9, passed 2 → 8 of 9 (stop rule: at least 4); thinking on built 4 → 6 of 9, passed 0 → 6 of 9 (stop rule: at least 3) |
| 4 | The trial left the engineer's files alone | PASS: `Documents\LLSM demo` identical before and after all trial runs (28 files: names, sizes, modified times); no SCIA or ESA_XML process. The 18 saved-model questions each stopped at their first call, which the guard records and does not run (by design; its unit test shows ESA_XML, SCIA and the model lookup are never reached) |
| 5 | Real SCIA, real panel, local route: build, calculate, edit in the same model | PASS for the route: edited the same model (no new model, no new start-model copy), SCIA open after the turn, nothing left after close. **Finding:** in 2 of 3 calculating turns the local model made up the result table instead of calling the result tools |
| 6 | The same on the Claude Code route, plus a saved-model question | PASS: 45.0 / 80.0 kNm and 1.67 / 5.25 mm from SCIA (hand 45 / 80 kNm, 1.64 / 5.17 mm); `brugdek.esa` read |
| 7 | Switch Claude Code → local mid-session | PASS: one server, one SCIA, the model still there and read by the local chat |
| 8 | Server stopped by hand, Restart, Esc during a long tool call | PASS after a fix in this build (see 8): 6.4 s to a clear message, Restart gives 32 tools, Esc frees the chat in 0.5 s |
| 9 | Anthropic API, OpenAI, Gemini | Unit tests with fake clients only: no Anthropic API key is configured on this machine, and OpenAI and Gemini were not called live (as planned) |

### 2. Tool list before and after

`tests/unit/test_tool_parity.py` compares the server against main's list (written before any change):
names, descriptions and instructions must be identical, and a schema may only gain keys on the allow-list:
the choices (`enum`) and argument descriptions the removed second list had. That list is 18 arguments,
e.g. `add_load_group.kind` (the seven group kinds, "Moving for traffic. ..."), `add_line_load.direction`
(X/Y/Z), `model_contents.part`. The choices do not change what a tool accepts: a wrong value still gets the
tool's own message. Claude Code's appended prompt is the old text plus the one state sentence (tested).

The fixed text a local chat sends grew from 10,235 to 29,750 characters (19 → 32 tools, the full
instructions instead of a 385-character workflow line).

### 3. Local trial, before and after

Same day, same llama-server (`-c 16384 --reasoning off --cache-ram 0 -np 1 --no-mmap`), three runs per
request. Before: main's trial unchanged (`before_main_nothink.json`). After: this branch's trial
(`after_nothink.json`), which hosts the server in-process with exactly the panel's persistent tools and
instructions, a fresh server and model per run.

```
                    built   passed   median s   median tool calls   largest request
before (main)       5 / 9   2 / 9       66             40              8,798 tokens
after (this build)  8 / 9   8 / 9       48             27             15,297 tokens

per request (built / passed):   ligger    portaal   doorgaand
before                          3 / 1     1 / 1     1 / 0
after                           3 / 3     3 / 3     2 / 2
```

- **Before, the model looped.** Seven of nine runs hit the 40-call limit: after the stubbed calculation said
  "Nothing is calculated in this session", the old prompt's workflow (launch, push, run_analysis,
  close_scia) sent it round again, often closing SCIA and rebuilding. On 2026-11-25 the same model passed 8
  of 9 with the old route; the calculation's answer has changed since (v0.3.21), which is the likely reason
  for the loops now. With the server's instructions ("ok false with calculated false: tell the engineer the
  error text") no after-run hit the limit.
- **The one miss after:** doorgaand #1 built the model, then called `new_model` near the end, which emptied
  it, and still described a full model in its answer.
- **Follow-up in the same chat:** the model was right afterwards in 9 of 9 (`followup_ok`), and in 8 of 9
  it got there with the edit tools only (`edited`: no `new_model`, no `add_*`). Typical: `update_node` +
  `run_analysis` (ligger), `update_node` x2 (portaal), `set_line_load_magnitude` x2 (doorgaand); 8 to 41 s.
  The one rebuild is doorgaand #1, whose model was already empty (see above): it built everything again
  with `add_*`. (A first version of the trial counted only `new_model`, which called that run an edit; the
  numbers here use the stricter rule, recomputed from the recorded calls.)
- **Saved-model questions, first tool only (stopped at that call):** 6 of 9 right. "Welke combinaties zitten er
  in brugdek.esa?" 3 of 3 `model_contents`. "Zet verkeersbelasting op brugdek.esa." 1 of 3: once
  `moving_load_preview` with `rule='toetsmodel'` and nothing else, once the same with the file name changed
  to `brug.esa`, once `model_contents` first (a look before writing; not what the instructions ask). "Maak
  een rapport van brugdek.esa." 2 of 3 `report_preview`, once `model_contents` first.
- **Reply text:** 18 of 18 replies (both turns) only Latin script; 6 to 15 lines (the answer rules ask for at
  most 5). Main's replies were clean too with this model; the Chinese characters were seen with the
  colleague's Qwen4.
- **Prompt size** (before: from llama-server's log, main's trial does not record it; after: the token count
  the server returned): first request of a chat 3,029 → 8,018 tokens; the largest request 8,798 → 15,297 (a
  continuous beam with its follow-up). At `-c 16384` that is nearly full; a longer chat would not fit.

**Thinking on** (`--reasoning on`, `-c 32768`, same day; `before_main_think.json`, `after_think.json`):

```
                    built   passed   median s   follow-up ok   edited   first tool right   largest request
before (main)       4 / 9   0 / 9       84           -            -            -                  -
after (this build)  6 / 9   6 / 9       66         8 / 9        5 / 9        9 / 9            16,918 tokens
```

Before, five of nine runs stopped without an answer (the model wrote its next step inside its reasoning
and fell silent) and three hit the 40-call limit. After, three hit the limit, looping on the stubbed
calculation. In four follow-ups the model did not stay with the edit tools: three started with
`update_node`, then built the model again with `new_model` after the stubbed calculation failed, and one
rebuilt it with `add_*`.
Every saved-model question got the right first tool. Thinking off stays the advice (8 of 9 against 6 of 9,
and faster).

### 4. What the trial runs

The trial's guard (`TrialTools`, deny by default) lets only the in-memory builder and edit tools run, gives
SCIA's start/push/calculate their neutral answers, answers `refresh_from_scia` and the result tools itself,
and refuses every saved-model tool and every tool not on a list (`standard_check` of the unmerged t-604
branch included, until it is put on a list on purpose). Questions about a saved model stop at the first
tool call: it is recorded, not run. `LLSM_MODEL_DIRS` points at an empty folder as a second guard. The unit
test drives every server tool through the guard with ESA_XML, the report job, SCIA's launch and the model
lookup all patched to fail: none was reached.

In the after-run (thinking off) the guard stopped two kinds of calls, in four of the nine runs, as
designed: `model_contents` once, during a portal frame (refused; the model carried on), and
`refresh_from_scia` three times (answered by the guard). A tool added to the server later is refused by
the guard, and the guard's unit test fails until the tool is put on one of its lists on purpose.

### 5. Real SCIA through the real panel, local route

The real panel (`llsm.panel.LlsmPanel`, backend openai-compatible, the 35B model at `-c 32768`), its real
HTTP tool server running this branch's code, real SCIA 24 and the owner's start model; an isolated home
folder so the owner's chats were not touched. Script: `t729\panel_e2e.py local`. SCIA said at start that
the Professional Edition was taken by colleagues; that notice was answered with Return
(`LLSM_ANSWER_LICENCE_NOTICES=1`, as in docs/verify/calc-run.md). SCIA's licence selection file
(`UserSelection.json`) was unchanged afterwards (same checksum and time). The first attempt without that
setting stopped at the notice: LLSM said so and kept the model, as designed.
(Note 2026-12-11, docs/verify/scia-start.md: that isolated home folder was a `USERPROFILE` override, which
SCIA inherits; SCIA ran in an empty Windows profile with its default licence choice, so the unchanged
`UserSelection.json` said nothing. Checks now move only LLSM's own folder, with `LLSM_HOME`.)

| Turn (natural Dutch) | Tool calls | Result |
|---|---|---|
| "Maak een betonnen ligger C30/37 van 6 m op twee steunpunten ... Reken hem door en geef het grootste moment en de doorbuiging." | 11 builds, `launch_scia`, `push_model`, `run_analysis`: all ok | 150 s; SCIA running (4 processes), one start-model copy. **No result tool called**: the answer's table was made up (45 kNm happens to be the hand value; 18.9 mm deflection is not, hand ~1.6 mm) |
| "Maak de overspanning 8 m en reken opnieuw." | `update_node` (B to 8000 mm), `run_analysis` | 46 s; **the same model edited**: no `new_model`, no `push_model`, the same start-model copy, the same SCIA processes still open after the turn. Again **no result tool**: a made-up table |
| "Verander de belasting naar 12 kN/m en reken het opnieuw door." + Esc 3 s into `run_analysis` | `set_line_load_magnitude`, `run_analysis` stopped | the chat was free **0.5 s** after Esc: "chat cancelled; SCIA state may be partial", then "CancelledError" |
| server process tree killed by hand, then "Wat zit er nu in het model?" | `model_summary` | **6.4 s**: "LLSM's tool server is not reachable (the connection was lost during model_summary). Restart it with Tools > Restart MCP server ..."; the model passed that on. No crash. (Before the fix in this build the same call hung until the panel's watchdog restarted the server: 134 s.) |
| Tools > Restart MCP server, then the same question | `model_summary` (empty), then a full rebuild, `launch_scia`, `push_model`, `run_analysis`, `get_beam_inner_forces`, `get_beam_deflection` | the restarted server had 32 tools; the model saw the empty model and rebuilt it (8 m, 12 kN/m); this time with SCIA's numbers: **96.00 kNm** (hand 12 x 8² / 8 = 96) and **6.30 mm** (hand 6.2 mm without shear) |
| panel closed | | no SCIA, ESA_XML or tool-server process left |

**Made-up results.** The calculation's answer holds no forces; the model has to call the result tools.
This local model skipped them in two of three turns and wrote plausible-looking tables anyway. The
plumbing is the same for every route (Claude Code called them every time, below); the route offers the
tools and the instructions. Not fixed here: a sentence in `run_analysis`'s answer ("the numbers come only
from get_beam_inner_forces / get_beam_deflection") would change what Claude Code is told and needs its
own check on both routes. **Followed up in t-740:** `run_analysis`'s answer now carries SCIA's numbers
for a small model, measured on both routes (docs/verify/calc-results-in-answer.md).

### 6. The same on the Claude Code route

The real panel on claude-code (Sonnet), the same server code, real SCIA. Script: `t729\panel_e2e.py
claude` (second try; the first could not find `brugdek.esa` because the test's isolated home folder
hid `~\Documents` from the server, and its local turn hit the model server while it was still loading).

| Turn | Tool calls | Result |
|---|---|---|
| the same beam request | 11 builds, `launch_scia`, `push_model`, `run_analysis`, `get_beam_inner_forces`, `get_beam_deflection` | 116 s; **45.0 kNm** (hand 45) and **1.67 mm** (hand 1.64 without shear); says the stability hold in one sentence |
| "Maak de overspanning 8 m en reken opnieuw." | `update_node`, `run_analysis`, both result tools | 39 s; **80.0 kNm** (hand 80), **5.25 mm** (hand 5.17); the same SCIA and start-model copy |
| "Welke combinaties zitten er in brugdek.esa?" | `model_contents` (combinations: ok false, "no combination matches", the file has none), `model_contents` (overview) | 12 s; "geen combinaties", 1 load case, 3 empty result classes, read from `Documents\LLSM demo\brugdek.esa` without SCIA. Correct for the demo deck |

No regression found: every number came from SCIA through the result tools, and the edit used the edit
tools, as before. The first try additionally had one `launch_scia` that hit the 3-minute HubServer limit
(the licence check, known from docs/verify/calc-run.md) and worked on the second call.
(Note 2026-12-11: SCIA's own start had given up after about 30 s, in the empty profile above; LLSM then
waited 3 minutes for nothing. LLSM now starts it again at once: docs/verify/scia-start.md.)

### 7. Switch from Claude Code to a local model mid-session

Right after those turns: File → Switch Model → the local model (a new chat, as always on a provider
switch).

- Before and after the switch: **one tool server** (the same process), **one SCIA** (the same four
  processes), and **the same model** (2 nodes, 8 m, pinned + roller, −10 kN/m), read through the new
  local backend's connection.
- In the new local chat, "Hoe lang is de ligger nu, en welke belasting staat erop?": `model_summary`,
  `get_node_position` x2, one wrong `model_contents` (it passed the model's name as a file; refused),
  `get_beam_inner_forces` on Claude's calculation → "8000 mm, 10 kN/m naar beneden". Right, in 22 s.
- Panel closed: no SCIA and no tool server left (4.2 s).

### 8. Server stopped, Restart, Esc

See the last four rows of the table under 5: Esc frees the chat in 0.5 s during a calculation, a server
killed by hand is reported within 6.4 s, Tools → Restart MCP server brings up a server with all 32 tools
and the next message works, and closing the panel leaves nothing behind.

**Found and fixed during this check:** the MCP library's HTTP transport never fails a request whose
server went away, so the first try's call waited until the panel's watchdog restarted the server
(134 s). `ToolClient.call` now checks while it waits that its connection is open and the server's port
answers, and ends the call with "not reachable" (unit test `test_a_server_that_dies_during_a_call_is_said_within_seconds`
fails on the old client).


### Final check on the reviewed code

After the review rounds the whole route was run again on the final code: a short trial (`--reps 1`: 3 of 3
passed, every follow-up an edit, 2 of 3 saved-model questions right) and the real panel with real SCIA on
the local route. In that panel run: build and calculate (45.0 kNm, 1.673 mm; hand 45, 1.64), "maak de
overspanning 8 m" in the same SCIA and start-model copy (80.0 kNm, 5.25 mm), Esc free in 0.5 s, the server
killed by hand reported in plain words ("ConnectError: All connection attempts failed") within 13 s, a
second message with the server still gone answered without tools under the "SCIA tools are not
available" note (that request held only the conversation's text: 1,526 tokens), Restart with 32 tools,
and nothing left after closing. The demo folder and SCIA's licence selection were unchanged.

**Found and fixed by this check:**
- The panel polls the server's port file while the server swaps it in; Windows can refuse that read for an
  instant (PermissionError) and the poll treated only a missing file as "not yet", so the panel gave up
  while the server was running and answered without tools. Pre-existing, but the server now starts for
  every backend. Fixed on both sides (`mcp_supervisor._read_port`, `mcp_server._atomic_write`).
- The first connect imported the MCP client modules on the connection's own loop (over 5 s cold on this
  pc) and an inner 5 s wait gave up: the first message after a start could have gone without tools. The
  modules are now imported on the calling thread and connecting has one 30 s limit.
- A refused connection was reported as "ExceptionGroup: unhandled errors in a TaskGroup"; it now names the
  cause.

After a Restart the local model did not try the tools again in two runs: its history said they were
broken. The tools were sent (that request was 9,254 tokens); the model chose not to use them.

## Known and open

- **Made-up results (the finding above):** addressed in t-740, docs/verify/calc-results-in-answer.md. The
  calculation's answer carries SCIA's numbers for a model of up to 12 load cases x members (trial: made up
  2 of 30 before, 0 of 30 after). Not a guarantee: a model can still ignore them, and nothing in the panel
  shows SCIA's values next to the reply yet.
- **Saved-model writers and LLSM's own SCIA.** `bedding_apply`, `moving_load_apply` and `report_write` go
  through `esa_xml.run_on_copy` → `assert_no_scia()` and refuse while LLSM's own SCIA is open, while the
  persistent instructions say not to close SCIA. This was already so on the Claude Code route and the local
  route now has it too. Read from the code, not tried live here; its own round with real SCIA.
- **Values the engineer did not give** (the colleague's model took wind loads "from the code" unasked): no
  rule yet that the model states them as assumptions.
- **A reasoning setting for local models:** not added; the runs above set thinking on or off on the server.
- **Trimmed tool descriptions, a model per chat on the server, a trimmed message history, one shared chat
  loop:** not done. All chats share the server's one model, as on the Claude Code route.
- **The standards check (branch `claude-bot/t-604`)** is not merged here. When it lands, its tool goes in a
  topic module under `src/llsm/server_tools/`; the trial's guard refuses it until it is put on a list.
- **OpenAI and Gemini** are covered by unit tests with fake clients only (tools sent, empty turns, the
  Gemini schema conversion); not run against the real services. The Anthropic API route was not run
  live either: no key is configured here.
- The local model's answers are longer than the answer rules allow (6 to 15 lines against 5).
- **Harmless log noise:** during a long call the client checks every 3 s that the server's port still
  answers. While the server is busy (loading SCIA) Windows' asyncio sometimes logs "ERROR Exception in
  callback ... ConnectionResetError" in `mcp.log` (one or two per run, at the first long call). It
  did not show against an idle server (0 in 200 checks), so a fix could not be shown to work and none
  was made.
