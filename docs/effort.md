# Learned vocal effort

This local research candidate detects a change to shouted delivery relative to a known ordinary recording of the same speaker and microphone. It produces timed shout events and abstains when the reference is missing. Its scores describe resemblance to labeled speech. Their numeric values have no calibration as probabilities of emotion or intent.

## Runtime

Run `python3 -B effort/setup.py` after installing Pitch alignment. The installer verifies the frozen head and the revision of the existing 315,471,520-parameter wav2vec2 checkpoint. It reuses the alignment interpreter and on-disk weights. In the running effort worker, the convolution stack and first four transformer blocks retain 63,514,240 parameters. The additional regularized linear head occupies 25,062 bytes. The installer writes a versioned local release and the stable executable below. All runtime inference stays on the Mac.

```sh
"$HOME/Library/Application Support/Pitch/effort/bin/pitch-effort" --warm
"$HOME/Library/Application Support/Pitch/effort/bin/pitch-effort" "$AUDIO_WAV" --reference "$NORMAL_WAV"
```

The installer needs zero additional network downloads. `PITCH_NEUTRAL_REFERENCE` can supply the reference for each invocation. By default the command uses `~/Library/Application Support/Pitch/calibration/normal.wav`. A successful call returns `duration`, `cues`, and `status`. Each cue contains `kind`, `start`, `end`, and `confidence`. An explicit empty reference produces an empty result with `missing_normal_reference`.

Simultaneous callers share one Unix-domain worker per installed release. The client sends the selected reference with every request. Input is processed in bounded audio chunks. The worker exits after five idle minutes by default. Set `PITCH_EFFORT_IDLE_SECONDS` before its first launch to change that interval. `--stop` stops this worker. During scoring tests on this Mac, a 2.01-second real utterance took 5.420 seconds cold and a median 0.089 seconds over six warm calls. A constructed 30-second public-speech sequence took a median 0.196 seconds over five warm calls.

## Development experiment

Training used 700 labeled speech recordings from 21 development speakers. SNE contributed 224 normal and shouted recordings from speakers 1–4, and RISC contributed 320 from f1, f7, m1 and m7. Aalto added 156 recordings from 13 speakers. Its *very loud* condition was a proxy for vocal effort during training. Gold shout labels came from SNE and RISC. Other RISC speakers and both independent SNE cohorts were excluded from model selection. Each training file was paired with a separate neutral sentence from its speaker. Training included both the original and a peak-limited version with broad microphone coloration. [SNE-Speech Corpus](https://github.com/shikhabaghel/SNE-Speech-Corpus) · [RISC](https://t-fukumori.net/t-fukumori-web/corpus/RISC/en.html) · [Aalto Vocal Intensity Database](https://zenodo.org/records/10524873)

The comparison used one linear classifier over measured acoustic features and another that added pooled early wav2vec2 activations. Both models used gain-normalized audio and compared the observation with its matched reference. We chose the decision threshold from out-of-fold predictions while budgeting at most 5% false shouts separately for every source and gain condition. Each of four folds held out whole speakers. An additional evaluation held out sentence groups at the fixed threshold. Speech clips with insufficient usable voice counted as misses. [Speech representation checkpoint](https://huggingface.co/facebook/wav2vec2-large-960h-lv60-self) · [Vocal intensity classification research](https://www.isca-archive.org/interspeech_2024/kodali24_interspeech.html)

| Held-out development speakers, original audio | Acoustic features | Acoustic features plus encoder | False shouts, encoder |
| --- | --- | --- | --- |
| SNE, shouted | 70/102 | 86/102 | 5/114 ordinary |
| RISC, shouted | 155/156 | 155/156 | 0/156 ordinary |
| AVID, very loud | 45/65 | 53/65 | 0/65 ordinary |

The frozen encoder-plus-acoustics head uses threshold 0.730812. In a separate external negative control, four of 24 English Harvard sentences triggered at both normal and amplified recording levels. These false positives persisted across gain changes. Independent user-facing quality must be judged against the sealed test and actual dictation. [Open Speech Repository](https://www.voiptroubleshooter.com/open_speech/american.html)

The frozen head SHA-256 is `d755db1ddf2cbaa7538176cc43feb2151060c0f59b1482a52f27308d2a860259`. Machine-readable per-condition results, including the additional phrase split, are in `effort/development-results.json`. Original research audio remains outside Git. SNE is research/academic-use material, RISC permits personal and noncommercial research use, and AVID is CC BY 4.0. Public redistribution of a trained head needs the applicable dataset terms reviewed.

## Reproduction

From the repository, use a fresh external data directory and a separate vectors directory. The following inputs denote paths supplied by the engineer. The alignment venv supplies torch, transformers, numpy and soundfile. A separate training interpreter supplies numpy, scipy and scikit-learn. Feature extraction also uses ffmpeg for resampling.

```sh
python3 -B effort/fetch_development.py "$DATA_DIR"
python3 -B effort/fetch_avid.py "$DATA_DIR"
"$HOME/Library/Application Support/Pitch/align/venv/bin/python" -B effort/extract.py "$DATA_DIR" "$VECTOR_DIR" --encoder
"$TRAIN_PYTHON" -B effort/fit.py "$DATA_DIR" "$VECTOR_DIR" "$OUTPUT_HEAD" "$OUTPUT_REPORT"
python3 -B effort/test_service.py "$KNOWN_SHOUT_WAV" "$SAME_SPEAKER_NORMAL_WAV"
```

For independent evaluation, `effort/score.py --serve` accepts one JSON object per line with `audio` and `reference` paths and returns one result per line. The independent tester owns the recordings and scoring. The frozen head and threshold are identical in this path and in the installed command.
