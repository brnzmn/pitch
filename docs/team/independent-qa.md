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

### Run 1: first release, binary sha256 `1acaf853dbf8041dac3b002d85599d354879b41f869852ae5a79ca82316a26d8` (2026-11-27, 05:26-05:30 UTC)

Shout corpus: SNE-Speech cohort A (Spk5-12, 21 usable pairs; 3 skipped because the source shouted take already clips: Spk8_s7, Spk9_s6, Spk10_s6). Cohort B stays sealed. Gain-only = the normal take scaled to the shouted twin's RMS (+11.4 to +24.3 dB); 2 pairs had all three variants attenuated by the same amount to stay under 0.98 peak. Calibrated = `PITCH_NEUTRAL_REFERENCE` set to the speaker's own reserved normal sentence; uncalibrated = `PITCH_NEUTRAL_REFERENCE=""` (no default calibration file exists on this Mac). Controls were calibrated with Spk5's reference (cross-speaker) and, separately, with a different utterance of the same LibriSpeech speaker.

**Speech accuracy**

| Set (n) | shout, calibrated | shout, uncalibrated | other cues |
|---|---|---|---|
| SNE shouted (21) | 19 | **0** | emphasis 2 |
| SNE normal, same words (21) | 0 | 0 | none |
| SNE gain-only normal (21) | **5** | 0 | none |
| Ordinary speech, LibriSpeech (16) | 9 cross-speaker ref / 1 same-speaker ref | 0 | emphasis 4 |
| Ordinary, peak-normalised (16) | 9 cross / **5 same-speaker** | 0 | emphasis 5 |
| Ordinary, +12 dB limited (16) | 9 cross / **8 same-speaker** | 0 | emphasis 1 |
| Laughter, ESC-50 f4-5 (16) | 0 | 0 | laughter 16/16 both modes |
| Digital zero (1), -60 dBFS noise (1) | 0 | 0 | none |

Paired (shout on shouted and none on its normal twin): calibrated 19/21, uncalibrated 0/21. The two calibrated misses were Spk7_s7 and Spk11_s8. In Spk7_s7 the gain-only normal take was flagged as shout while the real shout was not.

Preregistered verdicts. Uncalibrated: C0, L1-L2, G1-G3 and S2 pass; S1 (0/21) and S3 (0/21) fail, so out of the box the release never reports a shout. Calibrated with the speaker's own reference: S1 (19/21), S2 (0/21) and S3 (19/21) pass. G1 (5/16) and G2 (8/16) fail on loud ordinary speech, and gain-only SNE normals are flagged 5/21: calibrated "shout" partly tracks level relative to the reference. Emphasis fires on 4/16 plain read sentences; it has no preregistered criterion, so this is an observation only.

**Offline hook integration** (`qa/hook_cases.py`, plugin at flow `52397aa`, run through the `hooks.json` command with a fixture Flow DB, stub analyzer/aligner and throwaway state): duplicate phrases I1, I2, I2b, I2c and I2d bind to the correct occurrence, including when the aligner drops one copy. Identical double take I6: no context. Edit removing the cued phrase I3: no context. Same-turn resubmit R1: identical context. Same turn with changed text R2, new turn with claimed text R3, and other session R4: no context. Analyzer exit 1 and junk JSON (I5a/b): exit 0 with no context. The release binary end to end through the hook (E1) delivers a shout cue when calibrated and none uncalibrated. **I4 fails as preregistered:** an edit elsewhere drops all context, by the product's documented fail-closed design. Whether that is desirable is a human call, not a defect.

**Human desirability:** not measured (H1 needs Baran).

### Corrective brief for the lead (from run 1)

1. Out of the box (no calibration file), shout recall is 0/21. Either ship with calibration as a required onboarding step, or make the uncalibrated detector fire on real shouts.
2. Calibrated shout must not be a level meter. Ordinary speech made louder trips it: same-speaker reference, +12 dB gave 8/16, and SNE gain-only gave 5/21. The calibrated decision needs to depend on more than loudness relative to the reference, such as spectral tilt or F1/F0 shift. Retest on sealed cohort B only after a changed binary, once.
3. A mismatched reference (wrong speaker or microphone) raises shout false positives on ordinary speech to 9/16. Calibration should be per microphone, or invalidated when the input device changes.

### Run 2: production CLI, binary sha256 `278bac1e0060c29e033c87bc558696e16a9aba2a3516f620ce6e4c143f65e996` (2026-11-27, 05:41-05:44 UTC)

Sealed cohort B (Spk13-20) was run once, with 20 usable pairs. Spk14_s6 and Spk19_s5 were skipped because the source shouted take clips; 3 pairs were attenuated together; gain-only added +6.5 to +19.2 dB. Criteria are unchanged from preregistration, and nothing was tuned. Modes:
- **Same-mic calibrated:** `PITCH_NEUTRAL_REFERENCE` = the speaker's own reserved normal sentence.
- **Uncalibrated:** `PITCH_NEUTRAL_REFERENCE=""`.
- **Product default (observation):** variable unset, so the binary used the auto-created mic reference already in `~/Library/Application Support/Pitch/calibration/normal.wav`. For SNE speakers that is a different speaker and microphone.

Ordinary-speech G controls were run with a cross-speaker reference (Spk13 s3) and with a same-speaker reference (that LibriSpeech speaker's last dev-clean-2 utterance). The CLI now also emits a `voiced` frame list on every clip; C0 still passes.

| Criterion | Same-mic calibrated | Uncalibrated | Product default |
|---|---|---|---|
| S1 shout recall >= 80% | **FAIL 9/20 (45%, CI 0.26-0.66)** | **FAIL 0/20** | 5/20 |
| S2 normal twin FP <= 10% | PASS 0/20 | PASS 0/20 | 0/20 |
| S3 paired >= 75% | **FAIL 9/20** | **FAIL 0/20** | 5/20 |
| SNE gain-only flagged (no threshold) | 0/20 | 0/20 | 0/20 |
| G1 peak-normalised ordinary, shout = 0/16 | PASS 0/16 same-speaker; FAIL 1/16 cross-speaker | PASS 0/16 | FAIL 2/16 |
| G2 +12 dB ordinary, shout <= 1/16 | PASS 0/16 same-speaker; PASS 1/16 cross | PASS 0/16 | PASS 1/16 |
| Plain ordinary speech, shout (no threshold) | 0/16 same-speaker; 1/16 cross | 0/16 | 2/16 |
| L1 laughter >= 12/16 | PASS 16/16 | PASS 16/16 | 16/16 |
| L2 / G3 laughter FP | PASS 0/16, 0/32 | PASS | 0 |
| C0 contract (uncalibrated, 64 clips) | | PASS | |
| Digital zero, -60 dBFS noise | no cues | no cues | no cues |

Calibrated shout recall per speaker: Spk13 0/3, Spk14 2/2, Spk15 3/3, Spk16 0/3, Spk17 2/3, Spk18 0/1, Spk19 1/2, Spk20 1/3. Emphasis still fires on 4/16 plain read sentences (observation only). The cohort A shakedown on this binary is not held-out evidence: calibrated recall 10/21, normal FP 1/21, gain-only 1/21, same-speaker G controls 0/16 on all three.

**Verdict, run 2: does not pass.** The loudness-meter failure from run 1 is fixed: gain-only goes from 5/21 to 0/20, and same-speaker calibrated G1/G2 from 5/16 and 8/16 to 0/16 and 0/16. The fix cost recall. Calibrated shout recall is 45% (run 1: 90% on cohort A), far below the preregistered 80%, and uncalibrated recall is still 0%. With the product-default reference (wrong speaker and microphone), 2/16 ordinary sentences are flagged as shouts. Laughter, contract and hook-side behaviour are unaffected.

**Remaining failures to track**
1. S1/S3 calibrated: shout recall 45% on held-out speakers, with three of eight speakers at 0. The fix for the gain false positives overshot.
2. S1/S3 uncalibrated: still 0%. This is moot only if the auto mic reference is guaranteed to exist before the first shout.
3. Mismatched reference (product default on another voice or microphone): 2/16 ordinary sentences flagged as shouts, and G1 fails. The auto reference must match the person and microphone that are dictating.
4. No held-out shout material remains (see `qa/reserved.md`). A run 3 needs a newly sourced corpus.

### Run 3: frozen effort head, model sha256 `d755db1ddf2cbaa7538176cc43feb2151060c0f59b1482a52f27308d2a860259` (2026-11-27)

The panel was pre-reserved by the lead, and its IDs were not changed. RISC (t-fukumori.net `RISC.zip`, 310,717,776 bytes) speakers f2 f3 f10 f12 m2 m3 m10 m12; test sentences 16, 22, 32 and 42 in normal and shout; reference = same-speaker normal 13. Development used speakers f1 f7 m1 m7 with sentences 6-45, so the panel is held out by speaker but **not by sentence text**. All 72 files were pulled by HTTP range reads and CRC-checked by zipfile; per-file sha256 values are in `qa/evidence/run3-risc-panel-lock.json`. The audio sits in `/tmp/pitch-qa-risc`, not `~/Library/Caches`, because this session's sandbox only allows the qa worktree and `/tmp`. Scored through `speech/effort/score.py --serve` with the alignment venv Python (`-B`); the model hash was checked before scoring. Gain-only = the normal take scaled to its shouted twin's RMS (+7.7 to +28.3 dB, no clipping, so no attenuation). Runner: `qa/risc_panel.py fetch|score|replay`; detail: `qa/risc_detail.py`.

| With same-speaker reference | flagged shout | not flagged |
|---|---|---|
| Shouted (32) | TP 32 | FN 0 |
| Normal (32) | FP 2 | TN 30 |
| Gain-only normal (32) | FP 2 | TN 30 |

Sensitivity 32/32 (95% CI 0.89-1.00); FPR normal 2/32 = 6.2% (CI 0.02-0.20); FPR gain-only 2/32 = 6.2% (CI 0.02-0.20). **The frozen gate (>=80% sensitivity, <=10% false positives) passes on point estimates.** The upper confidence bound on false positives (20%) is above the gate, so 32 negatives cannot rule out a true rate above 10%.

**Failures:** both false positives are sentence 32 in female speakers. f3 had one cue at 0.24-0.98 s, confidence 0.851; f10 had one at 0.24-0.82 s, confidence 0.794. The decision threshold sits below both scores. Gain-only gives identical outcomes and confidences to the unscaled normal take, so the head is invariant to level, which closes run 2's loudness-meter failure mode. Worst speakers are f3 and f10 (1/4 false positives each); every speaker hit 4/4 shouts. The weakest true positive had confidence 0.956, the median was 1.0.

**No reference:** the scorer returns `status: missing_normal_reference` with no cues for all 96 clips. That is 0% sensitivity, and the gate fails. The product only uses the head when a reference exists (`plugin/pitch.py` checks `effort ... and reference`); otherwise it falls back to the Swift analyzer's shout.

**Performance:** 192 requests in 14.1 s, of which the first (with model warm-up) took 4.27 s. Median 0.044 s per clip, max 0.328 s, covering 230 s of 48 kHz mono audio; real-time factor 0.061.

**Replay after integration:** master (fast-forwarded into `claude/pitch-qa`) ships the same `effort/head.npz` hash. Five known cases were replayed: shout f3:32 and m10:42, normal f2:16, gain-only m3:22, and the false-positive f3:32 normal. The single-shot `score.py` CLI and the installed `~/Library/Application Support/Pitch/effort/bin/pitch-effort` (the tool `plugin/pitch.py` calls, with `PITCH_NEUTRAL_REFERENCE`) both return cues identical to the panel run.

**Caveats:** RISC is Japanese read speech, and I have not read its labelling protocol. Sentence texts were seen in development, and n=32 per class. Usable verdict: **usable with a reference**, gate met, but the false-positive bound is wide. **Not usable without a reference.**
