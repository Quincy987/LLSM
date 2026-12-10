# Verification — one tool endpoint for every model route

Date: 2026-12-10. Branch `claude-bot/t-729` (on main 6205c69, v0.3.22). Machine: RTX 5000 Ada laptop GPU
(16 GB), SCIA Engineer 24.0, llama-server (llama.cpp b8460, CUDA) with Qwen3.5-35B-A3B Q3_K_S. Raw results:
`C:\Users\klerk015\llsm_local_trial\t729\` (not in the repo).

## Decision

**Every route now uses the one MCP server, and the local route got better, not worse.** The chat-window
backends (Anthropic API, OpenAI, Gemini, local models) no longer have a tool list or a prompt of their own:
they are clients of the server Claude Code uses (`llm/tool_client.py`), and send its 32 tools and its
instructions. On the same model, server and day, the local route went from 2 of 9 to 8 of 9 runs passed
(5 to 8 of 9 built correctly), every follow-up request ("maak de overspanning 8 m") edited the model instead
of building a new one, and the trial touched no saved model and started no SCIA. The price: the first
request of a chat grew from 3,029 to 8,018 tokens, the largest one in the trial to 15,297, so a local
server needs a context of 32k (16k was nearly full after one request and one follow-up).

{LIVE_SUMMARY}

## What changed

- `src/llsm/server_tools/` holds every tool once, per topic: `build.py` (14), `edit.py` (5), `calc.py` (5),
  `saved_models.py` (8), `lifecycle.py` (`close_scia`, stdio only). The wrapper bodies moved unchanged and
  still call `scia_tools.<name>` at call time.
- `src/llsm/instructions.py` holds the instructions: the server's (persistent, stdio, one-shot), Claude
  Code's appended prompt, and `chat_system_prompt` for the chat-window backends (role line + the server's
  text + the same session text Claude Code gets). One new sentence for every route: check the state block
  before an edit; an empty model or another chat's model is rebuilt, not edited.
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

## Results

| # | Check | Result |
|---|---|---|
| 1 | Unit tests | {UNIT} |
| 2 | Tool list before/after (server of v0.3.22, `tests/unit/data/tool_list_v0.3.22.json`) | PASS: same 32/33 names, every description and both instruction texts identical; schemas only gained the allow-listed choices and argument descriptions (18 arguments). The order is now per topic. |
| 3 | Local trial before/after, same server and settings | PASS: built 5 → 8 of 9, passed 2 → 8 of 9 (stop rule: at least 4) |
| 4 | The trial left the engineer's files alone | PASS: `Documents\LLSM demo` identical before and after (28 files: names, sizes, modified times); no SCIA or ESA_XML process; 9 saved-model questions: 1 call recorded each, 0 executed |
{LIVE_ROWS}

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
before (main)       5 / 9   2 / 9       64             40              8,798 tokens
after (this build)  8 / 9   8 / 9       49             27             15,297 tokens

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
- **Follow-up in the same chat:** 9 of 9 right afterwards, none called `new_model` again
  (`edited`). Typical: `update_node` + `run_analysis` (ligger), `update_node` x2 (portaal),
  `set_line_load_magnitude` x2 (doorgaand); 8 to 41 s. One caveat: in doorgaand #1 the model was already empty
  (see above), so its follow-up built everything again with `add_*` (no `new_model`); it counts as edited
  by the definition, but was a rebuild.
- **Saved-model questions, first tool only (nothing executed):** 6 of 9 right. "Welke combinaties zitten er
  in brugdek.esa?" 3 of 3 `model_contents`. "Zet verkeersbelasting op brugdek.esa." 1 of 3: once
  `moving_load_preview` with `rule='toetsmodel'` and nothing else, once the same with the file name changed
  to `brug.esa`, once `model_contents` first (a look before writing; not what the instructions ask). "Maak
  een rapport van brugdek.esa." 2 of 3 `report_preview`, once `model_contents` first.
- **Reply text:** 18 of 18 replies (both turns) only Latin script; 6 to 15 lines (the answer rules ask for at
  most 5). Main's replies were clean too with this model; the Chinese characters were seen with the
  colleague's Qwen4.
- **Prompt size:** first request of a chat 3,029 → 8,018 tokens; the largest request 8,798 → 15,297 (a
  continuous beam with its follow-up). At `-c 16384` that is nearly full; a longer chat would not fit.

### 4. What the trial runs

The trial's guard (`TrialTools`, deny by default) lets only the in-memory builder and edit tools run, gives
SCIA's start/push/calculate their neutral answers, answers `refresh_from_scia` and the result tools itself,
and refuses every saved-model tool and every tool not on a list (`standard_check` of the unmerged t-604
branch included, until it is put on a list on purpose). Questions about a saved model stop at the first
tool call: it is recorded, not run. `LLSM_MODEL_DIRS` points at an empty folder as a second guard. The unit
test drives every server tool through the guard with ESA_XML, the report job, SCIA's launch and the model
lookup all patched to fail: none was reached.

In the after-run two calls were refused as designed: `model_contents` during a portal frame (refused, the
model carried on) and `refresh_from_scia` (answered by the guard).

{LIVE_SECTIONS}

## Known and open

- **Saved-model writers and LLSM's own SCIA.** `bedding_apply`, `moving_load_apply` and `report_write` go
  through `esa_xml.run_on_copy` → `assert_no_scia()` and refuse while LLSM's own SCIA is open, while the
  persistent instructions say not to close SCIA. This was already so on the Claude Code route and the local
  route now has it too. Read from the code, not tried live here; its own round with real SCIA.
- **Values the engineer did not give** (the colleague's model took wind loads "from the code" unasked): no
  rule yet that the model states them as assumptions.
- **A reasoning setting for local models:** not added; thinking was off in every run here.
- **Thinking on** was not measured in this round (only off).
- **Trimmed tool descriptions, a model per chat on the server, a trimmed message history, one shared chat
  loop:** not done. All chats share the server's one model, as on the Claude Code route.
- **The standards check (branch `claude-bot/t-604`)** is not merged here. When it lands, its tool goes in a
  topic module under `src/llsm/server_tools/`; the trial's guard refuses it until it is put on a list.
- **OpenAI and Gemini** are covered by unit tests with fake clients only (tools sent, empty turns, the
  Gemini schema conversion); not run against the real services. {API_NOTE}
- The local model's answers are longer than the answer rules allow (6 to 15 lines against 5).
