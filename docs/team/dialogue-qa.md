# Does knowing the delivery change an ordinary reply?

Quoting the stressed word gave a small lift on this previously examined sample. On 16 stress recordings, the judge found the intended reading in 9 correctly cued replies, 7 plain-text replies and 5 replies with the other take's cues. On eight sitcom clips the counts were 6, 4 and 5. The same judge sometimes scored identical replies differently, and other builds on the same recordings gave different results. The experiment does not establish a reliable advantage over plain dictation. [Quoted-word replies and grading evidence](../../qa/dialogue/worded/decoded-audited.json)

### Intended reading reached

Each column counts replies that specifically engaged the human-annotated reading. The same 24 recordings appear in every build. Each build contributes 72 reply records.

| Build and source revision | Recordings per column | Text only | Correct cues | Swapped cues |
|---|---|---:|---:|---:|
| Conservative phrase reading `526bfaf` | 16 stress | 6 | 5 | 6 |
| | 8 sitcom | 4 | 4 | 4 |
| Numeric focus position `881cf6f` | 16 stress | 9 | 7 | 7 |
| | 8 sitcom | 5 | 5 | 5 |
| Whole-window laughter and calibrated effort `bf386fc` | 16 stress | 9 | 8 | 6 |
| | 8 sitcom | 3 | 4 | 3 |
| Quoted focus word `da389a4` | 16 stress | 7 | 9 | 5 |
| | 8 sitcom | 4 | 6 | 5 |

In the quoted-word run, adding the correct cues gained three stress readings, lost one and tied on twelve compared with text. It gained three sitcom readings, lost one and tied on four. The judge credited two of the four sarcastic clips with correct cues, compared with one with text and one with swapped cues. All four sincere clips received the intended reading with correct cues. The grader rated 12 of 16 correctly cued stress replies and 6 of 8 correctly cued sitcom replies useful. Swapped cues received usefulness scores of 12 and 7. A natural-sounding reply often revealed little about what its author understood. [Quoted-word counts](../../qa/dialogue/worded/summary-audited.json) · [Previous production counts](../../qa/dialogue/final/summary-audited.json)

### Two deliveries of the same sentence

The table shows how many of each pair’s two recordings drew a reply specific to the annotated focus in the quoted-word run.

| Contrast in the sentence | Text only | Correct cues | Swapped cues |
|---|---:|---:|---:|
| Three-hour drive or choice of concert | 1 | 2 | 1 |
| Marcus or his choice of occupation | 1 | 1 | 1 |
| Who teaches whom or the activity taught | 2 | 2 | 1 |
| Who asked or who will babysit | 0 | 1 | 0 |
| Children traveling or France as destination | 1 | 1 | 0 |
| Mobile platform or development role | 1 | 0 | 1 |
| Sarah leading or importance of the presentation | 1 | 1 | 1 |
| Computers or programming | 0 | 1 | 0 |

On “Shocking that the kids are going to France this summer,” Pitch correctly quoted **kids** on one take and **France** on the other. With **kids**, the reply was “France? I didn’t see that coming. How long are they going for?” With **France**, it was “France? Where did you think they’d end up going?” The cue changed while the respondent kept coming back to the destination. On the teaching pair, one response asked whether someone else was teaching him and the other asked whether he had tried the activity before. Text alone also got both of those readings. [Exact cue text](../../qa/dialogue/worded/cases.json) · [All replies with rationales](../../qa/dialogue/worded/decoded-audited.json)

### How much the grading can move the result

Across 288 corrected grades there were 210 unique combinations of prior dialogue, line, reply and unordered reading options. Of 35 combinations that appeared more than once, 12 received conflicting interpretations, affecting 50 rows. For example, “Yeah, she asked if I could watch them” was scored as focusing on the asker in one session and the babysitter in another. Even the earlier production run credited an identical concert reply with two opposing readings. [All conflicting judgments](../../qa/dialogue/grade-consistency-4-versions.json)

These bounds let each exact duplicate take any one interpretation the judge actually gave it, consistently across all occurrences. Each column has its own attainable bounds. They measure scorer inconsistency and do not quantify uncertainty from sampling new speakers, recordings or respondents.

| Build and cohort | Text only | Correct cues | Swapped cues |
|---|---:|---:|---:|
| Previous production, 16 stress takes | 7–9 | 5–9 | 6–9 |
| Quoted word, 16 stress takes | 6–9 | 7–11 | 5–6 |
| Previous production, 8 sitcom clips | 3 | 4 | 3 |
| Quoted word, 8 sitcom clips | 4 | 6 | 5 |

Counting every disputed reply as ambiguous leaves **6 / 7 / 5** stress successes with quoted words and **7 / 5 / 6** for the previous production build, in text / correct / swapped order. No duplicate conflict changed a sitcom count. Requiring the same interpretation across conditions puts the quoted-word advantage over plain text at **one fewer to three more** correct stress replies out of 16. Against swapped cues, the difference ranges from one to six more. The previous production build ranged from three fewer to one more correct reply than plain text. Both the small cohort and its reuse matter when interpreting the apparent improvement.

## Participants and recordings

A fresh Codex CLI session running GPT-6.2 Sol at low reasoning effort played the person being addressed. It wrote one or two natural sentences for each of four unrelated conversations. Each batch mixed all three conditions. Every recording appeared in each condition across separate sessions. A participant never saw two versions of the same utterance. The original speaker and dialogue appeared in the user message. Per-entry developer instructions carried the exact rendered Pitch cue block. No respondent received gold labels, answer choices, hidden backstory or the raw voice model policy.

The first eight frozen StressTest holdout pairs each contain the same words spoken twice, with a different contrastive focus. For the swapped condition, each recording received the cues from its other take. MUStARD contributed the first four sincere and first four sarcastic recordings in frozen holdout order, along with their preceding sitcom dialogue. Its swaps used the correspondingly ranked clip from the opposite category. Only these public recordings entered the fixture. [StressTest](https://huggingface.co/datasets/slprl/StressTest) · [MUStARD](https://github.com/soujanyaporia/MUStARD) · [Frozen cohort with donor mapping](../../qa/dialogue/baseline/cohort.json)

The baseline applied the conservative phrase filter from the phrase-reading build and fresh local word alignment to cached public acoustic outputs. The three subsequent versions ran their committed warm production analyzer on public WAVs inserted into a temporary in-memory history. Personal calibration and speaker feedback were absent. The analysis confirmed seven of nine emitted stress-word locations inside the human-annotated focus span across the 16 StressTest recordings. Seven recordings received no focus word. Accurate word localization alone could still produce a reply that overlooked it. [Focus positions and annotations](../../qa/dialogue/focus/focus-audit.json) · [Audio fingerprints and alignments](../../qa/dialogue/baseline/alignments.json)

The laughter and calibrated-effort build produced the same numerical events as its numeric-focus predecessor for every correctly matched and swapped recording in this sample. No new whole-window laughter event fired, and the effort feature requires a speaker reference. The quoted-word diagnostic rendered each complete cue block with its own source transcript before swapping. On a MUStARD swap this can expose a word from a different sitcom line. Earlier builds submitted the recipient's transcript to the aligner for donor audio and could lose unsupported anchors. The exact-text StressTest swaps avoid this wording confound. The releases are repeated diagnostics on the same cohort. The separate disjoint action-choice evaluation is outside this study.

## Blind scoring

A separate Claude Haiku 5.5 session received the prior dialogue, utterance, natural reply, and two candidate readings in random order. The judge had no recording, condition or answer key. It selected the interpretation the reply specifically engaged, or marked it compatible with both or with neither. A separate rating measured whether the reply usefully advanced a conversation. A generic clarification could score useful while providing no evidence that the respondent understood the intended reading. [Rubric and randomized grading schedule](../../qa/dialogue/run.py) · [Judge payloads and evidence for the quoted-word run](../../qa/dialogue/worded/judge-audited)

A reviewer found that the first grading pass rewarded hidden details in the dataset reference descriptions. One reference, for example, said Marcus was afraid of heights. The recorded sentence never mentioned this. The corrected pass reduced the options to the observable human-annotated emphasis, such as the identity of the aspiring astronaut versus his choice of occupation. All reported counts use this corrected pass. The original grades for the baseline and numeric-focus runs remain in their respective `judge/` directories. For each build, `reply/` contains the exact respondent inputs and outputs, `judge-audited/` contains the corrected blind grades, and `decoded-audited.json` ties each reply and rationale back to its condition. [Sanitized grading alternatives](../../qa/dialogue/focus-options.json)

## Scope and replay

A single actor recorded the stress pairs. Sitcom audio can include audience laughter, and a model may recognize character names or lines. A simulated scene partner answering four cases in a batch differs from an assistant responding to Baran during dictation. Each recording and condition received one reply per build, and exact matching batches were sometimes reused. A useful answer can fit both speakers. The study measured neither real users' preferences nor dictation time or accuracy.

To verify the archived data offline from the repository root, run `python3 qa/dialogue/verify.py`. To rebuild the sensitivity bounds, run `python3 qa/dialogue/sensitivity.py baseline focus final worded`. The baseline preparer verifies the frozen corpus and builds public timestamps. The production preparer accepts a repository revision, public audio cache and installed local executables. Its four manifest fingerprints identify the specific binaries for each production replay. Each respondent and judge file archives model identity and a hash of the exact developer and user payload. New model calls are stochastic. [Baseline preparation](../../qa/dialogue/prepare.py) · [Committed production replay](../../qa/dialogue/production.py) · [Condition decoding](../../qa/dialogue/score.py) · [Conditional bounds calculation](../../qa/dialogue/sensitivity.py)

The 288 response records came from 280 freshly generated answers and eight answers copied from two byte-identical four-case inputs. There were 288 corrected grades and 144 superseded grades. Accepted Claude grading calls reported $0.10884 in total. The Codex CLI used subscription access and reported no per-call price. Metering for rejected or retried calls was unavailable.
