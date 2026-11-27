# Pragmatic voice cues (pitch-meaning)

`pitch-meaning` reads a WAV offline and reports how each stretch of speech sounded: tone, laughter, sarcasm-likeness, energy, pace, and end-of-phrase intonation. A static policy (`meaning/policy.md`, also printed by `pitch-meaning --policy`) tells the receiving model how these cues may change a reply when it reads them beside the user's words. The lead owns plugin integration.

## Install and run

```sh
python3 meaning/setup.py                              # → ~/Library/Application Support/Pitch/meaning
python3 meaning/setup.py --home DIR --assets MODELDIR # configured location, offline copy of checksummed model files
"~/Library/Application Support/Pitch/meaning/bin/pitch-meaning" clip.wav
"~/Library/Application Support/Pitch/meaning/bin/pitch-meaning" --policy
```

Setup is idempotent. It downloads only the pinned files, verifies the sha256 of each, and refuses any mismatch. It installs `numpy 2.5.5`, `onnxruntime 1.32.0`, `soundfile 0.14.0` and `soxr 1.0.0` into its own uv venv (Python 3.12). The runtime makes no network calls, and audio never leaves the machine. `PITCH_MEANING_MODEL` overrides the model folder. `PITCH_MEANING_THREADS` sets the ONNX threads (default 2).

## Model

Pipecat Voice Reader **rc6, tiny, int8** (`pipecat-ai/voice-reader@268fea4e14ce57410f033f75f8026060e5cc3419`, `voice-reader-tiny/model.int8.onnx`, 14,150,616 bytes, sha256 `ca218fa6…1d13`, BSD-2-Clause). The model is distilled from a LAION Whisper-tiny-initialised encoder.

These details were verified against the graph and the reference processor (pipecat-ai 1.17.0, `PipecatVoiceReaderModel.read`):

- Input `input_features` is float32 `[batch, 80, frames]`: Whisper log-mel features (n_fft 400, hop 160, 16 kHz, `log10`, floor at max − 8, `(x+4)/4`), computed over a zero-padded 8 s window. The clip goes first and has its mean removed. The graph masks the padding itself (`ReduceMin` + `Greater` + `CumSum`).
- The read length is the shortest of 400, 600 or 800 frames (4, 6 or 8 s) that holds the clip. Only the last 8 s of a longer clip is read.
- The graph emits named outputs, and the runtime maps them by name: `tone[4]` (positive, neutral, sad, frustrated, softmax), `sarcasm`, `laughter`, `sad`, `upset`, `arousal`, `speech_rate`. Calibration is applied inside the graph. The shipped sarcasm threshold is 0.0679.
- **Parity:** `meaning/parity.py` runs the upstream reader and this runtime on the same 16-bit PCM. The maximum absolute difference was **0.0** on all six development clips.

## JSON contract (`schema: "pitch-meaning/1"`)

```json
{"schema":"pitch-meaning/1",
 "model":{"repo":"pipecat-ai/voice-reader","revision":"268fea4e…","release":"rc6","run":"rc6-tiny","variant":"tiny","precision":"int8","sha256":"ca218fa6…"},
 "duration":90.715,"input_sample_rate":16000,"analyzed_seconds":90.715,"truncated":false,"speech_found":true,
 "sarcasm_threshold":0.0679,
 "windows":[{"start":15.23,"end":20.93,"read_secs":6.0,"reliability":"ok","voiced_fraction":0.603,
   "tone_positive":0.03,"tone_neutral":0.533,"tone_sad":0.001,"tone_frustrated":0.432,"tone_top":"neutral",
   "sarcasm":0.351,"sarcasm_flag":"above_threshold","laughter":0.0,"sad":0.005,"upset":0.17,"arousal":0.56,
   "speech_rate":3.8,"speech_fraction":0.68,"level_dbfs":-12.4,"f0_median_hz":174.0,"pitch_spread_st":9.6,
   "final_contour":"fall"}]}
```

| Field | Type | Source | Meaning |
|---|---|---|---|
| `start`, `end` | s from WAV start | planner | Window bounds, padded 50 ms. The cues cover the whole window, not one word. |
| `read_secs` | 4 / 6 / 8 | model | Model read length |
| `reliability` | `ok` · `short` (<2 s) · `too_short` (<0.8 s) · `no_voicing` (<8 % voiced frames) | planner | Ignore model scores when `no_voicing` |
| `voiced_fraction`, `speech_fraction` | 0–1 | DSP | Pitched frames; frames above the energy gate |
| `tone_positive/neutral/sad/frustrated` | 0–1, sum 1 | model | Voice tone distribution. `tone_top` is its argmax. |
| `sarcasm` | 0–1 | model | Chance a listener hears sarcasm. `sarcasm_flag` is `above_threshold` / `below_threshold` against 0.0679. |
| `laughter`, `sad` | 0–1 chance | model | |
| `upset`, `arousal` | 0–1 level | model | Upset clarity; vocal energy |
| `speech_rate` | syllables/s | model | |
| `level_dbfs` | dBFS, 90th pct of 20 ms RMS | DSP | Loudness, which depends on the microphone |
| `f0_median_hz`, `pitch_spread_st` | Hz, semitones (10–90 %) | DSP | 0 and 0 when unvoiced. Autocorrelation 70–400 Hz with octave-jump removal. |
| `final_contour` | `rise` · `fall` · `level` · `unknown` | DSP | Pitch slope over the last 400 ms of voicing (±2 semitones) |

There is no output for silence or inaudible audio (`windows: []`, `speech_found: false`), because the model reads digital silence as a laugh, sarcasm, and so on (all ≈ 1.0, measured). A file shorter than 0.8 s still gets one `too_short` window if it holds speech.

## Window strategy

The model was trained on whole turns of up to 8 s followed by silence, so windows follow pauses, not a sliding grid:

1. A 20 ms energy gate is set relative to the clip's 95th-percentile frame (−35 dB, absolute floor −65 dBFS). Gaps under 250 ms are bridged.
2. Speech separated by less than 600 ms is merged when the result still fits in 8 s.
3. A run longer than 8 s is cut at its quietest 20 ms frame between 4 and 8 s into the run.
4. A fragment under 0.8 s (Pipecat's own minimum) joins its nearer neighbour if the joined window still fits in 8 s. Otherwise it is kept and marked `too_short`.

Compute is bounded: input over 900 s is cut and flagged `truncated: true`, so a run reads at most about 115 windows. One window takes about 20 ms on an M4 Max. A 90.7 s mixed file (18 windows) took 0.60 s wall time end to end, including Python startup.

## Development controls

These are development recordings only: macOS `say` English (Samantha and Daniel voices), one ordinary English recording (`calibration/normal.wav`), a 90.7 s file mixing all of them three times with 1 s gaps, plus silence, noise, and a 50 ms clip. No held-out or independent semantic benchmark was used or inspected.

| Control | Result |
|---|---|
| Neutral statement, TTS | neutral 0.99+, sarcasm 0.004, laughter 0.00, `fall` |
| "Oh wonderful, another meeting about meetings." (TTS) | frustrated 0.44, sarcasm 0.33 (above), upset 0.17. The same values appear inside the long mix (0.35). |
| "Ha ha ha ha! … hilarious." (TTS) | laughter 0.85, positive 0.89, **sarcasm 0.29, above threshold**. Laughter alone trips the sarcasm flag. |
| "Wait, you moved the meeting to Friday?" | `rise`. Declaratives read `fall`/`level`. |
| "This is the third time the build failed…" (flat TTS) | neutral, upset 0.05. The frustration is in the words, not the synthetic voice. |
| "I said *Tuesday*, not Thursday." (TTS emphasis) | Nothing at window level. Contrastive stress on one word is invisible here. |
| Ordinary recording, 6 s | neutral 0.99, arousal 0.34, 3.8 syl/s |
| Long mix (90.7 s) | 18 windows. Each repeat of a clip gives the same values to 2 decimals. No window exceeds 8 s. |
| Silence 3 s / 50 ms | `windows: []` |
| White noise | one window, `no_voicing` |

## Strengths and real limits

Independent testing after integration found that a raw Voice Reader window block gave the receiver the same sarcasm accuracy as dialogue text alone, 32/40. Supplying the wrong clip's windows also produced plausible answers. The released adapter uses bounded estimates, two sources for laughter and verified word anchors. Its general conversational advantage remains unproven. [Meaning benchmark](team/meaning-eval.md) · [Released adapter dialogue test](team/dialogue-qa.md)

- **Strong:** audible laughter or laughing voice, overall energy and pace, frustrated versus neutral delivery in natural speech, and fast and bounded CPU-only runs that are bit-identical to upstream.
- **Weak by design (upstream card):** sarcasm catches under half of sarcastic turns at 0.5. The shipped threshold marks about 2 % of random turns, mostly sincere. The sad cue is often wrong in conversation. Labels are LLM judgments, not human ratings. English only. Accuracy drops with noise, rooms, phone or low-bitrate audio. Very short turns can read high on laughter.
- **Measured here:** laughter co-fires the sarcasm flag. A TTS voice carries little frustration even when the words do.
- **Not covered:** word-level emphatic stress, quotation, and correction. This runtime has no transcript or word timing. Those cues come from the words and from the word-aligned analyzer lanes. `final_contour` and `pitch_spread_st` are window-level DSP estimates and are not validated against human labels.
- The interpretation policy is static, product-facing text. It encodes no individual user's history or preferences.
