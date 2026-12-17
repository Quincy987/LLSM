# Verification: copying a pile in a saved model

Date: 2026-12-16. Geert's wish (mail 2026-11-24, docs/14-wishes.md): two piles at {x}, {y} "met dezelfde lengte,
doorsnede, beddingen en opleggingen", "scharnierend … zodat ze enkel een axiale kracht opnemen". Tools
`pile_copy_preview`, `pile_copy_apply`, `pile_copy_status`, CLI `llsm pile-copy`. Built behind a spike gate
(`phase0/pile_copy/spike.py`); the gate passed on the demo deck. Both real models on this computer are refused.

## Decision

- A copy is the source member moved sideways so its head (its end with the higher z) lands on the target x, y: the
  same length, direction (a raking pile keeps its rake), head and toe level, section and layer. With it come copies
  of the line supports on the member (beddings), the point supports in its two end nodes, and its hinges. Loads on
  the pile are not copied; the preview names them.
- All of it is written in **one** ESA_XML run (nodes, member, point supports, hinges, line supports): the new objects
  refer to each other by their ids in the update; the section and the layer, which exist, by name.
- **Connection.** A new head that lies inside a horizontal plate (in its plane, clear of its edges) is connected
  by SCIA itself; the plate's internal node is not needed. A head outside every plate is not connected. So a target whose
  new head does not lie inside a horizontal plate is refused; on a plate's edge or in a wall it is refused too
  (not measured). A model with openings in plates is refused: LLSM does not read where they are, so a head could
  lie in one.
- **The check after writing compares each new record with its source record, byte for byte.** A copy may differ
  only where it holds ids (its nodes, its own id) and coordinates; one source number may stand for two things (a
  member's id equal to a node's), and -0.0 written back as 0.0 is the same number. Every node, member, plate,
  support, hinge, line support, layer and cross-section that was in the model must be unchanged record for record
  (plates, layers and sections were measured unchanged by a copy), the rest of what the contents reader reads equal, and SCIA's object log must count exactly the objects added. Anything else
  marks the file failed. So whatever the copy could not carry over (a property the XML cannot write) shows here,
  named, instead of a silently different pile.
- **Deny by default.** A model holding data SCIA keeps per member that LLSM can neither attribute to a member nor
  copy is refused: sections on members, point supports on members, rigid arms; a model whose members carry
  buckling data is refused for what was measured on the real models ("Real models: the routes measured"). A source whose
  member type is not the one XML writes (the u32 at 26 below: column, beam) is refused before writing: the copy
  would come out a general member. A source pile with a bedding whose position LLSM does not read, or a support or hinge not read whole, is refused. Also refused: no or
  more than 50 targets, a target over 5000 m (a value in mm), a head or foot within 1 mm of an existing node, a pile
  touching an existing member or another new pile, a horizontal member, an untested SCIA version, a member record
  in a layout not measured.
- New names follow the source's: its prefix with the next free number (on the fixture C2 -> C5, P2 -> P5,
  Sn2 -> Sn5, LLSM-LS1..3 -> LLSM-LS4..6); a hinge or bedding named after its pile is named after the copy
  (LLSM-H-C2 -> LLSM-H-C5). No existing name is reused. `hinged=true` adds a head hinge (rotations about y and z
  free) to a copy of a pile that has none at its head; a pile that has hinges keeps them.

## The fixture

`phase0/pile_copy/spike.py fixture <brugdek_llsm-01.esa>`: the demo deck (plate D1 6 x 4 m, 0.3 m, C20/25 at z 0 on
columns C1..C4, section `column_d400` (D 400 mm), layer `Laag1`, 1 m from their feet Q1..Q4 at z -1 to their heads
P1..P4 at the plate's corners; fixed supports Sn1..Sn4 in the feet; 143 free surface loads of traffic). Column C2
(6, 0) got a head hinge `LLSM-H-C2` (ux, uy, uz, fix rigid; fiy, fiz free; 58 s) and three beddings
`LLSM-LS1..3` from its foot: 0-0.3 at 1e6, 0.3-0.7 at 3e6, 0.7-1.0 at 6e6 N/m2 (Y and Z, as the bedding tool
writes them; 27 s). All read back as written; Sn2 was already in its foot.

## Gate

| Step | What | Result |
|---|---|---|
| G1 route A | ESA_XML exports a member's rows | Not available: an export needs an XML IO document holding model tables, which these models do not have (docs/09, phase 0) |
| G1 route B | Nodes P5 (3, 2, 0) and Q5 (3, 2, -1), member C5 Q5 -> P5 with `column_d400`, support Sn5, hinge on C5's end, then three beddings on C5 | Succeeded (24 s + 26 s); every object read back as written |
| G2 | C5's record against C2's | Equal length (1013 bytes); the 11 bytes that differ hold the node ids, the member's own id and the x, y of its ends: the same 11 bytes in which C1 and C2 of the deck differ. So the copy has C2's section, layer and every other property |
| G1 in one run | C6 (copy of C1, which has no hinge, with a head hinge added), C7 (copy of C2), C8 (copy of C2 at (8, 2), outside the plate) with their supports, hinges and beddings | Succeeded in 28 s; 7 members, 14 nodes, 7 point supports, 4 hinges, 9 line supports; the beddings refer to the members by their id in the update and are stored on the right members |
| G3 | LIN + results export (as the move's live test) | see below |
| G4 | The head hinge added to C6 | Stored as written (end, rotations free); head moments 0 |

**G3.** Column forces at the feet (N in N; self weight BG1 and traffic case `LLSM-ML TS L1A 01`):

| Model | Copy at | N in the copy, BG1 / traffic | Sum of N at the feet, traffic | Head moments of the copy |
|---|---|---|---|---|
| fixture | - | - | -202 500.0 | - |
| A: C5, no internal node | (3, 2) | -107 746 / -27 834 | -202 500.0 | 0 / 0 |
| B: C5, the plate rewritten with P5 as internal node | (3, 2) | -107 746 / -27 834 | -202 500.0 | 0 / 0 |
| C: C6, C7 inside, C8 outside | (1.5, 1), (4.5, 1), (8, 2) | C6 -67 966 / -69 938; C7 -67 502 / +23 563; C8 -2 620 / 0 | -202 500.0 | 0 / 0 |

- A and B give the same forces to the last digit: SCIA connects a node lying in the plate without the internal
  node. C8, outside the plate, carries nothing of the traffic (0) and under self weight only its own weight: it is
  not connected. The traffic total stays 202.5 kN: the load is shared by the new piles, not lost or doubled.
- Under self weight the total grows by the new piles' own weight less what their beddings take (the beddings are
  sprung in Z too, as the bedding tool writes them).

## Where a member record names its section and layer

A member record holds four bytes 0xFF followed (offsets from them) by 0x0000 at 8, 1 at 14, 4 at 22 and 2 at 30;
the layer's own id is the u32 at 18 and the section's at 34. Found by writing members with a second section and on
a second layer (`spike.py refs`) and checked on the kademuur (32 piles, `CS6  staal`, layer `Fundering`) and on
N01 (24 piles `Funderingspaal`, 2 `Funderingspaal2`, beams `Draagbalk`, layer `Laag1`): one occurrence per record,
pointing at real sections and layers. The u32 at 26 is 2 on N01's piles, 1 on its beams and 0 on every member
written through XML: probably the member's type (column / beam), which the XML definition cannot write. Records are
1013 bytes on the deck, 1065 on the kademuur, 1049 to 1529 on N01.

## The tool

- Preview on a copy of the fixture, C2 to (3, 2) and (1.5, 1): the source as read (1.0 m, head (6, 0, 0), section
  `column_d400`, layer `Laag1`, 3 beddings, Sn2 at the foot, the head hinge), new piles C5 and C6 with nodes P5/Q5
  and P6/Q6, supports Sn5/Sn6, hinges and 3 beddings each, heads inside D1.
- Apply on that copy: written in 26 s; the check found the copies equal to their source apart from ids and place
  (2 piles, 2 supports, 2 hinges, 6 beddings), nothing else changed. (A first run was marked failed by the check
  itself: on this deck the member C2 and its head node P2 both have id 2, and the check let one number mean one
  thing only. Fixed; the written file then passed.)
- Refusals through `llsm pile-copy`: a head at (8, 2), outside the plate; a target 0.5 mm from C2's head (coincides
  with a node, touches C2).
- Live test `tests/live/test_pile_copy_live.py`: preview, apply and check of C2 to (3, 2), then both files
  calculated: the copy carries load in both cases, its head moments are about 0, the traffic total is unchanged, the
  source's hash is unchanged. Passed in 204 s on the spike's fixture and in 277 s with the fixture built from the
  deck in a temporary folder; after the code reviews again in 200 s and 244 s.
- Unit tests `tests/unit/test_pile_copy.py`: plan and every refusal, new names, a raking pile, the XML, the byte
  check, and a check that fails on purpose (a bedding missing, a bedding with another stiffness, a head 1 cm off,
  another member changed, one object too many).

## Real models: refused

Both refuse at the preview for the same reason: **every member carries SCIA's buckling data**, which LLSM can
neither read per member nor write.

- Kademuur with beddings (`kademuur_kaal_llsm-01.esa`, a copy in `phase0/pile_copy/work/kademuur`): 32 x buckling
  data of members (one per pile).
- Bridge N01 (the copy under `phase0/xml_route/work/geert_brug_n01`, read only): 28 x buckling data of members.

**Measured with the refusal bypassed, on the kademuur copy only** (pile S4 to (1.5, 3.5), not through the tool):
written in 68 s, and the check marked it failed, rightly:
- the copy's member record is 821 bytes where S4's is 1065: S4 holds data the XML does not write;
- its foot support differs from S4's in one byte (a setting the support writer does not reproduce);
- SCIA's object log counts **0 buckling data afterwards where there were 32**: writing a new member through ESA_XML
  removed the buckling data of every member in the model. That alone keeps such models refused;
- one more object of a code setup table (`CodeECNew.16.00.EP_CompositeSetup_MemberCheck`, 48 -> 72).

N01 was not written. Its piles also carry the member type "column" (above) and records of 1293 bytes, so a copy
would fail the check in the same way.

What would lift it: a way to write a member with its buckling data and type (a definition file holding those
columns; none of the definition files on this computer has them), or SCIA's own copy (the GUI, or the OpenAPI on a
model it opened), each measured the way the gate was.

## Real models: the routes measured (2026-12-17)

Three routes to copy a pile of a model whose members carry buckling data, each measured on a copy of the kademuur
(pile S4 to (1.5, 3.5), the pile tool's own plan and check, the refusal bypassed in `phase0/buckling/spike_b.py`
and `spike_b2.py` only) on the same three things the first bypass failed on: the copy's member record against its
source's, the buckling data of every member, and nothing else changed. The kademuur's piles are general members
(type 0), so its gap is not the member type. Sources read only, their SHA-256 unchanged.

| Route | What was written | Member record | Buckling data | Rest of the model | Verdict |
|---|---|---|---|---|---|
| B3: write as now, SCIA's calculation remakes the buckling data | the copy through the batch tool (34 s), then LIN (56 s) | 821 bytes where S4's is 1065, before and after the calculation | removed by the write (32 -> 0); after LIN all 32 with their old content and the copy with one equal to S4's | one byte of the foot support differs; SCIA's code setup table 48 -> 72 | fails: the record |
| B1: the batch tool with the member's "Type" column | as B3, with SCIA's own column `{7ACE87D0-...}` from `Configuration/Metadata/1D_Member_meta.xml`, value 2 and value 100 (column) | 821 bytes, type still 0 in both runs: the column is accepted without an error and ignored | as B3 | as B3 | fails: the record |
| B2: SCIA's OpenAPI on a copy opened by path | a section of the same name, two nodes and the pile pushed through the ADM as the chat builder pushes (status Ok), saved | every one of the 32 existing members rewritten (1065 -> 1101 bytes); the new one 857 bytes, type 0 (the spike did not set the ADM's type: its generic enum wrapper was not found from Python) | all 32 removed | both sections rewritten, a new layer `LayerADM` and a new material; generated loads 10 -> 0 | fails on all three |

- **What the 244 bytes are** (S4 against its copy, after the calculation): a block of 227 bytes the copy lacks,
  holding a GUID, S4's own x and y (1.31, -1.1) and settings, a GUID of 17 bytes before it, and flags at two
  places. A member drawn in SCIA carries them; the batch tool writes a member without them.
- **Control for B2:** opening the copy through the OpenAPI and saving it, with nothing pushed, changes nothing but
  that code setup table (48 -> 72). So the push itself rewrote the members and sections.
- **Definition files:** besides SCIA's metadata, all 186 definition files under `C:\Development` (this repo, its
  worktrees, VIKTOR's) and SCIA's own two were searched for the member type's GUID, the buckling settings' GUID and
  "buckl": none has them (only this spike's own probes). SCIA's metadata names the member's buckling
  fields ("System lengths and buckling settings", "Material and no. of parts", ...): not tried, since the batch
  tool ignored the plainer "Type" column.
- **Buckling data themselves** are no longer the problem: one record per member, made by SCIA's calculation from the
  member's length, section and material (`docs/verify/model-move.md`, "Buckling data after a calculation").

**Verdict:** no route passes, so a model whose members carry buckling data stays refused, now with what was
measured: "the piles of this model were most likely drawn in SCIA: its members carry SCIA's buckling data (32 x). On
both real models measured such piles hold data LLSM cannot write (on the kademuur a block with the pile's own place,
on bridge N01 the member type column), and SCIA's OpenAPI rewrote every member when a pile was added; so a model with
buckling data is refused. The buckling data themselves are not the problem: SCIA's next calculation makes them for a
copy too". N01 was not written (no route passed on the kademuur). What would lift it: a way to write a member
with that block (SCIA's own copy in its window, or an OpenAPI call that copies an existing member), measured the
same way.

**The refusal through the command line and the chat (this code).** `llsm pile-copy` on copies of the kademuur (S4
to (1.5, 3.5)) and N01 (S1 to (5, 5)): refused (exit 1) with the text above, 32 x and 28 x. In the LLSM window, "Kun
je in kademuur.esa een paal toevoegen op x = 1,5 en y = 3,5, met dezelfde lengte, doorsnede, beddingen en
opleggingen als paal S4?" was refused in 16 s with that reason (its last clause then read "a copy would not be the same pile"), nothing written, and the chat suggested copying S4 in
SCIA itself. The live test `tests/live/test_pile_copy_live.py` on the deck passed again (261 s). The kademuur's SHA-256 unchanged. Screenshot:
`Documents\LLSM demo\LLSM-knikgegevens-3-paal-kademuur-geweigerd.png`.

**Verify run, final code.** The first chat run with the refusal above read its first sentence the wrong way round
("the buckling data are not carried over properly"). The refusal now leads with what was measured and ends with
"the buckling data themselves are not the problem"; asked again, the chat said the piles were most likely drawn in
SCIA, that LLSM cannot write the block with the pile's own place, and that SCIA makes the buckling data at its next
calculation. `llsm pile-copy` refuses the kademuur with that text (exit 1); the kademuur's SHA-256 unchanged.

## SCIA's own copy (2026-12-17)

The question: can LLSM have SCIA copy an existing pile itself, without driving its window? Measured in
`phase0/scia_copy/spike.py` (work in gitignored `phase0/scia_copy/work`) on a copy of the kademuur
(`kademuur_kaal_llsm-01.esa`, SHA-256 `754c78be...` unchanged), pile S4 to (1.5, 3.5).

**What can be called without a window (A1).** Of SCIA's managed interfaces only these run a SCIA command:
`IEnvESAApp.ExecuteCommandClsid(id, params, out)`, `ExecuteCommandString(name, params, out)`,
`ExecuteCommandString_Hide(name, params, out)`, and `AdmToAdmServiceWrapper.CommandESA` (OpenAPI). Nothing in
`EnvESA80` or `SCIA.OpenAPI` copies, clones or selects an object; the data server (`IEnvESADataServer`) walks containers and
objects, locks, deletes and adds an empty container. The OpenAPI's member has no copy either (its ADM push of a new member was measured before: every
member rewritten).

**SCIA's commands (A2, A3).** SCIA's own command list (`Configuration/Commands.xml`) has Copy
(`CMD.MODIFY.COPY`, id `1E487579...`), Multicopy (`CMD.MODIFY.MULTICOPY`, `573C48DF...`) and Move, and for selecting:
select all, deselect all, load a stored selection, by working plane, by mouse, by cut-out. None takes a parameter:
the 32 commands with a parameter string are focus, web pages, tutorials and snapping. No command selects one object
by name or id.

**Each candidate in LLSM's own hidden SCIA** (a fresh start per candidate, the copy opened by path, every SCIA
window recorded and none clicked, saved only when every call returned; each file compared with a control save of
the same copy):

| Candidate | What SCIA did | File against the control |
|---|---|---|
| control: open and save | — | (the control: only SCIA's code setup table 48 -> 72 against the source, all 32 buckling records the same) |
| Copy, nothing selected | returned "succeeded" in 0.4 s, no dialog | nothing changed |
| select all, by id | "Error - CommandId not found!" | nothing changed |
| load selection, by id | "Error - CommandId not found!" | nothing changed |
| select all by id, then Copy by id / by name / hidden, with "1.5;3.5;0" | select all not found; Copy "succeeded" at once, no dialog | nothing changed |
| select all by id, then Multicopy | as above | nothing changed |
| select all **by name** then Copy by id; select all hidden by name then Copy hidden by name | both "succeeded" in 0.1 to 0.5 s, no dialog | nothing changed |
| select all by name, then **Multicopy by name** | the call did not return in 120 s: SCIA opened its dialog "Meerdere kopiën" (number of copies 4, distance vector x 0, y 5, z 0 m, "Kopieer add. gegevens", OK / Annuleren) and waited | not saved; SCIA stopped |

So selecting works by name but only for everything; Copy returns at once and changes nothing; Multicopy, the one
command that came close (its dialog has an option "Kopieer add. gegevens", copy additional data, which should bring
the beddings and supports along; not tried), is a dialog that needs the number of copies and the vector typed in. Typing into SCIA's window is outside what LLSM
does (it only answers its own SCIA's known questions with a button), and selecting S4 alone could not be called at
all.

**Verdict: the gate does not pass.** No route was built. The pile copy's refusal of a model whose members carry
buckling data now also says "SCIA's own copy commands cannot be run without its window (Copy returned at once and
changed nothing, Multicopy waits for a dialog filled in, and only 'select all' can be called)". N01 was not tried (no
candidate passed on the kademuur).

**Through the tool and the chat (this code).** Unit tests: 923 passed. Live tests `tests/live/test_pile_copy_live.py`:
2 passed in 309 s (the deck's copy as before; the kademuur refused with this text, its SHA-256 unchanged).
`llsm pile-copy` on copies of the kademuur (S4) and N01 (S1): refused (exit 1), 32 x and 28 x. In the LLSM window,
"Kun je in kademuur.esa een paal toevoegen op x = 1,5 en y = 3,5, met dezelfde lengte, doorsnede, beddingen en
opleggingen als paal S4?": refused in 12 s, nothing written. The first run's answer said the buckling data hold the
data LLSM cannot write; the refusal now says "the member record of such a pile (not its buckling data)", and asked
again the chat said so, named the OpenAPI and SCIA's own Copy and Multicopy, and advised copying S4 in SCIA itself. After
the review the refusal was split into sentences; asked once more (12 s) the chat said the same and added that the
buckling data are not the problem, and to check after a copy in SCIA that the beddings and supports came along.
No SCIA, ESA_XML, panel or tool server left; no error in the server's or the panel's log; the kademuur's and N01's
SHA-256 unchanged. Screenshots: `Documents\LLSM demo\LLSM-paal-scia-kopie-{1-geweigerd,2-multicopy-venster}.png`.

What would still lift it: an engineer copies the pile in SCIA with Multicopy and "Kopieer add. gegevens" (SCIA's own
route; whether it brings everything along was not measured); or a decision to let LLSM fill SCIA's dialog in its own hidden SCIA (window driving, which LLSM
does not do now), with a way to select one member; or SCIA's plug-in interface (`RunPlugIn`, not measured here).

## Through the chat

In the LLSM panel itself (Claude Code backend, the one tool server, a fresh chat, `LLSM_MODEL_DIRS` at a folder
holding a copy of the fixture named `brugdek.esa`, `LLSM_HOME` at an empty folder; driver
`phase0/geometry/panel_demo.py`). Geert's full sentence is not on file, only the quoted parts, so the request was
written from those:

| Message | What the chat did | Time |
|---|---|---|
| "Kun je in brugdek.esa twee palen toevoegen op x = 3, y = 2 en op x = 1,5, y = 1, met dezelfde lengte, doorsnede, beddingen en opleggingen als paal C2? Ze moeten scharnierend aan de plaat vastzitten, zodat ze enkel een axiale kracht opnemen." | `pile_copy_preview`: C2 as read (1.0 m, `column_d400`, `Laag1`), C5 at (3, 2) and C6 at (1.5, 1), each in plate D1 with 3 beddings (1e6 / 3e6 / 6e6), the fixed foot support Sn5 / Sn6 and the head hinge LLSM-H-C5 / LLSM-H-C6. It added on its own that the head hinge passes normal and shear force but no moment, and asked once; nothing written | 26 s |
| "ja" | `pile_copy_apply`: a new `brugdek_llsm-01.esa`; it said every copy was read back and compared with C2, nothing else changed, the original untouched, and to calculate again | 64 s |

- The file the chat wrote was read again apart from the tool: members C5 (3, 2, -1) -> (3, 2, 0) and C6
  (1.5, 1, -1) -> (1.5, 1, 0); nodes P5, Q5, P6, Q6 there; Sn5 and Sn6 in the feet, all rigid; hinges LLSM-H-C5 and
  LLSM-H-C6 at the ends, fiy and fiz free; three beddings on each new member equal to C2's (0-0.3 at 1e6, 0.3-0.7
  at 3e6, 0.7-1 at 6e6); the old members, supports, hinges, beddings, the 138 free surface loads and the load cases
  unchanged.
- The SHA-256 of the fixture, of its copy and of the copy the chat used is unchanged, and so are those of the
  kademuur and N01 originals and of the demo deck.
- An earlier run of the same two messages named the copied hinges LLSM-H-C3 and LLSM-H-C4 (the prefix with the
  next free number), which read as C3's and C4's: a hinge or bedding named after its pile is now named after the
  copy.
- No SCIA or ESA_XML was left running and the tool server's and panel's logs hold no error. The panel itself did not
  close when the driver asked (as on 2026-12-15); its processes were stopped by hand after 6 minutes. The driver now
  arms its hard stop before it asks the panel to close, and stops everything itself once its report is written; a
  run with one question after that ended by itself 24 s after the answer, with nothing left and port 8765 free.
- Screenshots: `Documents\LLSM demo\LLSM-palen-kopieren-{voorbeeld,klaar}.png`.

**Again with the final code (after the reviews, commit 866aef6), on a fresh copy of the fixture:**
- `llsm pile-copy brugdek.esa --like C2 --at 3,2 --at 4.5,1 --write`: ok in 31 s, 2 piles, 2 supports, 2 hinges,
  6 beddings checked against C2, nothing else changed. Read apart from the tool: C5 and C6 in place, Sn5 / Sn6
  rigid in their feet, LLSM-H-C5 / LLSM-H-C6 at their heads, three beddings each equal to C2's, the rest unchanged.
- Refused with exit 1: a head at (8, 2) and at (-1.5, 2) (outside the plate), the kademuur (32 x buckling data),
  N01 (28 x buckling data).
- The same two chat messages in the panel: the preview in 26 s (it said the copied head hinge frees the moments
  but not the shear, so the piles do not carry axial force only), the new file after "ja" in 62 s, reported as 2
  piles, 2 supports, 2 hinges and 6 beddings checked. Read apart from the tool: as above. All hashes unchanged; the
  driver ended the panel and its server itself; no SCIA, ESA_XML, tool server or port 8765 left; no error in the
  logs.

## Not verified / not done

- Any real model of the gemeente: both on this computer are refused; three routes measured and SCIA's own copy
  commands tried, none passes (see "Real models: the routes measured" and "SCIA's own copy").
- SCIA's plug-in interface (`IEnvESAApp.RunPlugIn`): not measured.
- SCIA's member buckling fields from its metadata as XML columns: not tried (the plainer "Type" column was ignored).
- A pile whose head lies on a plate's edge, in a wall, or on a beam: refused, not measured.
- A model whose results export fails (the kademuur) cannot be calculated here; the calculation was measured on the
  deck only.
- Line supports with another layout than the bedding tool's (X or rotations sprung, other systems): the check after
  writing would report them; not seen.
- SCIA 19.1 files: the version is accepted, but the copy was only run on SCIA 24 files.
