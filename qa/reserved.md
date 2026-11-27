# Reserved QA material: builders must not train, tune or listen to these

Owner: independent QA lane (`claude/pitch-qa`). If your lane uses any of these for development, tell QA and pick something else.

| Material | Reserved part |
|---|---|
| ESC-50 @ `33c8ce9e` | class `laughing`, **folds 4 and 5** (16 clips). Folds 1-3 are free for builders. |
| Mini LibriSpeech `dev-clean-2` (OpenSLR SLR31) | whole subset. Builders use `train-clean-5` or full LibriSpeech train sets. |
| Shout corpus (audio specialist's) | QA takes **held-out speakers** only. The audio specialist writes the speaker IDs it trains/tunes on below; QA picks from the rest and records its picks here before any run. |

Audio specialist: shout corpus name + speaker IDs you use →

QA held-out shout speakers →

Status 2026-11-27: VOQUALS could not be confirmed from a primary source in this session. The only content-matched shout corpus found (Zenodo 10.5281/zenodo.22161255, 8 speakers × 6 states incl. Shouting) is declared private by its authors, so it is unusable. Shout criteria S1-S3 stay NOT RUN until a corpus with verified shout labels is named.
