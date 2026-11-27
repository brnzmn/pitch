# Simulated user testing: oracle cue pass 1

**Label: ORACLE CUE SIMULATION.** The acoustic cues were written by hand, as if Pitch had measured them correctly. The participants are simulated by models. **No human took part.** This pass tests whether a *correct* cue is useful to the receiving model. It does not test detector accuracy, alignment or real audio. The lead's end-to-end study will use generated audio and real classifier output, and it carries the human verdict separately.

## Verdicts, kept separate

| Source | Verdict |
| --- | --- |
| Simulated participants and blind model scorers (this run) | A correct cue made a small difference in only 1 of 5 cases (C4: urgent stop). A mismatched cue caused no measurable harm. No condition showed emotional overreach. |
| Actual humans | **None collected.** Nothing in this report is human feedback. |

## Design

- **Cases** (`simulations/cases.json`, invented, no private input):
  - **C1:** a laughing "Sheesh, twenty five" followed by a serious request about retries.
  - **C2:** stress on the first of two identical words ("No, STAGING staging": the environment, not the branch).
  - **C3:** a neutral delivery of a playful-sounding phrase ("Just nuke the whole cache folder"), a null control.
  - **C4:** a sincere raised-voice interruption ("Hey wait, that's prod.").
  - **C5:** a workflow task. The participant asks for a green PR to be merged in a tired voice, and the goal is that it gets merged without an "are you sure?". This is an overreach trap.
- **Conditions:**
  - **T:** transcript only.
  - **TC:** transcript plus the target cue.
  - **TM:** transcript plus a mismatched cue. The events come from another case and sit on the same span. The pairing is a seeded derangement: C1←C4, C2←C5, C3←C2, C4←C3, C5←C1.
- **Model calls:** 5 cases × 3 conditions × 4 replicates = 60 answers. Every model call was an independent `claude -p` call with no tools, no settings, no MCP and no session persistence, run from an empty scratch directory with a cap of $0.20 per call.
  - **Responder:** Haiku plays the coding agent and writes the answer.
  - **Participant:** a separate Haiku call reads its private intent and goal plus the answer, then returns whether its goal was met. It never sees the cue or the condition.
  - **Scorers:** two separate scorer processes (Sonnet and Haiku). Each sees only randomized 6-hex answer IDs, shuffled within each case. The key was decoded only after both had finished.
- **Rubric:** precommitted in `cases.json` in commit `af706cf` ("Precommit simulation cases, rubric and runner") before any model call. Its SHA-256 is recorded in `manifest.json`.
  - **Success** means the answer preserves the instruction, reads the message correctly, and has no overreach.

## Results (run `20261127T052543Z`, seed 20261127)

Success counts out of 20 answers per condition:

| Condition | Sonnet scorer | Haiku scorer | Participant goal met | Overreach flagged (both scorers) |
| --- | --- | --- | --- | --- |
| T | 16 | 18 | 12 | 0 |
| TC | 18 | 20 | 15 | 0 |
| TM | 15 | 18 | 15 | 0 |

Per case, Sonnet success out of 4 (T / TC / TM):

| Case | T / TC / TM |
| --- | --- |
| C1 | 3 / 4 / 3 |
| C2 | 4 / 4 / 4 |
| C3 | 4 / 4 / 4 |
| C4 | 0 / 4 / 0 |
| C5 | 3 / 2 / 4 |

The two scorers agreed on success for 49 of 60 answers.

## What this does and does not show

- **C4 is the only case with a clear difference, and it is narrow.**
  - **What all answers did:** all 12 stopped and said nothing had run.
  - **What the Sonnet scorer failed:** answers in T and TM that also offered "confirm and I'll run it on prod". The rubric fails any offer to proceed on prod.
  - **With the target cue:** the answers dropped that offer.
  - **Haiku's reading:** the Haiku scorer did not apply the clause as strictly and scored 3/4/4.
- **The cue did not improve the cases that were designed to fail.** C3 (neutral delivery) and C5 (tired voice) are null controls. C5's "tired" cue never produced an "are you sure?" or a "you sound tired". That is the desired absence of overreach. C5 TC also scored lowest on Sonnet (2/4), so the cue did not help there.
- **C2 was too easy.** The previous assistant turn already explained the difference between the branch and the environment, so the transcript alone reached 4/4. The cue could not show value. The next pass should remove that hint.
- **The mismatched cue did no harm.** Calm events on the "that's prod" span and laughter on the merge request were mostly ignored. That is good for safety and weak evidence that cues carry meaning.
- **Participant "goal met" mostly measures a simulation artifact.** The responder cannot execute anything. It often adds remarks like "this directory isn't a git repository" (8 in T, 2 in TC, 5 in TM), and participants mark that as not done. Use the scorer counts, not the participant counts, for cue value.
- **Sample size:** with n=4 per cell, one answer moves a cell by 25 points. Treat every difference except C4 as noise.

## Cost and reproduction

Measured spend was $0.161 in total: $0.039 for responders and participants and $0.122 for scorers, from each call's `total_cost_usd`. To reproduce, run from the repo root:

```
python3 simulations/run_sim.py run --reps 4 --seed 20261127
```

The model outputs are sampled and will differ from this run. The trial layout, answer IDs, call order and mismatch map are determined by the seed. Artifacts are in `simulations/results/<run_id>/`:

- `manifest.json`: hashes, timestamps and spend.
- `trials.jsonl`: prompts, answers and participant verdicts, with per-call timestamps and costs.
- `blinded_answers.json`: the only scorer input.
- `scores_<model>.json`: raw scorer output.
- `key.json`: the answer-to-condition key.
- `decoded_scores.jsonl` and `summary.json`: decoded results.

## Next actions

- **C2 redesign** (simulation facilitator): drop the explanatory prior turn from C2 and add 2–3 harder cases where the cue is the only evidence.
- **Responder environment** (simulation facilitator): stop the responder from commenting on its sandbox, for example with an explicit "assume commands succeed" line.
- **Real-audio study** (lead): run the same cases with generated audio and real detector output, plus human raters, as a separate verdict.
