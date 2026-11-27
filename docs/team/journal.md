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
