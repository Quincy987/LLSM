# Verification — SCIA's start: its own answer is read, a start it gives up on is tried once more

Date: 2026-12-11. Branch `claude-bot/t-749` (on main ae7cefc, v0.3.24). Machine: the owner's laptop, SCIA
Engineer 24.0. Raw results outside the repo: `C:\Users\klerk015\llsm_local_trial\t749\` (investigation) and
`...\t750\` (verification).

## Decision

**SCIA's own start gives up after about 30 s now and then, and LLSM used to ignore that and wait 3 more
minutes for nothing.** `RunSCIAEngineer` answers False when SCIA misses its own start limit; after a False
its HubServer never comes. LLSM now reads that answer, stops the half-started SCIA and starts a new one at
once: in the check below a start that SCIA gave up on was ready after 64 s in total instead of failing
after 3.5 minutes. Two give-ups in a row end in a plain message after about 72 s.

The first-start failures in the live checks of 2026-12-10 (3 of 3 fresh panels) came mostly from the test
harness: it gave each panel an empty Windows profile, which SCIA inherits. But a start in the owner's real
profile gave up too, on 2026-12-11 at 01:21, without anything provoked: so engineers can meet it as well.

## What was measured (investigation, before the fix)

`SCIA.OpenAPI.Environment.RunSCIAEngineer(mode)` returns a Boolean. When SCIA misses its start limit it
logs "Server start timeout. SCIA Engineer Application must be terminated manually!" (COM result
`eErrAppOpenStartEsaTimeout`, -10) and returns False, 31.6 s after the call. LLSM's session did not look at
that answer: it waited 180 s for a HubServer process and then failed with "HubServer did not spawn within 3
minutes", with the half-started SCIA still running meanwhile. After a False the HubServer never appeared
(5 of 5: four times 180 s on 2026-12-10, once 45 s on 2026-12-11). After a True it already runs (it appeared
2 to 6 s before the call returned).

Why the first start of a fresh panel missed the limit on 2026-12-10: the verification harness set
`USERPROFILE` and `HOME` to a new empty folder, and SCIA, a child of the tool server, inherited it. In an
empty profile SCIA spends about 21 s on one-time setup before its licence step, then fetches its licences.

```
start (seconds after SciaEngineer.exe was created)    startup screen   licences fetched   SCIA's answer *
empty profile, first start (00:44)                        21.0           33.9 - 34.9      False (31.6 s)
second empty profile, first start (00:53)                 21.9           27.1 - 28.0      True (64.0 s)
that profile again, same process (00:54)                   2.2            7.7              True (26.9 s)
filled profile, new process (00:48)                        2.2            6.7              True (27.5 s)
real profile (00:50, notice not answered)                  2.2            16.0             (stopped at the notice)
* seconds from the call to RunSCIAEngineer
```

- So the limit is close: licences at 28 s passed, at 34.8 s SCIA gave up. Not "the first start in a
  process" (a new process with a filled profile started in 29 s), and not expired tokens (they are fetched
  at every start and are valid for an hour).
- The limit covers SCIA's start up to about its licence check, not what comes after: a licence notice
  waiting for an answer does not count. In the real profile at 00:50 `RunSCIAEngineer` had still not
  answered 115 s after the call while the notice waited (stopped there), and in check 3 below the second
  start got its notice 80 s after launch and was ready anyway.
- Disposing the environment of a start SCIA gave up on took 0.14 s ("Failed calling ESAAppQuit function",
  then it returns); a new environment in the same process starts normally after that.
- In the empty profile SCIA used its default licence choice, which includes two editions the owner
  deselected (SEN.ED.FUN.EN_002, SEN.ED.STA.EN_003). So the "licence choice file unchanged" checks in the
  verify documents of v0.3.23 and v0.3.24 said nothing: SCIA never read the owner's file in those runs
  (v0.3.19's panel check ran in an empty profile too, but with SCIA stubbed and no such check).
- The owner's own `~/.llsm/mcp.log` (May to mid-November) holds 15 launches, all fine. The three or four
  slow starts of 2026-11-25 in the real profile (docs/verify/calc-run.md) left no logs: whether they were
  the same limit is not known.

## What changed

- `src/llsm/scia/session.py`: `_start_scia` reads `RunSCIAEngineer`'s answer. On False it reads SCIA's own
  reason (its OpenAPI `ErrorRepository`, "Error 0: Msg: ... Ex: ..."), logs "SCIA's start failed after N s
  (try i of 2): <reason>", disposes that environment, stops the SCIA processes it left (from the
  session's own ledger only) and starts again, at most `_START_TRIES` = 2 times. The 180 s HubServer wait
  is only reached after a True. After two failures: `SciaStartFailed`, measured text: "SCIA's start failed
  2 times, after about 31 s each; SCIA said "Server start timeout. SCIA Engineer Application must be
  terminated manually!". SCIA has to reach its licence check within about 30 s; a first start in a new
  Windows profile, a busy PC or a slow licence server can take longer. Try again; if it keeps failing,
  start SCIA once by hand and close it." Next to another SCIA that started nothing of ours there is still
  no retry. A session closed meanwhile starts no further SCIA (checked before every start, also right
  after the environment is made, which took 1.4 to 14.7 s). The session has `start_tries` and `ready`.
- `src/llsm/scia/autoclick.py`: `new_start()`, so the licence notices of a second start are seen again.
- `src/llsm/scia/tools.py`: `launch_scia` adds `second_start: true` when that call needed the second start.
  Tool descriptions and instructions unchanged.
- `src/llsm/home.py`: `llsm_home()`, the folder in `LLSM_HOME` or else `~/.llsm`, used by every module that
  kept state there (panel, tool server supervisor, credentials, diagnose, dialog pictures, the SCIA process
  ledger, the start model). A test checks that no other module builds `~/.llsm` itself.
- `tests/unit/conftest.py`: the unit tests set `LLSM_HOME` to a temp folder. Importing the panel had opened
  `panel.log` and `chat.log` in the owner's real `~/.llsm` and copied all test output into them (seen at
  01:16 on 2026-12-11); after this change a full test run left that folder untouched.

## Results

| # | Check | Result |
|---|---|---|
| 1 | Unit tests | PASS: 730 passed (was 716); the tool-list comparison untouched |
| 2 | A start SCIA gives up on, made on purpose | PASS: SCIA gave up after 32 s, the second start began 4.6 s later, ready after 64.1 s in total, `start_tries` 2, nothing left after close. Again on the final reviewed code: ready after 66.9 s, the log quoting SCIA's reason, nothing left |
| 3 | A normal start in the real profile | PASS for the fix, and a finding: SCIA's own start gave up after 32 s without anything provoked; the second start was ready after 160.6 s in total (its licence notice came 80 s after launch) |
| 4 | Both starts given up | PASS (second attempt): the plain message after 72.3 s, nothing left. The first attempt could not hold the second SCIA suspended; it started and was ready after 65 s. After the review the message carries SCIA's own reason: run again, message after 72.5 s with "Server start timeout ...", nothing left |
| 5 | Real panel, Claude Code route, real profile, `LLSM_HOME` temp | PASS: SCIA started on the first try; 45,0 kNm and 1,673 mm, then after "Maak de overspanning 8 m en reken opnieuw." 80,0 kNm and 5,25 mm, SCIA's numbers both times (turns 120.5 s and 37.2 s) |
| 6 | Licence choice | PASS: `UserSelection.json` md5 94b1db7d98386aa3310cba977ec73f36 and `UserSelection` 7e0c2f0fbc7cfc118101a2293f81e14c before and after every check (backup kept in the t750 folder) |
| 7 | Nothing left | PASS: no SCIA, ESA_XML or tool-server process, port 8765 free, `Documents\LLSM demo` unchanged (28 files), the real `~/.llsm` untouched by the checks |
| 8 | The final reviewed code | PASS: 730 unit tests; the launch tool on real SCIA with its first start made to fail answered `ok` and `second_start: true` (ready after 65.8 s), a second call answered without it, the closed session reported not ready, nothing left; the real panel on the Claude Code route again 45,0 kNm / 1,673 mm and 80,0 kNm / 5,25 mm, SCIA on the first start; licence choice, demo folder and the real `~/.llsm` unchanged |

How the checks ran: `session_probe.py` starts a `SciaSession` (the product's own class, this branch) with
the real `USERPROFILE`, `LLSM_HOME` in a temp folder and `LLSM_ANSWER_LICENCE_NOTICES=1` (the licence notice
shows at every start on this PC; answering it left the choice unchanged on 2026-11-25 and here). A failed
start is provoked by suspending `SciaEngineer.exe` the moment it appears, for 40 s: SCIA's start call then
returns False after 32 s, the same answer as in the measured failures. The panel check is
`t740\panel_numbers.py` without its `USERPROFILE` override, with `LLSM_HOME` instead.

```
check (seconds from start())          try 1 gave up   try 2 launched   ready / message   tries
2  first SCIA suspended                    32.9            37.5            64.1 ready        2
3  normal start, real profile              46.3 *          50.8           160.6 ready        2
4  both SCIA suspended                     32.9            37.3            72.3 message      2
* SCIA's environment took 14.7 s to create in this check (1.4 s in the others), then SCIA gave up after 32 s
```

## Known and open

- **Why SCIA was slow in the real profile at 01:21** is not known: its startup screen came 24 s after the
  process instead of 2 s, as in an empty profile. Measured once; the retry covered it.
- **A slow start can still take long:** in check 3 the second start waited 80 s for its licence notice
  (not counted by the limit, see above), 160 s in all. Two tries can still both miss the limit; the
  message then says so, with SCIA's own reason.
- **The licence notice is answered only with `LLSM_ANSWER_LICENCE_NOTICES=1`.** Without it the tool waits
  for the engineer, as before.
- **Older slow starts** (2026-11-25, docs/verify/calc-run.md; the pilot, docs/verify/phase2-pilot.md): no
  logs are left, so whether SCIA gave up the same way is not known.
