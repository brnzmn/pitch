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
