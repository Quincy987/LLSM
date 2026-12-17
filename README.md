# LLSM — Local LLM for SCIA Model

Drive **SCIA Engineer** via natural language. An engineer types *"build a 2-span concrete beam of 2 x 12 m with 9 kN/m traffic"*, and LLSM builds the model, puts it in SCIA with a mesh, calculates a copy with SCIA's batch program and reads the forces back ([`docs/verify/calc-run.md`](docs/verify/calc-run.md)).

Inspired by VibeModel (the Revit equivalent, internal).

**Target:** SCIA Engineer 24.0 on Windows.

## Status

Every release and what it changed: [`CHANGELOG.md`](CHANGELOG.md).

- ✅ **Build a model from a chat** (chat → ADM model → SCIA with a mesh): chat panel, CLI and an MCP server (43 tools in the panel, 44 in the legacy stdio flow), Claude Code / API / OpenAI / Gemini / local backends. Every backend uses the same server, so the same tools and instructions. [`docs/06-phase0-results.md`](docs/06-phase0-results.md)
- ✅ **Calculate a chat-built model and read the forces back**: pushed into a copy of LLSM's start model (`llsm start-model <template.esa>`, once per computer), a saved copy is calculated by SCIA's batch program while SCIA stays open; about 30 s for a small model, 150 s for 200 members with 10 load cases. Materials take their stiffness and weight from SCIA's library by grade (C30/37, S235); a beam on a pin and rollers is held against twisting by LLSM, a real mechanism is refused. Forces and deflections per member at its ends and extremes. [`docs/verify/calc-run.md`](docs/verify/calc-run.md)
- ✅ **Beddings on a saved model** (v0.3.6): soil layers onto the piles, a checked new file next to the model. [`docs/verify/phase1-bedding.md`](docs/verify/phase1-bedding.md)
- ✅ **Pilot readiness** (v0.3.7): LLSM only manages the SCIA it started, `install.cmd`, `llsm diagnose`. [`docs/verify/phase2-pilot.md`](docs/verify/phase2-pilot.md)
- ✅ **Moving load on a saved model** (v0.3.11): one load case per vehicle position along a road. [`docs/verify/phase3-moving-load.md`](docs/verify/phase3-moving-load.md)
- ✅ **Results report of a saved model** (v0.3.12): SCIA's own engineering report as PDF, checked for results. [`docs/verify/report.md`](docs/verify/report.md)
- ✅ **What is in a saved model** (v0.3.22): combinations with their factor per load case, result classes, point supports, hinges, line hinges, line supports along piles and the loads per case, read from the file without SCIA. [`docs/verify/model-contents.md`](docs/verify/model-contents.md)
- ✅ **Move a saved model** with its supports and loads by a vector in m: a checked new file next to the model; a model holding objects LLSM cannot move is refused, named. [`docs/verify/model-move.md`](docs/verify/model-move.md)
- ✅ **Results per load case at a point of a saved model** (for IDEA), and a combination key summed there: what the model's XML document prints, from a linear calculation of a copy. A plate's every point needs a document set to print every row (a GUI step). [`docs/verify/results-at-point.md`](docs/verify/results-at-point.md)
- ✅ **Copy a pile of a saved model** to new places with its beddings, end supports and hinges: a new file, each copy checked against its source. Models whose members carry SCIA's buckling data are refused (both real models: their piles were drawn in SCIA and hold data LLSM cannot write). [`docs/verify/pile-copy.md`](docs/verify/pile-copy.md)
- ✅ **Traffic by the toetsmodel's rules** (v0.3.13, v0.3.14): LM1 per notional lane at the plaatbruggen toetsmodel's positions, from a plain request that names the file. [`docs/verify/phase4-traffic-rules.md`](docs/verify/phase4-traffic-rules.md)
- ✅ **Model builder fixes** (v0.3.15): a load case takes its action type from its group, duplicate names are refused. [`docs/verify/builder-rules.md`](docs/verify/builder-rules.md)
- ✅ **Locally hosted models** (v0.3.19, v0.3.23): a local server's models are listed under Switch Model, a local chat has the same SCIA tools as Claude Code (it can edit the model it built and work on saved models), and a 35B model builds simple beam models; 7B models do not. [`docs/verify/local-models.md`](docs/verify/local-models.md), [`docs/verify/tool-parity.md`](docs/verify/tool-parity.md)

## Installation

Prerequisites: **Windows**, **Python 3.11+**, and **SCIA Engineer 24.0** installed (the pipeline drives SCIA via its OpenAPI; without SCIA you can still run the chat panel in chat-only mode).

```powershell
git clone https://github.com/Quincy987/LLSM.git
cd LLSM
.\install.cmd
```

`install.cmd` needs no administrator rights and can be run again. It ends with `llsm diagnose`, a report on Python, the packages, SCIA, the licence and the Claude CLI. Run it any time with `.venv\Scripts\llsm diagnose`, or use **Tools > Diagnose…** in the panel.

Optional extras:

```powershell
.venv\Scripts\pip install -e .[all]      # openai + gemini + keyring (credentials wizard)
.venv\Scripts\pip install -e .[openai]   # needed for local models / OpenAI-compatible servers
```

LLSM keeps its own state (chats, settings, logs, credentials file, start model) in `~/.llsm`. Set `LLSM_HOME` to a folder to use another one, e.g. for a test that must leave your chats alone. Never point `USERPROFILE` or `HOME` elsewhere for that: SCIA, started by LLSM, inherits them and then starts in an empty Windows profile, with its first-run setup and its default licence choice ([`docs/verify/scia-start.md`](docs/verify/scia-start.md)).

There are three ways to hook up an LLM — pick one below.

---

## Option A — Claude Code (recommended, no API key)

Uses your existing Claude subscription through the `claude` CLI. Requires [Claude Code](https://claude.com/claude-code) installed and logged in.

**Chat panel docked to SCIA** (the demo path):

```powershell
.venv\Scripts\llsm-panel
```

A chat window appears and auto-snaps to SCIA's right edge as an owned Win32 window — moves and closes with SCIA, no DLL injection, EULA-safe. Claude Code is the default backend (`claude -p` subprocess); it auto-loads the LLSM MCP server from `.mcp.json`, so all SCIA tools are available out of the box.

The panel is styled like a SCIA side panel. **View > Theme** switches between Light, Dark and Follow Windows (the default); the choice is remembered. The model sidebar is closed by default; turn it on with **View > Show Model Sidebar**.

**Or drive it from the Claude Code terminal directly** (no panel):

```powershell
cd LLSM
claude
> build a 6m wide steel portal frame with fixed bases and 5 kN/m gravity on the rafter
```

Claude Code auto-detects `.mcp.json` and exposes the SCIA tools to whatever model you've configured.

## Option B — Anthropic API directly

Bring your own API key (`sk-ant-...`). Two front-ends:

**Chat panel:**

```powershell
.venv\Scripts\llsm-panel --backend api
```

Set the key once via **Tools → Set up credentials…** in the panel (stored in Windows Credential Manager, or a DPAPI-encrypted file under `~/.llsm/`). An already-set `ANTHROPIC_API_KEY` env var is picked up automatically.

**Headless CLI:**

```powershell
$env:ANTHROPIC_API_KEY = "sk-ant-..."
.venv\Scripts\llsm "build a 3m simply supported beam, 10 kN/m load"
```

Full native tool-use — the model drives SCIA in an agentic loop. `--model` overrides the default model.

## Option C — Locally hosted model (Ollama / LM Studio / vLLM / …)

Any server that speaks the OpenAI Chat Completions API works. No cloud, no API key.

1. Install the OpenAI SDK extra: `.venv\Scripts\pip install -e .[openai]`
2. Start your local server and note its base URL:
   - Ollama: `http://localhost:11434/v1`
   - LM Studio: `http://localhost:1234/v1`
   - vLLM: `http://localhost:8000/v1`
3. Launch the panel (`.venv\Scripts\llsm-panel`), open **Tools → Set up credentials…**, choose *OpenAI-compatible*, and enter the base URL (API key is optional — local servers accept anything).
4. Open **File → Switch Model → OpenAI-compatible**: it lists the server's models (asked in the background; a model you pull later shows up the next time you open the menu). Pick one; coming from another provider, that starts a new chat.

Notes for local models:

- **Model size matters.** Measured on simple beam models ([`docs/verify/local-models.md`](docs/verify/local-models.md)): a 35B model (Qwen3.5-35B-A3B, ~15 GB) built a model that passed every check in 17 of 18 runs, 16 of them with a final answer; a 7B model passed 1 of 9. Use the 20-30 GB class (e.g. `qwen3-coder:30b`, `gpt-oss:20b`; not measured here), preferably with thinking off, and give the server a context of 32k tokens: a local chat gets the same 32 tools and instructions as Claude Code, so its first request is about 8,000 tokens and a short chat with one follow-up reached 15,297 ([`docs/verify/tool-parity.md`](docs/verify/tool-parity.md)).
- **Measure your own model** before relying on it: `.venv\Scripts\python scripts\local_model_trial.py --model qwen3-coder:30b` (Ollama's URL is the default; `--base-url` for another server).
- **SCIA tools are on** in a new local chat, and it keeps working in the model it built: "maak de overspanning 8 m" edits that model. **Tools → Enable SCIA tools for this chat** turns a chat into plain chat.
- **Check the numbers.** A calculation's answer carries SCIA's forces and deflections (for a model of up to 12 load cases x members; a larger one is told to call `get_beam_inner_forces` / `get_beam_deflection`). In the trial that took the made-up result tables of a local model from 2 in 30 calculating turns to 0 in 30 ([`docs/verify/calc-results-in-answer.md`](docs/verify/calc-results-in-answer.md)), but a model can still ignore numbers it was given: trust forces and deflections only when the activity rows show a calculation (`run_analysis`) or a result step in that chat.
- If the menu says *server not reachable*, the server is not running at the URL you entered; *server has no models* means it runs but has nothing pulled.
- Cloud services with OpenAI-compatible APIs (OpenRouter, Groq, …) work the same way — just use their base URL and a real API key.

### Other cloud providers

OpenAI (`--backend openai`) and Google Gemini (`--backend gemini`) are also supported with full SCIA tool-use since v0.3.1. Install with `pip install -e .[openai]` / `.[gemini]`, set the key via the credentials wizard (or `OPENAI_API_KEY` / `GOOGLE_API_KEY` env vars). Switching provider mid-session is one click: **Switch Model → \<provider\> → \<model\>**.

### No LLM at all (dev / smoke test)

```powershell
.venv\Scripts\python tests\test_direct_portal_frame.py
```

---

## Beddings on an existing model

Put soil beddings on the piles of a saved SCIA model, without chat or LLM credentials. The model is never changed: the result is a new `<model>_llsm-NN.esa` next to it, read back and checked. Close SCIA first.

The layer table is a CSV or JSON file, top down, with levels in m NAP:

```text
top;bottom;value;unit;description
-2;-8;5000;kh_kN_m3;klei
-8;-14;8000;kh_kN_m3;zand, kleiig
```

`unit` is `kh_kN_m3`, `E_menard_MPa` or `k_line_kN_m2`.

```powershell
.venv\Scripts\llsm bedding preview model.esa layers.csv --diameter 0.45 --start-level -1.1 --piles "S*"
.venv\Scripts\llsm bedding apply model.esa layers.csv --diameter 0.45 --start-level -1.1 --piles "S*"
```

Piles that already carry other line supports are refused unless you pass `--allow-existing`, because the stiffness would add up.

---

## Moving load on an existing model

In the chat, just say what you want: "Zet de verkeersbelasting LM1 op het brugdek (brugdek.esa)". LLSM finds the model by its file name (under Documents: Windows' own Documents folder, also when it is on OneDrive, and the local one; or the folders in `LLSM_MODEL_DIRS`, separated by `;`), takes the deck plate's long axis and thickness from the model, and puts the LM1 tandem in every notional lane at the positions of the plaatbruggen toetsmodel: one exclusive group per lane and configuration, wheels as 0.4 × 0.4 m surface loads. Same rules as beddings: a new `<model>_llsm-NN.esa`, read back and checked; SCIA closed.

The other route puts a vehicle at every step along a road: one load case per position of the front axle, all in one exclusive variable load group `LLSM-ML <name>`.

```powershell
.venv\Scripts\llsm moving-load preview bridge.esa --rule toetsmodel
.venv\Scripts\llsm moving-load preview bridge.esa --path "500,2000;4900,2000" --step 1600 --preset LM1-TS1
.venv\Scripts\llsm moving-load apply bridge.esa --path "500,2000;4900,2000" --step 1600 --axles "200@0,100@1200" --track 2000
```

Coordinates in mm, axle loads in kN (downward), offsets behind the front axle. On a plate deck each wheel gets a free point load; `--deck beam --member L1` puts one load per axle on a beam. A skewed deck needs no angle: draw the path along the road. Details and limits: `docs/10-plan-moving-load.md`, `docs/verify/phase3-moving-load.md`, `docs/verify/phase4-traffic-rules.md`.

---

## What is in an existing model

Ask what a saved model holds: its combinations and the factor of each load case in them, the result classes, supports and hinges, and the loads of a case. LLSM reads the file; SCIA is not needed and nothing is written. In the chat: "welke combinaties zitten er in brug.esa", "met welke factor zitten BG06-1 t/m BG06-18 in de BGT-freq combinaties". Without a chat:

```powershell
.venv\Scripts\llsm contents brug.esa
.venv\Scripts\llsm contents brug.esa --part combinations --kind BGT --name freq --cases "BG06-1..BG06-18"
.venv\Scripts\llsm contents kademuur.esa --part supports
.venv\Scripts\llsm contents brug.esa --part loads --cases BG13
```

Combinations SCIA makes itself (copies named `<name>.1`, the expansion of EN code combinations) are left out unless `--include-generated`. What is not read is said: point moments by name only, the loads SCIA generates as a count. A position along a plate edge entered from its end is turned around to the start; one given absolute is in metres from the start or end it was measured from. Saved by SCIA 19.1 or 24.0; another version gives names and counts. A model of several hundred MB takes about half a minute. Details: `docs/verify/model-contents.md`.

---

## Move an existing model

Move a whole saved model by a vector in metres: nodes, members, plates, supports, hinges and the loads on them, and free surface loads. In the chat: "Kun je het model inclusief alle belastingen en opleggingen 2 meter verschuiven in positieve z-richting?". Without a chat:

```powershell
.venv\Scripts\llsm move brugdek.esa --dz 2
.venv\Scripts\llsm move brugdek.esa --dz 2 --write
```

The first shows what moves, what follows the nodes and the extent before and after; `--write` writes a new `<model>_llsm-NN.esa` with SCIA's batch tool (SCIA closed) and reads it back: every node and free load shifted by the vector, nothing else changed. A model holding any kind of object LLSM cannot move or cannot prove to follow the nodes (free point or line loads, loads on members, openings, rigid arms, sections on plates, ...) is refused with the kinds, counts and what was measured named. Internal edges, intersections and boundaries on plates follow the nodes; loads SCIA generates, its 3D mesh data and the buckling data of members may be removed by the write and are made again by the next calculation (the buckling data equal to the original per member, measured on bridge N01). Stored results describe the old place: calculate again. Details: `docs/verify/model-move.md`.

---

## Copy a pile in an existing model

Copy a pile of a saved model to new places: the same length, direction, section and layer, with copies of its beddings, the supports in its end nodes and its hinges. Each target is the x, y of a new head. In the chat: "Kun je twee palen toevoegen op x = 3, y = 2 en x = 1,5, y = 1 met dezelfde lengte, doorsnede, beddingen en opleggingen als paal C2?". Without a chat:

```powershell
.venv\Scripts\llsm pile-copy brugdek.esa --like C2 --at 3,2 --at 1.5,1
.venv\Scripts\llsm pile-copy brugdek.esa --like C2 --at 3,2 --at 1.5,1 --write
```

`--hinged` adds a hinge at each copy's head (rotations free) when the source has none. The write makes a new `<model>_llsm-NN.esa` with SCIA's batch tool (SCIA closed) and compares every new record with its source: only ids and place may differ, and nothing else in the model may change. A new head must lie inside a horizontal plate (that is what connects it); loads on the pile are not copied. A pile with a member type (column, beam) the XML cannot write, and a model with openings in plates, are refused. A model whose members carry SCIA's buckling data is refused: SCIA's calculation would make those again, but on both real models the piles were drawn in SCIA and hold data the batch tool cannot write (on the kademuur a block with the pile's own place, on N01 the member type column), and SCIA's OpenAPI rewrote every member when a pile was added; SCIA's own Copy and Multicopy cannot be run without its window (Multicopy waits for its dialog). Details: `docs/verify/pile-copy.md`.

---

## Results at a point of an existing model

The internal forces per load case at a point x, y, z, and a combination key summed there (Geert's start for IDEA). In the chat: "Wat zijn de snedekrachten per belastinggeval in brugdek.esa in het punt x = 6, y = 0, z = 0?". Without a chat:

```powershell
.venv\Scripts\llsm results-at brugdek.esa --x 6 --y 0 --z 0 --cases BG1 "LLSM-ML TS L1A 02" --key "1.2*BG1 + 1.5*LLSM-ML TS L1A 02"
```

SCIA calculates a copy (linear) with a result class per case and exports the model's own XML document; LLSM gives only rows SCIA printed within 1 mm of the point, each with its place. A key (cases and factors) or a Linear combination is summed as factor x case; that sum equals SCIA's own value. An Envelope without its key is refused. The answer is only as complete as the document: on the demo deck it prints every member end but only a plate's extremes, and bridge N01 has no XML document. Then LLSM names the nearest printed row and the one-time step in SCIA (an XML document with Extreem = Geen). Details: `docs/verify/results-at-point.md`.

---

## Results report of an existing model

Print the engineering report stored in a saved SCIA model (SCIA's own report: tables, units, pictures) as PDF, and check that it really holds results. SCIA prints from a copy; the model is never changed. Close SCIA first; a print takes a few minutes per format.

```powershell
.venv\Scripts\llsm report preview model.esa
.venv\Scripts\llsm report write model.esa
.venv\Scripts\llsm report write bridge_llsm-01.esa --calculate --cases-group "LLSM-ML TS1"
```

The XLSX is always made too: it is what the check reads. `--calculate` runs a linear calculation of a copy first (for a model without fresh results); `--cases-group` adds a chapter per load case of an LLSM moving-load group, on the copy only. A report made before SCIA 17 prints its input but no results ("Geen ondersteunde taak"): the check refuses it and says what to do. Details: `docs/13-plan-report.md`, `docs/verify/report.md`.

---

## Project layout

```
LLSM/
├── .mcp.json                   # Claude Code auto-loads the llsm MCP server
├── install.cmd                 # venv + packages, ends with llsm diagnose
├── LLSM Panel.bat              # double-click launcher for the panel
├── src/llsm/
│   ├── mcp_server.py           # the tool server every backend uses (persistent / stdio / one-shot)
│   ├── server_tools/           # every tool, once, per topic: build, edit, calc, saved models
│   ├── instructions.py         # the working instructions every route gives the model
│   ├── mcp_supervisor.py       # keeps the persistent MCP server child running
│   ├── mcp_guard.py            # who may talk to the local MCP server (token)
│   ├── cli.py                  # llsm: headless CLI + bedding / moving-load / report / contents / diagnose
│   ├── panel.py                # Tk chat panel docked to SCIA
│   ├── diagnose.py             # llsm diagnose: can this computer run LLSM?
│   ├── answer_rules.py         # how an answer is shaped for the chat pane
│   ├── dev_watcher.py          # file watcher for the panel's --dev hot reload
│   ├── scia/
│   │   ├── loader.py           # DLL discovery + load (pythonnet)
│   │   ├── autoclick.py        # watches the dialogs of the SCIA this session started
│   │   ├── session.py          # SciaSession — SCIA lifecycle + STA dispatcher
│   │   ├── builder.py          # ADM model builder (new models)
│   │   ├── tools.py            # LLM-callable tool functions
│   │   ├── esa_file.py         # read a saved .esa without SCIA
│   │   ├── esa_contents.py     # combinations, classes, supports, hinges, loads of a saved .esa
│   │   ├── calc.py             # calculate a chat-built model by the batch route
│   │   ├── start_model.py      # LLSM's start model for that route
│   │   ├── grades.py           # material grades from SCIA's library
│   │   ├── stability.py        # free motions of a chat-built model
│   │   ├── xmlio.py            # read SCIA's XML results export
│   │   ├── esa_xml.py          # update a saved model through ESA_XML.exe
│   │   ├── load_xml.py         # XML for load groups, cases, point and surface loads
│   │   ├── model_lookup.py     # find a saved model by its file name
│   │   └── output_files.py     # where an updated model goes (<model>_llsm-NN.esa)
│   ├── bedding/                # soil beddings onto the piles of a saved model
│   ├── piles/                  # copy a pile of a saved model to new places
│   ├── results/                # results per load case at a point of a saved model
│   ├── moving_load/            # one load case per vehicle position on a saved model
│   ├── traffic_rules/          # the toetsmodel's lane and position rules mapped onto a deck
│   │   └── _toetsmodel/        # vendored from the plaatbruggen toetsmodel (UPSTREAM.md)
│   ├── report/                 # print and check a saved model's engineering report
│   ├── contents/               # what is in a saved model: answers and llsm contents
│   ├── llm/                    # backends: claude-code, api, openai, gemini,
│   │                           # openai-compatible + credentials + tool loop
│   │                           # + tool_client (a backend's connection to the tool server)
│   ├── conversation/           # panel session logic, view, menu, theme
│   └── history/                # chat history + recent models
├── scripts/                    # vendor_toetsmodel_rules.py, local_model_trial.py
├── tests/
│   ├── unit/                   # no SCIA needed
│   └── live/                   # against SCIA; LLSM_LIVE=1, skip while a SCIA runs
├── phase0/                     # spikes and demo scripts
└── docs/                       # design, plans, research
    └── verify/                 # verification report per phase
```

## Docs

| # | Doc | What it covers |
|---|-----|----------------|
| 01 | [`docs/01-research-findings.md`](docs/01-research-findings.md) | SCIA OpenAPI surface (web research) |
| 02 | [`docs/02-vibemodel-reference.md`](docs/02-vibemodel-reference.md) | How VibeModel bridges Claude to Revit |
| 03 | [`docs/03-scia-integration.md`](docs/03-scia-integration.md) | SCIA v24 DLLs, licensing, constraints |
| 04 | [`docs/04-architecture-options.md`](docs/04-architecture-options.md) | Four architectural paths + tradeoffs |
| 05 | [`docs/05-plan.md`](docs/05-plan.md) | Phased roadmap |
| 06 | [`docs/06-phase0-results.md`](docs/06-phase0-results.md) | Phase 0 verification |
| 07 | [`docs/07-vibemodel-lessons-for-scia.md`](docs/07-vibemodel-lessons-for-scia.md) | VibeModel lessons for LLSM |
| 08 | [`docs/08-plan-v0.4-vibemodel-parity.md`](docs/08-plan-v0.4-vibemodel-parity.md) | Plan: VibeModel parity (errors, trust, verify) |
| 09 | [`docs/09-plan-v0.4-existing-models.md`](docs/09-plan-v0.4-existing-models.md) | Plan: work on the engineer's existing model (beddings first) |
| 10 | [`docs/10-plan-moving-load.md`](docs/10-plan-moving-load.md) | Plan: traffic loads on a saved model, with the toetsmodel's rules |
| 11 | [`docs/11-plan-results-to-idea.md`](docs/11-plan-results-to-idea.md) | Plan: plate results in IDEA's column order |
| 12 | [`docs/12-plan-combinations.md`](docs/12-plan-combinations.md) | Plan: propose load combinations (proposal, not built) |
| 13 | [`docs/13-plan-report.md`](docs/13-plan-report.md) | Plan: a results report for a saved model |

What was tested, and how, per phase: [`docs/verify/`](docs/verify/) (route spike, beddings, pilot, moving load, traffic rules, report, builder rules, chat formatting).

## Current tool surface (43 tools; 44 with `close_scia` in the legacy stdio flow)

One list, defined once in `src/llsm/server_tools/` and offered by the MCP server to every backend: Claude Code, the Anthropic API, OpenAI, Gemini and local models.


- **Model defs**: `new_model`, `add_material` (with the grade the engineer names, e.g. C30/37 or S235, from SCIA's library), `add_rectangular_section` (width x height)
- **Geometry**: `add_node`, `add_beam`, `update_node`, `set_member_endpoints`, `set_member_cross_section`, `delete_object`
- **Supports**: `add_fixed_support`, `add_pinned_support`, `add_roller_support` (where no load acts, LLSM holds a support in more directions so the model cannot twist or swing; `push_model` says which)
- **Loads**: `add_load_group`, `add_load_case`, `add_line_load`, `set_line_load_magnitude` (a load case takes its action type from its group: Variable and Moving give a variable case with duration Short, Fire and Seismic an accidental one, Tensioning a permanent one; `action_type` and `duration` override)
- **Query**: `model_summary`, `get_node_position`, `refresh_from_scia`
- **Results**: `get_beam_deflection`, `get_beam_inner_forces`
- **SCIA drive**: `launch_scia`, `push_model`, `run_analysis` (`close_scia` only in the legacy stdio flow: in the panel, the panel closes SCIA)
- **Beddings on a saved model**: `bedding_preview`, `bedding_apply`
- **Moving load on a saved model**: `moving_load_preview`, `moving_load_apply` (an even step, or `rule='toetsmodel'`: LM1 per notional lane at the plaatbruggen toetsmodel's positions, wheels as 0.4 × 0.4 m surface loads)
- **Results report of a saved model**: `report_preview`, `report_write`, `report_status`
- **What is in a saved model**: `model_contents` (read-only)
- **Factors in the engineer's combinations of a saved model**: `combination_factors_preview`, `combination_factors_apply`, `combination_factors_status` (Envelope and Linear combinations; a new `<model>_llsm-NN.esa`, read back; also `llsm combinations`)
- **Move a saved model**: `model_move_preview`, `model_move_apply`, `model_move_status` (nodes and free surface loads moved, the rest follows the nodes; a new `<model>_llsm-NN.esa`, read back; also `llsm move`)
- **Copy a pile of a saved model**: `pile_copy_preview`, `pile_copy_apply`, `pile_copy_status` (member, beddings, end supports and hinges; each copy checked against its source; a new `<model>_llsm-NN.esa`; also `llsm pile-copy`)
- **Results at a point of a saved model**: `results_at_point`, `results_at_point_status` (per load case the rows SCIA prints at x, y, z from a linear calculation of a copy; a key or a Linear combination summed; also `llsm results-at`)

Names are unique per model: an `add_*` with a name that already exists is refused and adds nothing.

## Known limitations today

- Cross-sections are rectangular-only (no IPE/HEA library lookup yet).
- Building a model from scratch: no point loads, surface loads or slabs yet (point and surface loads on a saved model: see Moving load).
- LLSM makes no new load combinations, neither when building nor on a saved one ([`docs/12-plan-combinations.md`](docs/12-plan-combinations.md) is a proposal; the moving-load envelope is open). It does change the factors of combinations the engineer made in a saved model (Envelope and Linear only, [`docs/verify/combination-edit.md`](docs/verify/combination-edit.md)). The report's chapter per load case uses one combination per case, on its throwaway print copy.
- The OpenAPI cannot attach to a SCIA the engineer opened by hand, nor read back a model it did not build ([`docs/03-scia-integration.md`](docs/03-scia-integration.md)). So the saved-model routes work on the file through ESA_XML, with SCIA closed: beddings and moving load write a new `<model>_llsm-NN.esa` next to it; the report prints from a copy.
- Calculating from the chat needs the start model (`llsm start-model`, see `llsm diagnose`). A material without a grade from SCIA's library gets SCIA's default concrete (forces right only when all members share it, no deflections). Free motions are checked for members rigidly connected at shared nodes: LLSM has no hinges or springs. Support reactions are not read. The SCIA window itself stays uncalculated: the numbers come from a copy ([`docs/verify/calc-run.md`](docs/verify/calc-run.md)).
- Single SCIA install assumed on the machine.
