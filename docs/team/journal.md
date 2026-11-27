# Pitch team journal

Scribe-owned. Append-only, newest entry last. Each entry is stamped with `date -u` run immediately before writing.
Labels: **[observed]** = scribe verified with a command it ran; **[reported]** = told to the scribe by PM/orchestrator, not independently verified.
No private transcripts, recording ids or user content are recorded here.

## 2026-11-27T05:20:12Z — Kickoff

### Team and worktrees [observed: `git worktree list`, `git log` per worktree]

| Lane | Worktree | Branch | HEAD at kickoff |
|---|---|---|---|
| main checkout | ~/Documents/ChatGPT/pitch | master | 6090b56 (workspace instructions) |
| alignment engineer | /Volumes/disk1/Projects/pitch-wt/align | claude/pitch-align | 6090b56, no own commits |
| integration engineer (Flow) | /Volumes/disk1/Projects/pitch-wt/flow | codex/pitch-flow | 6090b56, no own commits |
| scribe | /Volumes/disk1/Projects/pitch-wt/scribe | claude/pitch-scribe | 6090b56 |
| acoustic engineer | /Volumes/disk1/Projects/pitch-wt/speech | codex/pitch-speech | 6090b56, no own commits |
| PM/UX | /Volumes/disk1/Projects/pitch-wt/ux | codex/pitch-ux | 04588be (product outcomes + independent usability tasks; adds docs/product.md, 27 lines) |

UI designer: dispatched [reported]; no dedicated worktree observed at 05:20Z.
Lane-to-worktree mapping is inferred from branch names; confirm at next resume.

### Goal [reported]
Pitch: a local audio-context plugin for Baran. Baran wants a fully functioning system when he wakes; he delegated the internal-vs-Flow choice to the team.

### Kickoff order [reported]
1. Primary research before staffing: Anthropic multi-agent research system write-up; Anthropic "Demystifying evals"; GOV.UK Service Manual moderated usability testing; Hämäläinen et al., CHI 2023 (LLM-generated synthetic user research data); Google SRE book, postmortem culture.
2. Roles staffed after research.

### Decisions
- **D1 [reported] Eval controls adopted.** An independent Claude review proposed blind correct / shuffled / absent audio-context controls, same-text paired recordings, and raw-vs-formatted transcript alignment. PM adopted all three.
- **D2 [reported] Capture assumption invalidated.** Initial hypothesis: a new microphone capture path is needed. Invalidated by evidence that Flow's local History already stores RIFF/WAVE audio blobs, including for entries from com.openai.codex. Scribe has not inspected the store (out of scope; private data). Status: hypothesis retired on reported evidence.
- **D3 [reported] Dispatch.** PM/UX, UI designer, acoustic engineer, integration engineer, alignment engineer dispatched.

### Status by type at 05:20Z
- Implementations: none observed (no code commits in any lane).
- Tests: none observed.
- Product docs: docs/product.md on codex/pitch-ux [observed].
- Hypotheses open: (H1) audio-context improves output vs. text-only, to be tested via D1 controls; (H2) Flow History blobs are sufficient input without new capture (D2).
- Users: no human usability sessions held. Any simulated users must be labelled simulated; none run yet.

### Open for next resume
- Evidence for D2 (lane, command, artifact) to move it from reported to observed.
- UI designer's location and output.
- First control-run results, with the verifier named.

## 2026-11-27T05:30:30Z — Mid-run checkpoint

Evidence read: `git worktree list`, `git log 6090b56..HEAD` per lane, and the main checkout's `docs/{audio,integration,product}.md`, `docs/team/research.md`, `align/README.md`. Commit times are +01:00 local.

### Roles (corrected) [reported]
- product_design: PM/UX + UI build.
- history: independent UI tester.
- qa: acoustic and hook QA.
- simulation: independent simulator.
- New lane: measured repeat contours.

Worktrees [observed] that are new since kickoff:
- `contour` (claude/pitch-contour): at the master merge 368314f, no own commits yet.
- `laughter` (codex/pitch-laughter): at cde6b71, no own commits.
- `qa` (claude/pitch-qa).
- `simulation` (claude/pitch-simulation).

No worktree is named `product_design` or `history`; the mapping of those roles to worktrees is unconfirmed.

### Event sequence [observed: git logs]
1. 06:19 ux `04588be`: product outcomes and usability tasks.
2. 06:21 simulation `8750e57`: team research, eval design, local plugin marketplace.
3. 06:23 ux `3dff646`: local waveform inspector and review bundles.
4. 06:24 align `2d84012`: local wav2vec2 CTC word timing.
5. 06:24 qa `8b5dd33`: preregistered behavioural cases and a black-box harness.
6. 06:24 flow `52397aa`: local cues attached to exact Flow dictations in Codex.
7. 06:25 speech `c327f95`: timed vocal-delivery measurement with calibration.
8. 06:25 simulation `af706cf`: cases, rubric and runner precommitted before any model call.
9. 06:25 qa `5d01bc1`: held-out cohorts A (first run) and B (sealed retest) reserved before any run.
10. 06:27 flow `82e36ac`: disputed words bracketed by uniquely aligned neighbouring phrases.
11. 06:27 align `4317011`: non-destructive setup and a disconnect-safe daemon.
12. 06:24–06:29: master merges ux, flow, speech, flow and align, ending at `368314f`.
13. 06:29 ux `36529f6`: playback status preserved after interrupted cues; this is the candidate fix for the "playback blocked" finding (not merged at 05:30Z).

Uncommitted work at the time of reading: qa has `qa/hook_cases.py` and `qa/run_sne.py`, simulation has `simulations/results/`, and master has `scripts/` plus a modified `.gitignore`.

### Findings
- **Repeated "this" (real WAV, 14.6 s).**
  - [reported] The acoustic analyzer returned no discrete cues.
  - [reported] The local CTC aligner found three exact "this" words.
  - [observed] The aligner's 315,471,520 parameter count is in `align/README.md` (`pitch-align --info`).
  - Meaning: the words were located, but there is no delivery signal yet for repetition. The new contour lane owns this.
- **"sheesh" recreation (real).**
  - [reported] The event was localized between words at 21.18–21.88 s and labelled `shout`.
  - Baran described the original interaction as laughing.
  - The clip's true label is **unknown**; neither label is claimed here. Status: the label is a hypothesis to test, not a result.
- **Public dev cases (SNE-Speech, ESC-50).**
  - [observed] `docs/audio.md`: a shouted sentence with a same-speaker reference was detected 4/4. Isolated shouted sentences with calibration disabled were detected 0/4. Normal speech and amplified normal speech gave 0/4 false shouts. Laughs were detected 3/3, cough/clap controls gave 0/2 false laughs, and silence gave no cues.
  - [reported] Apple's classifier alone missed eight shouted takes; the file does not state that count.
  - These cases informed the detector, so they are development results, not a generalization test. QA's sealed cohorts exist for that.
- **Codex versions.**
  - [observed] `codex --version` on PATH = 0.166.0.
  - [reported] The desktop bundle is 0.171.0-alpha.13; no desktop binary was found at the paths the scribe checked.
- **Install vs activation.**
  - [reported] The desktop runtime lists Pitch as installed but untrusted.
  - [observed] `docs/integration.md` says trust is a separate step (Review hooks / Settings → Hooks) and must be checked per surface.
  - A normal trusted release is **pending**.
- **UI bug.**
  - [reported] The independent UI tester found a false "playback blocked" message when seeking during startup.
  - The UI engineer is fixing it (candidate `36529f6`), and the tester owns the retest. Not closed.

### Status by type
- Implementations: analyzer, Flow→Codex hook, aligner, inspector UI, all merged to master [observed].
- Tests: dev-set table in `docs/audio.md`; align smoke/disconnect/setup-safety tests and `tests/flow/test_hook.py` exist [observed as files; the scribe did not see pass results].
- Hypotheses: repetition is detectable from contours; the "sheesh" label; whether audio context helps output (D1 controls, not run yet).
- Users: no human sessions. Simulation cases are precommitted and unrun as of `af706cf`.

## 2026-11-27T05:57:22Z — Meaning-stage checkpoint and retrospective

Evidence read: `git log 368314f..master` (master `ecbb998`, 79 files changed), `git worktree list` (16 worktrees), and master's `docs/team/{independent-qa,host-eval,native-qa,simulations}.md` plus `docs/{meaning,personal-meaning}.md`. Commit times are +01:00.

**Merge status [observed]:** my attempts to merge master into `claude/pitch-scribe` were refused by the permission layer in this non-interactive session. Master already contains every scribe commit up to `0dd0ded` (via merge `719d373`), so the merge would be a fast-forward. This entry was written from master's content read through `git show master:<path>`.

### Roles and lanes [observed: worktrees and commit subjects; role owners reported]
- **Building:**
  - ux/product_design: PM/UX + UI, the Mac app and its transcript view.
  - speech: acoustic analysis.
  - flow: the Flow→Codex hook.
  - align: word timing.
  - contour: repeated-word contours.
  - laughter: a conversational laughter detector.
  - meaning: the voice-reading candidate.
  - feedback: speaker-confirmed labels.
  - focus: at master, no own commits.
- **Checking:**
  - qa: acoustic + hook QA.
  - nativeqa: native app QA.
  - hosttest: real-host receipts.
  - simulation: independent simulator.
  - voiceeval: frozen meaning tests.
  - The independent UI tester (history) has no worktree I could find.

### What changed since 05:30Z [observed: commits]
1. **06:30 QA run 1 (`c310f61`).**
   - Without calibration, shout recall was 0/21.
   - With calibration, loud ordinary speech tripped the shout detector, working like a loudness meter.
   - A corrective brief went to the lead.
2. **06:30 oracle-cue simulation (`c0ecbaa`).** The run was 5 cases × 3 conditions × 4 reps, labelled SIMULATION; no human took part.
3. **06:33–06:44 word contours (`992fd8b`, `38a4ab0`, `2aa0ff2`).** Repeated words get measured delivery, with pitch tracked across voiced frames and transcript anchors.
4. **06:35 installed runtime (`2d626ce`, `9730270`).** A local runtime was installed, with calibration bound to its microphone, plus a Finder-launchable Mac app.
5. **06:35 → 06:43 real-host receipt (`758da66`, then retest `6299525`).** These are blinded Codex runs with real detector output.
6. **06:38 native QA (`3a0500a`).** Verdict: PASS on the native surface, driven through macOS accessibility, with 3 minor defects; browser rendering is unverified.
7. **06:39–06:40 delivery (`9f1cf42`, `2fd8d90`, `310edcf`).** Sustained effort is now separated from microphone gain, and laughter is placed between words.
8. **06:44 QA run 2 on the production CLI (`da1ad0b`, sealed cohort B).** Verdict: **does not pass.**
   - Fixed: gain-only false shouts dropped from 5/21 to 0/20.
   - Still failing: calibrated shout recall is 9/20, against a preregistered bar of ≥80%.
9. **06:47 speaker-confirmed intent (`82a6098`).** An optional "What I meant" label is attached to each cue.
   - Labels are stored locally and match only the exact recording and span.
   - They are kept visibly separate from inferred cues.
   - **No automatic training:** labels feed only an `eval` export. This is reported intent, consistent with the docs.
10. **06:49 voice-reading candidate (`65814a0`).** Offline Pipecat Voice Reader rc6 tiny int8 (14,150,616 bytes, pinned sha256), with a static reply policy.

### Independent sign-offs [observed]

| Item | Verifier | Verdict |
|---|---|---|
| Acoustic shout/laugh, sealed cohort B | qa | FAIL on shout recall; PASS on laughter (16/16) and false-positive limits |
| Native app | nativeqa | PASS on the native surface, 3 minor defects |
| Host behaviour with cues | hosttest | Shuffled context followed 12/12; 0/18 conversation replies mentioned laughter |
| Oracle-cue simulation | simulation | A correct cue helped 1 of 5 cases; SIMULATED only |
| Playback-blocked UI bug | history | **Retest not found in git**; status unknown |
| Human desirability (H1: 20 blind A/B dictations) | Baran | **Not run** |

### Still running [reported]
- Frozen voice-meaning tests: the voiceeval holdout was frozen at `7c6a242` before any model output [observed]; no results yet.
- Learned vocal-effort model: running.
- Production trust: the trust step has been explained to Baran, and the team is waiting for his informed yes. Isolated review and QA used the normal interface. Activation on the shared runtime has not happened.

### Retrospective
- **Synthetic vs human evidence.**
  - Every quality signal so far is machine-scored: public corpora, model participants, blind model scorers, and Codex probes.
  - The only human-desirability test (H1) has not run.
  - The simulation showed that its own "goal met" metric mostly measured artifacts of the simulation.
  - The Sonnet and Haiku scorers disagreed on a strict clause.
  - Lesson: simulated runs are good at finding broken scripts and easy cases. They cannot stand in for the speaker's verdict.
- **Same words, different meaning.**
  - The transcript alone cannot separate a laugh from a shout from a tired voice.
  - The "sheesh" clip was labelled shout by the system and described as laughing by the speaker.
  - Shuffled-cue controls on the same transcript showed that the host model adopts whatever cue it is handed.
  - That is why speaker-confirmed labels were added. They are the only ground truth for a speaker's own intent, and they are exact-match so one label never spreads to a similar take.
- **The cost of cues believed uncritically.**
  - The host followed shuffled cues 12/12, including claiming a laugh in a recording that has none.
  - Shuffled replies were as confident as real ones.
  - Early context blocks turned chats into audio-direction tasks in 4/5 conversations.
  - A wrong cue is therefore worse than no cue: it confidently rewrites the meaning.
  - Mitigations in place:
    - cues are worded as measurements, not motives;
    - confirmed and inferred cues are kept separate;
    - the shout recall failure is disclosed;
    - activation waits for Baran's informed yes.

### Transfer rehearsal
Results are recorded in the next entry, once the run returns and has been verified.

## 2026-11-27T05:58:03Z — Transfer rehearsal of the generic playbook

(Corrected stamp: the first version of this heading was not taken from `date -u`.)

- **What actually ran [observed]:**
  - One fresh Claude Haiku subagent, with no conversation context.
  - Its only input was the playbook file (v0.1 plus the mid-run lessons) and an unrelated hypothetical product: a local CLI that extracts totals from receipt photos.
  - Read-only, one file read, about 18 s; cost well under 1 USD.
  - It is same-vendor and not human, so it is *independent of this session*, not of Anthropic models.
- **What was simulated:**
  - The product, its personas, and every number in the output.
  - The output left unknowns as `<placeholders>`, did not invent people or results, and tagged simulated users `SIMULATED`.
  - Its release note said no human users were tested.
- **How I checked the output [observed]:**
  - All four quotes it cited exist verbatim in the playbook.
  - It filled every brief field, wrote a PASS row and a FAIL→feedback→retest row, and wrote a truthful release note.
- **Gaps it found, fixed in playbook v0.2:**
  - The lane list was Pitch-specific.
  - There was no UI-state mapping for a CLI.
  - It was unclear whether OCR counts as "model quality".
  - There was no step for products that cannot recruit humans.
- **Also added to v0.2:** an evidence ladder, a section on context that a downstream model will trust, and two release anti-patterns.
- **Not tested:** whether a human team, or a non-Anthropic model, can run the playbook unaided.

## 2026-11-27T06:25:35Z — Release and close of the run

Evidence read:
- `git merge --ff-only master` fast-forwarded this lane to `c1aca10` (QA run 3 on the frozen effort head).
- `git log ecbb998..master`: 21 commits, newest last at 07:22 +01:00.
- `git for-each-ref` plus `merge-base` found three lanes not yet in master: `claude/pitch-landing` (`8892348`), `claude/pitch-voiceeval` (`7c6a242`) and `codex/pitch-focus-workflow-qa` (`f92771d`).
- The files linked below, read on master.

**This entry ends the timeline. No new experiments are recorded.**

### Release
- **Installed version 0.3.1 [observed].** Source: `plugin/.codex-plugin/plugin.json` and `mac/Info.plist`.
- **Production consent [reported].**
  - Baran said "enable" after a plain-language explanation.
  - Only the Pitch command was reviewed, through Codex's official hooks screen.
  - Afterwards, a fresh hooks list showed it trusted, and the regular desktop runtime produced an actual model reply after a morning dictation.
- **Dictation shortcut [observed].** [README](../../README.md) states left Control + left Command, as read from Baran's own installed Wispr Flow settings [reported].
- **Codex's built-in dictation [reported].** It supplied no raw recording, so Pitch depends on Flow History.
- **Latest live done-check: NOT a pass [reported].** The check found no Flow row, so the end-to-end path on Baran's own dictation has no receipt from that check.

### Final evidence
| Claim | Status | Source |
|---|---|---|
| Learned shout detector, frozen head, RISC panel with reference: sensitivity 32/32; false positives on normal speech 2/32 | observed | [independent-qa.md](independent-qa.md) run 3; `qa/evidence/run3-risc-panel-d755db1d.json` |
| Harvard English ordinary sentences: 4/24 misclassified | observed | [effort.md](../effort.md) external negative control; [audio.md](../audio.md) original rule |
| RISC is Japanese read speech | observed caveat | independent-qa.md run 3 |
| Whole-window laughter + events, held-out Buckeye: 43/48 between words, 2/7 while speaking, 0/48 ordinary | **reported**; not in a committed file I found | [laugh/README.md](../../laugh/README.md) has the earlier held-out rows (best 30/48, 1/7, 0/48) |
| Native app: accessibility permissions let the first screen open; label set/clear and clipboard tested through a real-model + pasteboard fixture; final click in the native GUI **unverified** | observed (commit `49cc5ec`: "native UI unverified") | [native-qa.md](native-qa.md) |
| Quoted-word renderer, built after correctly stressed audio got the same natural reply as text alone | observed commits `881cf6f`, `da389a4` | [focus.md](../focus.md) |
| Explicit-check task, 10 untouched same-text pairs: correct cues 8/20 right, 2 wrong, 10 abstained; text alone 20 abstained; swapped cues 0 correct | **reported**; prereg pinned in `f92771d`, not yet in master | `qa/focus-workflow/preregistration.md` on that branch |
| 24-record dialogue diagnostic: no consistent general advantage, after the reviewer fixed secret-backstory scoring and found an inconsistent judge on identical answers | **reported** | none found in git |
| Host followed shuffled cues 12/12 (earlier stage) | observed | [host-eval.md](host-eval.md) |
| Human desirability, blind A/B by Baran | **not run** | independent-qa.md (H1) |

### Final role roster [roles reported; lanes observed]
| Role | Lanes | Independent sign-off |
|---|---|---|
| PM | lead session | release consent asked of Baran, not self-granted |
| UX/UI | ux, landing | history (UI tester), nativeqa |
| Audio/ASR integration | speech, flow, align, contour, laughter, focus | qa, hosttest, laughed-word QA |
| Semantic readout | meaning, feedback | voiceeval (frozen holdout), focus-workflow QA |
| Independent QA/eval | qa, nativeqa, hosttest, voiceeval, focus-workflow-qa | n/a; did not build what they tested |
| Simulated users | simulation | labelled simulated; never counted as human evidence |
| Scribe | scribe | only this file and the playbook |

### What understanding of meaning actually reached
- The system measures how words were said: effort, laughter location, stress on a specific word, and repetition contours.
- It places those measurements on verified words. The speaker can confirm intent, and confirmed labels are never used for automatic training.
- On same-text pairs, the only demonstrated benefit is narrow (reported): an explicit check with quoted words got 8/20 right with correct cues and 0 with swapped cues. The model abstained instead of guessing in 10 cases.
- In open dialogue there is no consistent advantage (reported).
- Meaning to the speaker is not yet shown: the human A/B is not run, and the last live check had no Flow row.

### Closing retrospective
- **Context only works when the task asks for it.** A natural reply ignored correct stress. An explicit, quoted-word check used it, and abstention protected against wrong guesses.
- **Shuffled and absent controls were the most informative tests of the run.** They exposed "believes any cue" (12/12) early, and confirmed later that swapped cues give 0 correct.
- **Scoring tools can be wrong too.** The scoring had a defect around a secret backstory, and a judge scored identical answers differently. Review the evaluator before trusting a null or a win.
- **Consent and receipts are separate gates.** Trust was granted and a real reply received. A later live check still failed to find its input, so done stays open.
