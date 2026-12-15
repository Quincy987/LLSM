# Verification: changing factors in the engineer's combinations of a saved model

Date: 2026-12-15. Geert's wish (mail 2026-11-24): "Kun je in alle BGT-frequente belastingcombinaties de
combinatiefactor van belastinggevallen {x} t/m {x} aanpassen naar {x}?" Reading the factors was built and checked
against SCIA's own printed report (`docs/verify/model-contents.md`). This is the writing half: tools
`combination_factors_preview`, `combination_factors_apply`, `combination_factors_status`, CLI `llsm combinations`.
Built in three gated steps; each gate passed.

## Decision

- A combination written under the name of an existing one **is** that combination: SCIA keeps it (same own id,
  no second record).
- Its "Load cases" rows are replaced **by position**. Writing only the changed rows corrupts it. So LLSM always
  writes every entry of the combination, in the order the file holds them, with the type as read.
- SCIA rebuilds its own copy `<name>.1` from the changed combination. LLSM never writes the copies.
- Only Envelope and Linear combinations (SCIA types 0..3) are changed. An EN code combination is refused: SCIA
  applies its own factors there, and what a coefficient means inside it is not measured.
- A write goes to a new file version (`<model>_llsm-NN.esa`) and is read back. `ok` comes only from that read.
- Factors are written as the shortest text that reads back as the same number (`0.676`, `0.30000000000000004`),
  never rounded: `number()`'s nine decimals would change an untouched factor such as 1/3.
- Load cases are referred to by name with an id that is not in the document. Each case gets one such id for the
  whole update, so the same id never stands for two cases when combinations list their cases in another order,
  and no reference id equals the id of an object written (over 1000 distinct cases in one update is refused).

## Step 1: spike on a fixture (`phase0/combination_edit/spike.py`)

The fixture is a copy of `kademuur_kaal.esa` (SCIA 24, 6 load cases, 11 combinations of the kademuren app). Five
combinations with known factors on BG1..BG3 were added: LLSM-EU (Envelope - ultimate), LLSM-ES (Envelope -
serviceability), LLSM-LU (Linear - ultimate), LLSM-LS (Linear - serviceability), LLSM-EN (EN-SLS
Characteristic), plus result classes holding them. Written in 69.5 s. SCIA added `.1` copies of the four Envelope
and Linear ones at once, and no expansion of the EN one.

Each experiment ran on its own copy of the fixture. "Other changes" compares every other combination, the result
classes and everything else the reader reads.

| Experiment | Sent | Read back | Time, peak memory |
|---|---|---|---|
| E1 all rows | LLSM-EU, all 3 rows: 0.7, 0.676, 0 | factors exact; own id 1564 before and after, one record; `LLSM-EU.1` holds 0.7, 0.676, 0; no other changes | 32.1 s, 715 MB |
| E2 only the changed row | LLSM-LU, one row: BG2 0.7 | **BG2 0.7, BG2 1.5, BG3 1.2**: row 0 (was BG1 1.35) overwritten, rows 1-2 kept. A case twice, BG1 gone. The `.1` copy holds BG2 0.7, BG3 1.2 | 32.0 s, 625 MB |
| E3 type left out | LLSM-ES with no Type | type kept (Envelope - serviceability), factor exact, copy follows | 31.9 s, 714 MB |
| E4 all four types | EU, ES, LU, LS in one update; 0.7, 0.676, 1.35, 0 mixed | all 12 factors exact, types kept, ids kept, every `.1` copy rebuilt with the new factors; 31 records before and after; no other changes | 34.6 s, 662 MB |
| E5 control: a new name | LLSM-NEW | added (new id), with its `.1` copy; nothing else changed | 36.5 s, 662 MB |

The fixture itself was unchanged after every run (SHA-256).

**Proof by calculation.** The kademuur copy calculated, but SCIA could not write its results export ("Error while
creating XML outputs", exit 9, twice). So the proof ran on the demo deck with traffic cases
(`brugdek_llsm-01.esa`: a plate on columns C1..C4, from the template that carries the XML results export).
- Three combinations on BG1 (self weight) and two traffic positions: P-LU (linear ULS) and P-EU (envelope ULS),
  both 1.35 / 1.5 / 1.2, and P-ES (envelope SLS) 1.0 / 0.8 / 0.5. Each got its own result class.
- The edit changed P-LU and P-EU to 0.9 / 0.7 / 0.676 and P-ES to 1.0 / 0.7 / 0.
- Both versions were calculated (LIN, 74 s and 75 s) and N was compared in the four columns against a result
  class per load case. Results:

| | Linear: N = sum of factor x N of each case | Envelope: every value is the permanent case plus a subset of the variable cases, each with its factor |
|---|---|---|
| before the edit | 4 of 4 columns exact (e.g. C1 -459.95 / -455.79 kN) | 8 of 8 |
| after the edit | 4 of 4 exact with the new factors (C1 -247.49 / -244.72 kN) | 8 of 8 |

SCIA calculates with the factors LLSM wrote. The envelope check is weaker than the linear one (each value
belongs to the set the rule allows), but every value moved to the new factors.

## Step 2: a copy of bridge N01 (770 MB)

The copy is `phase0/xml_route/work/geert_brug_n01/edit/` (the local copy copied again; the original's SHA-256 is
unchanged). The test: BG06-1 .. BG06-18 to 0.7 in the six own "BGT-freq*" combinations (Envelope -
serviceability, 47 or 49 cases each), each written whole.

| | |
|---|---|
| SCIA's batch tool | Succeeded, **101 s**, peak memory 556 MB |
| Output | 753.2 MB (source 769.5 MB); 28 stored result sets and 5 engineering reports, the same counts as before |
| Changed factors | 108 of 108 are 0.7 |
| The other entries of the six | 178 of 178 unchanged |
| Other combinations, classes, everything else | unchanged; 68 combination records before and after, no name twice |
| SCIA's copies | the six `.1` copies hold the new factors |
| Read back | 70.7 s; a second read gives the same contents (41.1 s) |

So no size limit is needed. On this model a write plus read takes about 3 minutes, just inside one tool call's
4 minutes of waiting. The apply tool therefore runs as a job (`combination_factors_status` when it is not done
in time), the way a report print does.

The file keeps the results stored before the change. Whether SCIA shows the changed combinations with the new
factors without recalculating is **not checked**, so the tools say to recalculate before using them.

## Step 3: the tools

- **`combination_factors_preview`** writes nothing. It shows:
  - per combination, every factor old -> new, in runs ("BG06-1 .. BG06-18 (18): 0.8 -> 0.7");
  - the combinations of the selection that hold none of the cases, or already have the factor;
  - the ones refused, and why;
  - SCIA's copies, counted;
  - a `note` when the cases now have different factors (N01: 1.0, 0.8 and 0.64);
  - when nothing matches, the names in the model.

  Nothing is cut: 2000 factors in one preview is tested.
- **`combination_factors_apply`** runs the preview first, then writes in a job and waits up to 4 minutes for it.
  It reads the new file back and fails (`_FAILED.esa`, with the differences) when any of these is not true:
  - each changed combination holds exactly the planned entries and its type;
  - SCIA's copies hold them too;
  - every other combination, the result classes, cases, groups, supports, hinges and loads are unchanged.
- **Refused:**
  - EN code combinations;
  - a combination read by name only;
  - a combination holding a case twice;
  - two combinations sharing a name;
  - a factor outside 0..10;
  - an untested SCIA version;
  - SCIA running, or the file open elsewhere.
- **A file saved by SCIA 19.1** is written like the bedding and traffic tools write it (SCIA 24's batch tool),
  with a warning that an older SCIA may not open the new file.
- **Selection** reuses `model_contents`' rules: names, globs and ranges for cases; name and kind for
  combinations. On N01 "frequent" is part of the name, not the SCIA type: `kind="frequent"` finds only EN-SLS
  Frequent. The tool description and the instructions say to use `name='BGT-freq*'`.

Checks of the tools:
- `llsm combinations fixture.esa --cases BG2..BG3 --factor 0.7 --name "LLSM-*" --write` on a copy of the
  fixture: ok, 8 of 8 factors, no other changes, 37 s.
- The bridge again through the final code (`llsm combinations ... --cases "BG06-1 t/m BG06-18" --factor 0.7
  --name "BGT-freq*" --write`): ok, 108 of 108 written, SCIA's 6 copies read back, no other changes; write 66 s,
  142 s in all.
- Live test `tests/live/test_combination_factors_live.py`: on a copy of the demo deck it writes through the
  apply function, reads back the two combinations and their copies, and calculates. The linear combination's
  column forces equal 1.35 x self weight + 0.7 x each traffic case. Passed in 129.6 s.
- Unit tests: `tests/unit/test_combination_factors.py`.

## Through the chat

In the LLSM panel itself (Claude Code backend, the one tool server, a fresh chat, `LLSM_MODEL_DIRS` at the
bridge copy's folder, `LLSM_HOME` at an empty folder), Geert's question and one answer:

| Message | What the chat did | Time |
|---|---|---|
| "Kun je in alle BGT-frequente belastingcombinaties de combinatiefactor van belastinggevallen BG06-1 t/m BG06-18 aanpassen naar 0,7? Het gaat om model_ontwerpwijzigingv3.esa." | `combination_factors_preview` (name `BGT-freq*`, cases BG06-1..BG06-18): a table of the six combinations, old -> new (gr1a 1.0; gr2 and gr1a situatie 1/2 0.8; gr2 situatie 1/2 0.64; all -> 0.7, 108 factors). It said the factors differ now, asked whether all should become 0.7, and wrote nothing | 16 s |
| "Ja, overal 0,7." | `combination_factors_apply`: a new `model_ontwerpwijzigingv3_llsm-02.esa`, read back. It reported 108 factors, SCIA's 6 copies rebuilt, nothing else changed, the original untouched, and to recalculate in SCIA | 31 s |

- In the panel, the bridge's write and read-back took about 16 s each. In the spike they took 101 s and 71 s:
  that run read the 770 MB file from a cold disk.
- The file the chat wrote was read again apart from the tool: in the six combinations and their six copies,
  216 factors are 0.7, all 3088 other entries are unchanged, and the result classes and load cases are the same.
- The SHA-256 of the bridge copy and of the original local copy is unchanged.
- No SCIA, ESA_XML or tool server was left running.

**Again with the final code (after the review, commit d72735a):** the same two messages gave the same preview (18 s) and a new `model_ontwerpwijzigingv3_llsm-03.esa` (31 s), reported as 108 of 108 factors, SCIA's 6 copies rebuilt, nothing else changed. Read apart from the tool: 216 factors at 0.7 (combinations and copies), 3088 other entries unchanged, result classes, supports and loads the same; both bridge files' SHA-256 unchanged; nothing left running, no error in the server's log.

A first run gave the same preview and the same result, but said SCIA's copies had **not** been checked: the
result did not mention them, so the chat hedged. The apply result now names the copies it read back
(`copies_read_back`, `checked`). Run 2 above is with that change. Screenshots:
`Documents\LLSM demo\LLSM-combinaties-N01-aanpassen-{gesprek,voorbeeld,klaar}.png`.

## Not verified / not done

- EN code combinations: refused, not measured.
- Whether SCIA shows combination results with new factors without recalculating.
- Adding a case to a combination, or removing one: not offered (the change is to factors that exist).
- New combinations (docs/12 §1): still a proposal.
