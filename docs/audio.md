# Offline delivery analysis

`pitch-analyze` reads one local recording and returns timed descriptions of audible events. It never needs a microphone permission, API key or network connection. The macOS SoundAnalysis model detects short sound events. Speaker-relative measurements capture changes in pitch, energy, spectral brightness and timing during longer sentences. Apple publishes the supported sound classes and API. Its parameter count is undisclosed, so this implementation establishes an offline baseline for comparison with a 300–400M model. [Apple’s classifier documentation](https://developer.apple.com/documentation/soundanalysis/classifying-sounds-in-an-audio-file)

## Interface

Build on macOS with the Swift toolchain.

```sh
swiftc -O Sources/PitchAnalyze.swift -o /tmp/pitch-analyze
/tmp/pitch-analyze "/absolute/path/to/recording.wav"
```

Stdout contains one JSON object. Invalid or unreadable audio exits nonzero and writes a diagnostic to stderr. Each cue has a kind, start, end and confidence. Bounds are seconds from the recording start. An empty array means the analyzer abstained.

```json
{"duration":2.32,"cues":[{"kind":"laughter","start":0.25,"end":1.25,"confidence":0.86}]}
```

| Cue | Measurement |
| --- | --- |
| `laughter` | Apple's laughter, chuckle, snicker or belly-laugh classifications. |
| `shout` | Apple's shout or yell classification, or a sustained increase in measured vocal effort relative to a reference. This comparison requires an increase in level together with increased pitch or spectral brightness. |
| `pause` | Sustained low energy between intervals of voiced speech. Leading and trailing silence are omitted. |
| `rising_pitch` | A sustained upward pitch movement across consecutive voiced frames. |
| `emphasis` | A short voiced segment that is both louder and higher than preceding speech. |

Classified events span overlapping one-second windows. Pitch and timing cues use 40 ms frames. Confidence for a classified event is the peak score in its detected span. Measurement rules use fixed weights. The combined scores have no common probabilistic calibration. All labels apply to the recording. Laughter in the background can produce the same cue as the person dictating. Interpreting a specific speaker, word, emotion or conversational intention requires additional evidence.

## Personal calibration

With enough preceding speech in a take, Pitch compares each region with that speaker's recent baseline. For short or uniformly loud takes, it can use a separate normal-voice WAV. Choose roughly 3–10 seconds of clean, ordinary dictation from the same person and microphone at the same gain. Keep the recording outside the repository. The analyzer looks for `~/Library/Application Support/Pitch/calibration/normal.wav`. Set `PITCH_NEUTRAL_REFERENCE` to choose another WAV or set it to the empty string to disable external calibration. References longer than 30 seconds and references with too little measurable voice are ignored.

Microphone changes, clipping, automatic gain control, speaker changes and very short words can defeat the effort comparison. Laughter during spoken words and dry amusement are harder cases than isolated laughs. Acoustic confidence and downstream response quality require separate tests.

## Reproduce the development probes

The following command downloads small, individual research recordings into a temporary directory. It prints each result, including misses, and validates output bounds and silence handling. The executable itself stays offline.

```sh
python3 tests/audio/probe.py /tmp/pitch-analyze
```

Development results on macOS 27.0, measured Nov 27, 2026. These clips informed the detector. Generalization is a separate, independent test.

| Input | Target event detected |
| --- | --- |
| Shouted sentence with a different normal sentence from the same speaker as reference | 4/4 |
| Matched normally spoken sentence with the same reference | 0/4 |
| Same normal recording amplified with both pitch and timbre preserved and the same reference | 0/4 |
| Isolated shouted sentence with external calibration disabled | 0/4 |
| Normal, normal, shouted sequence with external calibration disabled and event localized to the final take | 4/4 |
| Isolated laughs | 3/3 |
| Cough and clap controls | 0/2 laughter |
| Silence and 12.5 ms of silence | Both returned no cues |

Speech recordings use the microphone channel of speakers 1–4 from Shikha Baghel, S. R. Mahadeva Prasanna and Prithwijit Guha's SNE-Speech Corpus at IIT Guwahati. The experiment uses their research-use recordings locally. No corpus audio ships with Pitch. The laughter and control cases come from Karol J. Piczak's ESC-50, fold 1. [SNE-Speech Corpus](https://github.com/shikhabaghel/SNE-Speech-Corpus) · [Shouted and normal speech study](https://doi.org/10.1121/10.0000757) · [ESC-50](https://github.com/karolpiczak/ESC-50)
