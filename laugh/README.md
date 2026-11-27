# Conversational laughter

`python3 laugh/setup.py` installs Zencastr’s pinned high-precision event detector in `~/Library/Application Support/Pitch/laugh`. Setup needs `uv` and network access once. The analyzer reads local WAV recordings, runs ONNX on CPU, and writes a single `{duration,cues}` JSON object to stdout. Use `ffmpeg` for sample rates other than 16 kHz. The model and its timing code stay outside Git. [Zencastr model and licenses](https://huggingface.co/zencastr/laughter-detection/tree/849623f8338341d7e07be00a487337e0086ec14d)

```sh
"$HOME/Library/Application Support/Pitch/laugh/bin/pitch-laugh" /absolute/path/to/recording.wav
```

The model reports audible laughter events. The frame interval is 160 ms and the publisher merges qualifying frames across gaps of up to one second. A span may cover ordinary words near a laugh. Independent sound sources and overlapping voices can trigger the same event. Missed laughter and vocal effort are compatible with several interpretations.

## Test on conversational speech

The [Buckeye test split](https://huggingface.co/datasets/hhoangphuoc/buckeye) distinguishes laughed words, laughter between words, and conversation without annotated laughter. The corpus authors’ [annotation converter](https://github.com/hhoangphuoc/SpeechLaughRecogniser/blob/4e721adba178d738245f97428cf1384e606cd145/preprocess/transcript_process.py) preserves those distinctions. Each row below counts recordings with at least one predicted laughter event. The word-level boundaries and speaker identities were not independently verified. Ordinary controls have no annotated laughter. They may express other emotions.

| Partition and detector | Laughed word | Laugh between words | Ordinary control |
| --- | ---: | ---: | ---: |
| Comparison, Pitch Apple baseline | 3/17 | 9/24 | 0/24 |
| Comparison, Gillick | 5/17 | 9/24 | 1/24 |
| Comparison, Zencastr | 8/17 | 14/24 | 0/24 |
| Held out, Pitch Apple baseline | 0/7 | 14/48 | 0/48 |
| Held out, Zencastr | 1/7 | 30/48 | 0/48 |

Before inference, selection took the first eligible recordings in each class with 2–24 transcript tokens. Utterances with both laughed words and separate laughter were excluded. Comparison used test rows 0–1199 with up to 24 recordings per class. Validation used the remaining rows from 1200 onward with up to 48 per class. Both sets came from Buckeye, a different corpus from the published augmentation model’s Switchboard training set and Zencastr’s reported adaptation data. The Gillick comparison used the original augmented ResNet weights, the author’s default smoothing and event decoder, and an abstention for clips too short for filtering. No adjustment was made to Zencastr's default high-precision preset. [Gillick implementation](https://github.com/jrgillick/laughter-detection) · [Zencastr model card](https://huggingface.co/zencastr/laughter-detection)

`benchmark.csv` contains each public row ID, human class and detector outcome. To replay the locked validation cases, start in the Pitch checkout and run the following command. The `--fetch` option downloads only missing public clips into the supplied directory. Omit it for offline replay.

```sh
python3 laugh/verify.py --cache "${TMPDIR:-/tmp}/pitch-buckeye-heldout" --fetch
```

The analyzer also returned zero laughter on four SNE shouted sentences, their normally spoken controls, and four gain-amplified normal controls from the development speakers. Silence and a 12.5 ms input returned empty cues. The personal “sheesh” re-enactment returned no laughter at any of the publisher’s three presets. It has no independent laughter annotation. The high-precision installed command took 1.04–1.26 seconds across five separate invocations on that 41.888-second recording on the development Mac. The graph is 362,287,206 bytes and the model has 89,974,274 parameters. The aligner and detector are separate models.
