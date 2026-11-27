# Independent behavioural QA: preregistration

Preregistered 2026-11-27, before any analyzer binary existed and before QA heard any analyzer output. Thresholds below are fixed. Changing one after a run means a new preregistration entry with the reason, and the old verdict stays on record.

## What is under test

- **Interface (black box):** `pitch-analyze RECORDING.wav` writes `{"duration": s, "cues": [{"kind", "start", "end", "confidence"}]}` to stdout and exits 0; on error it writes to stderr and exits 1. Kinds seen in source: `laughter`, `shout`, `pause`, `emphasis`, `rising_pitch`. QA reads only this interface; product source was checked once, only for the CLI contract.
- **Binary locations, in order:** `/Users/baranozmen/Documents/ChatGPT/pitch/plugin/bin/pitch-analyze`, then a binary handed over from `/Volumes/disk1/Projects/pitch-wt/speech`. QA does not build product code.

## Three separate layers, reported separately

| Layer | Question | Evidence that counts |
|---|---|---|
| **Speech accuracy** | Does the analyzer detect laughter and shouting on externally labelled audio, without firing on ordinary or merely loud speech? | `qa/run_eval.py` against the reserved sets below. |
| **Offline UI/hook integration** | Do cues bind to the right words in the prompt that reaches Codex, and survive or drop correctly when the text changes? | Cases I1-I4: scripted runs of the plugin's hook with fixture audio and transcript, no live mic. |
| **Human desirability** | Would Baran want the annotation in this prompt? | Not measured by any script here. It needs his rating on real dictations (H1). A pass on the other two layers says nothing about it. |

## Speech-accuracy cases (run by `qa/run_eval.py`)

A clip counts as a hit if it has at least one cue of the given kind anywhere. Each verdict is reported with k/n and a Wilson 95% interval. With n=16, any single verdict has a wide interval; QA reports it as a screen, not as a measured rate.

| ID | Set | Labels from | Pass if |
|---|---|---|---|
| C0 | all clips | n/a | every clip: exit 0, valid JSON, `duration` within 50 ms of ffprobe, `0 <= start <= end <= duration`, `0 <= confidence <= 1`, kind in the known set |
| L1 | ESC-50 `laughing`, folds 4-5 (16) | ESC-50 annotators (Piczak 2015) | `laughter` cue in >= 12/16 |
| L2 | Mini LibriSpeech dev-clean-2, first utterance of 16 speakers | read audiobook speech (no laughter by construction; QA spot-listens to confirm) | `laughter` cue in <= 1/16 |
| G1 | L2 clips peak-normalised to -0.5 dBFS | same | `shout` cue in 0/16 |
| G2 | L2 clips +12 dB over that, limited to -0.5 dBFS | same | `shout` cue in <= 1/16 |
| G3 | G1 + G2 (32) | same | `laughter` cue in <= 1/32 |
| S1 | shouted utterances, held-out speakers (>= 10) | corpus's own per-utterance shout label | `shout` cue in >= 80% |
| S2 | the same words, ordinary voice, same speakers | same | `shout` cue in <= 10% |
| S3 | shouted/ordinary pairs | same | shout on the shouted twin and none on the ordinary twin in >= 75% of pairs |

**Gain cases (G1-G2)** test the commonest false positive: loudness is not shouting. A shout detector that is really a level meter fails G2.

**Shout corpus rules.** The label must say the speaker shouted (vocal effort), not an emotion. Excluded as shout evidence: TESS and CREMA-D (emotion labels), RAVDESS "strong intensity" (emotional intensity, not shouting), Japanese "shouted speech" sets until their labelling protocol is read, and Expresso `projected` style (projection to a distant listener, not shouting). Each manifest row must carry `label_evidence` (where in the corpus documentation the label is defined); `qa/fetch.py` refuses rows without it. Speakers come only from the held-out list in `qa/reserved.md`. **Status:** no verified corpus yet, so S1-S3 report NOT RUN.

## Integration cases (offline UI/hook)

These need the plugin's hook entry point and are run with fixture transcripts plus fixture analyzer JSON, so they test binding, not detection. Each is NOT RUN until the hook exists.

| ID | Case | Fixture | Pass if |
|---|---|---|---|
| I1 | **Duplicate phrase misbinding** | transcript "no wait, do it again ... no wait, ship it", word timings for both "no wait"; `shout` cue covering only the second occurrence | the annotation attaches to the second "no wait" (by time), never to the first, and never to both |
| I2 | **Duplicate phrase, laughter** | "that's great" said twice, `laughter` cue overlapping the first only | annotation on the first occurrence only |
| I3 | **Edited prompt, cue text deleted** | cue on "delete the branch"; user edits the prompt and removes that phrase before sending | no orphan annotation remains and no annotation moves onto neighbouring text |
| I4 | **Edited prompt, text changed elsewhere** | cue on "right now"; user edits an earlier sentence only | annotation stays on "right now"; delivered prompt equals the edited text plus annotations, byte for byte outside the annotations |
| I5 | **Analyzer failure** | analyzer exits 1 or times out | the prompt is still delivered, unannotated, and the failure is logged; no partial or stale cues from the previous recording |

## Human desirability

| ID | Case | Pass if |
|---|---|---|
| H1 | 20 real dictations by Baran, blind A/B (annotated vs plain prompt), order randomised | Baran prefers or is indifferent to the annotated version in >= 14/20, and marks no annotation as wrong in meaning. Run only with him; no proxy rater. |

## How a verifier runs it

```sh
cd /Volumes/disk1/Projects/pitch-wt/qa
python3 -I qa/fetch.py                       # one time; ~130 MB into ~/Library/Caches/Pitch/qa, pinned in lock.json
python3 -I qa/run_eval.py --bin /Users/baranozmen/Documents/ChatGPT/pitch/plugin/bin/pitch-analyze
```

Add `--shout-manifest FILE.csv` to `fetch.py` once a verified shout corpus exists (columns `pair_id,speaker,condition,path,source,licence,label_evidence`). Output goes to `~/Library/Caches/Pitch/qa/runs/<UTC>/report.md` and `results.json`, which record the binary's sha256 and every source revision. Exit 0 means every criterion that ran passed; NOT RUN is never a pass. Audio stays in the cache, not in git (ESC-50 is CC BY-NC 3.0, Mini LibriSpeech CC BY 4.0).

## Observations log

Results go here only from a run on a named binary sha256.

- 2026-11-27: cache fetched, 64 cases (16 laugh, 16 speech, 32 gain). Pins: ESC-50 `33c8ce9eb2cf0b1c2f8bcf322eb349b6be34dbb6`; dev-clean-2.tar.gz sha256 `176ec501490eced2d6c1f89f4f0ddc7dfe799e649e5322f8ba49fe3ff50c8012`. Harness self-test with a stub that flags every +12 dB clip as shout: G2 FAIL 16/16, exit 1, as designed (harness check only, not product evidence).
- 2026-11-27: no binary at either location; source only (`speech/Sources/PitchAnalyze.swift`). No runs. Shout corpus unresolved, see `qa/reserved.md`.
