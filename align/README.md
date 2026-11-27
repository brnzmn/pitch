# pitch-align: local word timing for English speech

`pitch-align FILE.wav` prints `{"words":[{"word":str,"start":seconds,"end":seconds}, ...]}`.

Words and times both come from the model's own frame-level CTC output (greedy decode,
20 ms frames): a word starts at the first frame of its first letter and ends after the
last frame of its last letter. No reference transcript is used and no times are
interpolated. Words are lowercase, without punctuation (the model's vocabulary is A–Z
and apostrophe). Everything runs on this Mac; no audio or text leaves it.

## Install

```sh
bash align/setup.sh
```

Idempotent. Needs `uv`. Puts everything under
`~/Library/Application Support/Pitch/align` (override with `PITCH_ALIGN_HOME`):
`venv/` (Python 3.12, deps pinned in `requirements.lock`), `models/` (HF cache),
`model/` (safetensors copy for fast loading, plus `SOURCE.json`), `lib/`, `bin/pitch-align`.
Nothing is installed globally. Setup never deletes directories: it replaces only its own
files (each through a unique temp file and an atomic rename), builds `model/` in a unique
`.model.staging.*` directory renamed into place, and stops with an error, touching nothing,
if `venv/`, `model/` or `bin/pitch-align` already exist but are not recognisably its own.
At the end it runs `pitch-align --refresh`, which restarts this tool's daemon only if it
is running older code (it waits for an in-flight request first).

## Model (frozen)

| | |
|---|---|
| Model | `facebook/wav2vec2-large-960h-lv60-self` (Meta, CTC, English, Apache-2.0) |
| Revision | `54074b1c16f4de6a5ad59affb4caa8f2ea03a119` |
| `pytorch_model.bin` sha256 | `00b604cf4d28e86559e8adaeb3a186daa89dc37f5ab216771a0a15a26db0de9f` (checked by setup) |
| Measured parameters | 315,471,520 (`pitch-align --info`) |
| Runtime | PyTorch 2.15.0, transformers 4.57.6; MPS fp16 by default, `PITCH_ALIGN_DEVICE=cpu` for fp32 CPU |

The degraded fallback (cached MLX Whisper Small) was not needed and is not wired in.

## Latency

A cold call loads the model in-process (~2–3 s wall) and then starts a warm daemon on a
unix socket (`run/align.sock`, mode 0600) so later calls skip the load. The daemon exits
after 15 idle minutes (`PITCH_ALIGN_IDLE_S`). Pre-warm with `pitch-align --warm`, stop with
`pitch-align --stop`, disable with `PITCH_ALIGN_NO_DAEMON=1`.

Files longer than 24 s are processed in 20 s windows, each with 2 s of audio context on
both sides, and only the centre frames are kept, so memory stays flat on long recordings.

Measured on this Mac (M-series, MPS), wall time for the full CLI call:

| Clip | Cold (no daemon) | Warm daemon |
|---|---|---|
| `say` sentence, 3.2 s | 2.0–6.1 s | 0.18 s |
| Wispr dictation, 2.8 s | 2.0–2.6 s | 0.16 s |
| Wispr dictation, 30.7 s | 2.6–2.9 s | 0.32 s |
| Wispr dictation, 80.9 s | 3.0–4.4 s | 0.63 s |

## Test

```sh
bash align/tests/smoke_test.sh [extra.wav ...]
```

Synthesizes "The quick brown fox jumps over the lazy dog." with `say`, aligns it, and
checks the schema, the decoded words, and that times are in range and monotonic. Extra
WAVs are run and timed without assertions.

```sh
python3 align/tests/disconnect_test.py    # caller gives up mid-request + silent caller; daemon keeps serving
bash align/tests/setup_safety_test.sh     # setup refuses foreign venv/model/launcher in scratch homes
```

The daemon gives each connection a 10 s read/write timeout (`PITCH_ALIGN_READ_TIMEOUT_S`)
and a 64 KB request cap; a client that disconnects or stalls is logged to `run/daemon.log`
and dropped, and the daemon keeps serving.

Wispr Flow keeps dictation audio as 16 kHz mono WAV blobs in the `History.audio` column of
`~/Library/Application Support/Wispr Flow/flow.sqlite`; open it read-only to extract test clips.
