# Laughter inside spoken words

On held-out Buckeye clips, adding Pipecat Voice Reader to Zencastr detected **2 of 7 clips with laughed words**, up from 1 of 7. It detected 43 of 48 clips with laughter between words, up from 30 of 48. Neither method flagged any of the 48 ordinary clips. Five of the seven held-out laughed-word clips still passed through without a laughter cue.

| Held-out class | Clips | Zencastr | Pipecat | Either | Added by Pipecat |
| --- | ---: | ---: | ---: | ---: | ---: |
| Laughed words, true positives | 7 | 1 | 2 | 2 | 1 |
| Between-word laughter, true positives | 48 | 30 | 42 | 43 | 13 |
| Ordinary speech, false positives | 48 | 0 | 0 | 0 | 0 |

| Development comparison class | Clips | Zencastr | Pipecat | Either | Added by Pipecat |
| --- | ---: | ---: | ---: | ---: | ---: |
| Laughed words, true positives | 17 | 8 | 9 | 10 | 2 |
| Between-word laughter, true positives | 24 | 14 | 20 | 21 | 7 |
| Ordinary speech, false positives | 24 | 0 | 0 | 0 | 0 |

## What went into the count

The rule was fixed before scoring. On each WAV, Pipecat was positive if any ordinary `ok` or `short` window reported laughter at or above 0.5. A `no_voicing` or `too_short` window contributed no positive decision. A clip with no qualifying window stayed in the denominator. This affected one held-out between-word clip and eight held-out ordinary clips. Every held-out laughed-word clip had at least one qualifying window.

Zencastr used its existing high-precision operating point. The union counted a clip once if either method detected laughter. The 65 comparison clips and 103 held-out clips were fixed by the previous benchmark. Every WAV matched its recorded SHA-256. A fresh replay of the installed Zencastr executable reproduced every individual decision in both partitions. The seven held-out laughed-word examples are too few to estimate reliability for an individual speaker. A zero false-positive count in these 48 ordinary clips does not establish a zero population error rate. [Buckeye annotations and partition](../../laugh/README.md)

For a Pipecat-only finding, a receiver can use **“possible laughter in this interval.”** Preserve the model source and window separately from a Zencastr event. This evaluation checks presence anywhere in a clip. It supplies no evidence about the exact word carrying laughter, the speaker responsible, interpersonal intent, or the timing accuracy of either system.

## Replay

`results.json` records the model revision, checksum of the benchmark and installed implementation, and the decisions for all 168 public WAVs. Run the following from the repository with the Pitch meaning and laughter runtimes installed. The two fetch commands populate separate partition directories and replay the pinned Zencastr model.

```sh
export BUCKEYE_CACHE="$(mktemp -d)"
python3 laugh/verify.py --partition comparison --cache "$BUCKEYE_CACHE" --fetch
python3 laugh/verify.py --partition held_out --cache "$BUCKEYE_CACHE/validation" --fetch
"$HOME/Library/Application Support/Pitch/meaning/venv/bin/python" -I -B qa/laughed-words/evaluate.py --cache "$BUCKEYE_CACHE" --output "$BUCKEYE_CACHE/results.json"
```
