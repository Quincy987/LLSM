# Local models: picked from the menu, tools on, measured

Date: 2026-11-25, updated 2026-12-10 (v0.3.23). Machine: RTX 5000 Ada laptop GPU (16 GB), llama-server
(llama.cpp, CUDA) serving the OpenAI-compatible API. Script: `scripts/local_model_trial.py`.

## Update 2026-12-10 (v0.3.23): the local route uses Claude Code's tools

A local chat no longer has a tool list of its own: it gets the 32 tools and the instructions of the MCP
server Claude Code uses (docs/verify/tool-parity.md). So it can edit the model it built ("maak de
overspanning 8 m"), keeps SCIA open between messages, and has the saved-model tools. Same model, server
and day, before and after:

```
Qwen3.5-35B-A3B Q3_K_S, thinking off     built   passed   follow-up edited   largest request
before (19 tools, short prompt)          5 / 9   2 / 9          -              8,798 tokens
after (32 tools, server instructions)    8 / 9   8 / 9        8 / 9           15,297 tokens
```

The before-run looped on the calculation's "nothing is calculated" answer (7 of 9 hit the 40-call limit);
on 2026-11-25 the same route passed 8 of 9, before the calculation's answer changed in v0.3.21.

**Context:** the first request of a chat is now about 8,000 tokens (was 3,000), and a short chat with
one follow-up reached 15,297. Give the server **32k context** (Ollama: the app's slider,
`OLLAMA_CONTEXT_LENGTH`, or `num_ctx`); 16k was nearly full in the trial. On this machine 32k still fit
on the 16 GB card with six layers on the CPU; llama-server used about 2.4 GB of RAM at start and up to
4.2 GB with its context checkpoints (`--ctx-checkpoints N` limits how many it keeps; its effect on memory
was not measured).

**Real SCIA from a local chat (the panel, the local route):** a beam built, pushed and calculated (150 s
with SCIA's start), then "maak de overspanning 8 m en reken opnieuw" moved one node and calculated
again in 46 s, in the same SCIA and the same start-model copy. But in those two turns the model did not
call the result tools and **made up the force and deflection tables** (its 18.9 mm deflection for 6 m is
about eleven times the hand value). In a later turn it did call them and gave SCIA's numbers (96.00 kNm,
hand 96; 6.30 mm). Do not trust numbers from a local model without the result tool calls in the
activity rows.

**Since then (t-740):** the calculation's answer carries SCIA's forces and deflections for a model of up
to 12 load cases x members, with one line to report only those. In the trial's new results section the
made-up tables went from 2 in 30 calculating turns (the old answer) to 0 in 30, and with real SCIA
through the panel every calculating turn gave SCIA's numbers: docs/verify/calc-results-in-answer.md.
For such a model the result tools then usually do not appear in the activity rows: the numbers came with
the calculation step, so trust numbers that follow a calculation (`run_analysis`) or a result step.

What the trial does now: the follow-up request, three saved-model questions (first tool only, nothing
run), the reply's script and length, and the prompt size. It never starts SCIA or ESA_XML and never reads
or writes a saved model (deny by default).

## Answer

- **A 35B model builds simple beam models correctly through LLSM's local route.**
  Qwen3.5-35B-A3B (Q3_K_S, ~15 GB): in 17 of 18 runs the built model passed every check, and 16
  of 18 also ended with a final answer. The misses: one beam clamped at both ends instead of on two
  supports, and one run that built a correct portal frame and then stopped without a final answer.
- **A 7B model does not.** qwen2.5-7b-instruct (Q4_K_M, ~4.7 GB): 1 of 9 in the first spike. Its tool
  calls are well formed, but the structure is wrong: missing supports, a portal frame lying flat,
  loads pointing up, answers in English.
- **A thinking model used to end the chat with an empty reply halfway.** Cause, captured on the raw
  responses: the model wrote its next tool call *inside its reasoning block*
  (`reasoning_content` ended in `<tool_call><function=add_node>…`), so the server returned
  `finish_reason: "stop"` with empty content and no `tool_calls`, and LLSM took that as the final
  answer. Not a token limit (those turns used 37 and 65 completion tokens). LLSM now asks the model to
  continue (at most twice) and otherwise says plainly that it stopped and after how many tool calls.
  With thinking on this went from 3 of 9 to 8 of 9.
- **The File menu now lists a local server's models.** Before, Switch Model → OpenAI-compatible said
  "(no models available)" until a chat with that provider existed, and you could only get such a chat
  from that menu. Now the server is asked in the background; with a Gemini chat active and nothing sent
  (the colleague's situation) the list appeared 0.33 s after the panel started.

## The trial

Three natural Dutch requests, three runs each, through the real OpenAI-compatible backend with the
SCIA tools a new local chat gets, and the real in-memory model builder. Starting SCIA, pushing and
calculating return a neutral answer (SCIA itself is not measured here). Each run is checked on what
was built: number of nodes, members, supports and loads, span and node positions along it (5 m then
7 m, or mirrored), height, load sign and size, section size, and the support type (portal: clamped;
beam "op twee steunpunten": not clamped at both ends). The node-position check was added after the
runs; re-scored with it, every recorded run gives the same result.

```
model                                   thinking  passed  built   median
qwen2.5-7b-instruct Q4_K_M (spike)      n/a        1 / 9   1 / 9   ~25 s
Qwen3.5-35B-A3B Q3_K_S (spike, before)  on         3 / 9   3 / 9   ~30 s
Qwen3.5-35B-A3B Q3_K_S (spike)          off        9 / 9   9 / 9   ~30 s
Qwen3.5-35B-A3B Q3_K_S (this build)     on         8 / 9   9 / 9    41 s
Qwen3.5-35B-A3B Q3_K_S (this build)     off        8 / 9   8 / 9    29 s
```

"built" = every check on the model passed; "passed" also needs a final answer. The spike rows used
looser checks (no support type, no height): under them the thinking-off miss of this build (a beam
clamped at both ends) would have passed too, and the spike's own thinking-off runs included two
beams clamped at one end, which the current check also lets through. The largest context any run used
was 4,884 tokens with the 18 tools; the server ran with 12,288.

## The menu, end to end

The real panel, started with an isolated home folder (no change to the owner's settings), a local
server URL saved, and a Gemini chat active with no message sent. (Note 2026-12-11: that isolated home was
a `USERPROFILE` override; a SCIA started from it runs in an empty Windows profile. Here SCIA was stubbed,
so nothing was affected; checks now move only LLSM's own folder with `LLSM_HOME`, docs/verify/scia-start.md.) SCIA's start, push and calculate
answer as in the trial. (One run whose calculate stub answered a bare "ok" while the results tools
said "no results" sent the model into a rebuild loop until the 40-turn limit: tool answers that
contradict each other cost a local model the whole chat.)

- File → Switch Model → OpenAI-compatible listed the server's model 0.33 s after start
  (`img/local-models-menu.png`).
- Picking it started a new chat on that model with SCIA tools on, not marked unavailable.
- The beam request built 2 nodes, 1 member, 2 supports and a load of −10 kN/m, in 27 s, with a Dutch
  answer (thinking off). With thinking on the same request built the model and then ended with the
  new "stopped without an answer after 11 tool calls" message.
- With the server stopped, the cascade showed "(server not reachable at http://127.0.0.1:8089/v1)"
  2.25 s later, and a message sent in the local chat answered "local:8089 (http://127.0.0.1:8089/v1)
  is not reachable. Is the server running?" in 7.6 s, not the old "doesn't support tool calls". Opening the menu took 16-31 ms and the UI loop answered within 63 ms while the
  background probe waited on the dead port.

![Switch Model listing the local server's model](img/local-models-menu.png)

## Advice

- Use the 20-30 GB class for driving SCIA. Models of 5-8 GB build wrong models.
- Thinking off is faster (29 s vs 41 s) and steadier. llama-server: `--reasoning off`. How to
  switch it off in Ollama for a given model was not checked here.
- Give the server a context of 32k tokens: since v0.3.23 the first request of a chat is about 8,000
  tokens and a short chat with one follow-up reached 15,297 (it was 4,884 with the old 18 tools).
  Check what your server uses by default (not checked here for Ollama).
- Measure the model you plan to use before relying on it:
  `python scripts/local_model_trial.py --model qwen3-coder:30b` (Ollama's URL is the default).

## Not verified

- Ollama itself, and the colleague's models (qwen3-coder:30b, gpt-oss:20b): no Ollama on this
  machine. The menu talks to any `/v1/models`; the fake-server tests and llama-server cover that.
- Whether a local model uses the saved-model write tools well (beddings, traffic, report): the trial only
  checks the first tool of a question, and the writers refuse while LLSM's own SCIA is open
  (docs/verify/tool-parity.md, "Known and open").
- Whether a local model reliably reports SCIA's numbers after a calculation: in the live run of v0.3.23
  it made them up in two of three turns. Since t-740 the numbers come with the calculation (trial: 2 of 30
  made up before, 0 of 30 after); a model can still ignore them, and models above 12 load cases x members
  were only measured with the limit set to 0 (docs/verify/calc-results-in-answer.md).
- Nine runs per setting is a small sample.
- Gemini against the real service: an empty final turn now gives the same clear message (unit
  test with a fake client), but is not nudged to continue, because the follow-up message shape it
  would need was never sent to Gemini.
