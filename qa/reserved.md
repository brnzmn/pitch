# Reserved QA material: builders must not train, tune or listen to these

Owner: independent QA lane (`claude/pitch-qa`). If your lane uses any of these for development, tell QA and pick something else.

| Material | Reserved part |
|---|---|
| ESC-50 @ `33c8ce9e` | class `laughing`, **folds 4 and 5** (16 clips). Folds 1-3 are free for builders. |
| Mini LibriSpeech `dev-clean-2` (OpenSLR SLR31) | whole subset. Builders use `train-clean-5` or full LibriSpeech train sets. |
| Shout corpus (audio specialist's) | QA takes **held-out speakers** only. The audio specialist writes the speaker IDs it trains/tunes on below; QA picks from the rest and records its picks here before any run. |

## Shout corpus: SNE-Speech, reserved 2026-11-27 before any run

Source: github.com/shikhabaghel/SNE-Speech-Corpus @ `7e1f27c5cfa1a1ca175ec73ae2ce8e4b81a98dc7` (2021-07-28). Labels: each speaker read every sentence once in shouted and once in normal speaking mode (README; Baghel, Prasanna & Guha, JASA 147:1250, 2020, doi 10.1121/10.0000757). Licence: property of IIT Guwahati, research/academic use only, credit required; no OSI licence, so audio stays in `~/Library/Caches/Pitch/qa`, never in git. Mic is the right channel (`pan=mono|c0=c1`); the left is EGG.

Developer partition (from the acoustic lane's handoff): Spk1-Spk4, sentences 1-2. QA owns Spk5-Spk20, sentences 3-30.

Selection rule (fixed, derived from the file tree at the pinned commit): reference = lowest sentence >= 3 that exists in NormalSpeech; tests = the next three sentences above it present in both modes. Cohort B is sealed: nobody runs or listens to it until a retest of a changed release, and it is used once.

| cohort | speaker | calibration reference (normal) | test sentences (normal + shouted pairs) |
|---|---|---|---|
| A first run | Spk5 | s3 | s4, s5, s6 |
| A first run | Spk6 | s3 | s13, s14, s15 |
| A first run | Spk7 | s3 | s4, s5, s7 |
| A first run | Spk8 | s3 | s5, s6, s7 |
| A first run | Spk9 | s3 | s4, s5, s6 |
| A first run | Spk10 | s3 | s4, s5, s6 |
| A first run | Spk11 | s3 | s4, s6, s8 |
| A first run | Spk12 | s3 | s4, s5, s7 |
| B sealed retest | Spk13 | s3 | s4, s5, s6 |
| B sealed retest | Spk14 | s3 | s4, s5, s6 |
| B sealed retest | Spk15 | s3 | s4, s5, s6 |
| B sealed retest | Spk16 | s3 | s4, s5, s6 |
| B sealed retest | Spk17 | s3 | s4, s5, s6 |
| B sealed retest | Spk18 | s14 | s15 |
| B sealed retest | Spk19 | s3 | s4, s5, s6 |
| B sealed retest | Spk20 | s3 | s4, s5, s6 |

Spk18 has only one complete pair above its reference, so cohort B has 22 pairs and cohort A has 24.

**2026-11-27 05:42 UTC: cohort B consumed** by run 2 (binary `278bac1e…`). Both QA cohorts of SNE-Speech are now spent; no held-out shout material remains. Any further shout retest needs a new, separately sourced and reserved corpus. Re-running A or B would be development evidence, not held-out evidence.
