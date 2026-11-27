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
| `shout` | Apple's shout or yell classification, or a sustained increase in measured vocal effort relative to a reference. This comparison requires a sustained loss of fundamental-frequency prominence, brighter upper harmonics and either a particularly marked change in spectral balance or a rise in pitch. These ratios preserve their values when a recording is amplified without distortion. |
| `pause` | Sustained low energy between intervals of voiced speech. Leading and trailing silence are omitted. |
| `rising_pitch` | A sustained upward pitch movement across consecutive voiced frames. |
| `emphasis` | A short voiced segment that is both louder and higher than preceding speech. |

Classified events span overlapping one-second windows. Pitch and timing cues use 40 ms frames. Confidence for a classified event is the peak score in its detected span. Measurement rules use fixed weights. The combined scores have no common probabilistic calibration. All labels apply to the recording. Laughter in the background can produce the same cue as the person dictating. Interpreting a specific speaker, word, emotion or conversational intention requires additional evidence.

## Repeated-word delivery

The analyzer JSON also carries `voiced`: compact `[seconds, Hz, dB]` rows for every pitched 20 ms frame of the same contour. The plugin uses them only when the submitted text repeats a content word or a demonstrative (`this`, `that`, `these`, `those`). It asks the local recognizer for word times, keeps each occurrence the recognizer actually heard as that word within 4 s of the previous one, and measures the frames inside each word. Routine repeats are dropped: other function words, and occurrences that share a three-word phrase such as "how can you know". A group yields cues only when at least two measured takes differ by 2 semitones in median pitch, 3 semitones in range or movement, 6 dB in level, or 1.5× in duration.

Each take becomes a `measured_delivery` cue with numeric fields only: `take`, `takes`, `textTakes` (count in the text), `semitones` and `levelDb` relative to the median of sibling takes, `rangeSemitones`, `moveSemitones` (last third vs first third), `durationS` and `durationRatio`. A take the recognizer misheard is left out rather than interpolated, so `textTakes > takes` signals the disagreement. Word indices follow the existing unique-anchor binding and are omitted when the neighbours disagree. The plugin also runs alignment for voiced phrases so it can check individual words for contrastive stress.

On Flow recording `d1e77671…` ("between this? … between this and this … know this is"), the recognizer heard 3 of 4 takes (one as "thisfend"). Measured: take 1 rises 4.7 st; take 2 sits 8.4 st above its siblings with an 11.6 st rise, bound to no word index; take 3 is 9 st lower and flat. The take-2 jump is close to one octave, so a pitch-tracker octave error is possible.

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
| Normal, normal, shouted sequence with external calibration disabled and event localized to the final take | 3/4 |
| Isolated laughs | 3/3 |
| Cough and clap controls | 0/2 laughter |
| Silence and 12.5 ms of silence | Both returned no cues |

Speech recordings use the microphone channel of speakers 1–4 from Shikha Baghel, S. R. Mahadeva Prasanna and Prithwijit Guha's SNE-Speech Corpus at IIT Guwahati. The experiment uses their research-use recordings locally. No corpus audio ships with Pitch. The laughter and control cases come from Karol J. Piczak's ESC-50, fold 1. [SNE-Speech Corpus](https://github.com/shikhabaghel/SNE-Speech-Corpus) · [Shouted and normal speech study](https://doi.org/10.1121/10.0000757) · [ESC-50](https://github.com/karolpiczak/ESC-50)

## Gain-only regression

The original effort rule mislabeled several amplified recordings of ordinary sentences as shouting. A single vowel could exceed the short-window brightness or pitch criterion, and stronger microphone gain supplied the remaining evidence. The revised rule compares a longer span with the more expressive part of the normal reference and measures harmonic balance. Raw recording level does not vote for a shout. Borderline delivery yields no shout cue.

```sh
python3 tests/audio/gain_controls.py /tmp/pitch-analyze
```

On four public Harvard-sentence recordings, the revised rule labeled 0/24 ordinary phrases as shouting at a target RMS of −32 dBFS and 0/24 at −16 dBFS with peaks limited. The original rule flagged 4/24 in the louder condition. When using another recording’s voice as the reference, the revised detector flagged 0/24 controls versus 9/24 previously. Binding a personal reference to its microphone remains important. [Open Speech Repository](https://www.voiptroubleshooter.com/open_speech/american.html)

A secondary Japanese speech check shows the cost in recall. The Ritsumeikan Shout Corpus takes from speakers f1, f7, m1 and m7 used neutral sentence 12 as reference and sentences 21 and 26 for the paired comparison. The revised rule detected 2/8 shouted takes, down from 4/8, with 0/8 ordinary and 0/8 gain-matched ordinary false shouts. These corpora and measurements concern acoustic effort. They provide no validation of conversational intent. [Ritsumeikan Shout Corpus](https://t-fukumori.net/t-fukumori-web/corpus/RISC/en.html)
