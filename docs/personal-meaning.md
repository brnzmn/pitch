# What I meant: speaker-confirmed labels

Pitch infers delivery cues from audio. Only the speaker knows what they meant. In the Mac app, each cue and the whole recording carry an optional **What I meant** menu. A cue nobody has labeled reads *Inferred*. A labeled cue reads *You meant: …* and is confirmed for that recording only. Labeling is never required.

## Vocabulary

Fixed enum, no free text anywhere: `playful` (playful or teasing), `appreciation` (sincere appreciation), `correction` (correcting something), `question` (asking a question), `instruction` (emphatic instruction), `unsure` (not sure). "Remove my label" clears the entry; skipping means doing nothing.

## Storage

`~/Library/Application Support/Pitch/feedback.sqlite` (mode 0600), table `labels`, primary key `(recording_id, target)`. `target` is `recording` or `event:<kind>:<start>-<end>`, with times rounded to 10 ms. Setting the same target again replaces its intent, so edits are idempotent. Each row stores the recording ID, cue kind, span, intent, `source='speaker_confirmed'` and an update time. It holds no audio, transcript text or free text. Flow history is never opened. `PITCH_FEEDBACK_DB` selects another file for tests.

## Helper CLI: `feedback/tool.py` (stdlib only, JSON on stdout, exit 1 with a message on bad input)

| Command | Result |
| --- | --- |
| `get ID` | `{recording_id, labels:[{scope, intent, source, kind?, start?, end?}]}` |
| `set ID INTENT [--kind K --start S --end E]` | Upserts the label and returns the same shape as `get`. Without `--kind`, the label covers the whole recording. |
| `clear ID [--kind K --start S --end E]` | Removes that one label. Clearing an absent label succeeds. |
| `eval [--include-unsure]` | List of every speaker-confirmed reference label for voice evals. `unsure` is excluded by default. |
| `intents` | The vocabulary with display titles |

IDs must be 1–128 characters from `[A-Za-z0-9_.:-]`. A cue kind must be one the analyzer emits. A span must satisfy `0 ≤ start ≤ end ≤ 3600`.

## Python API for the lead (`scripts/library.py`, plugin)

```python
sys.path.insert(0, str(ROOT / "feedback")); import tool as feedback
feedback.annotate(recording_id, cues)    # {"recording": intent|None, "cues": [cue + {"confirmed": intent|None}]}
feedback.context_line(recording_id, ordinal)  # "speaker_confirmed take=1 recording=playful; emphasis 1.20-1.80=instruction" or ""
feedback.eval_labels()                   # export of reference labels
```

Rules for consumers:
- A label applies only to the exact recording ID and, for event labels, to the exact cue kind and rounded span. `annotate` matches exactly, so a label never spreads to another take or to a similar-sounding sample. Never generalize one label into a speaker profile.
- `context_line` emits fixed tokens only. It is safe to append to the context of that same take on replay or hook delivery, and it returns `''` when there is nothing to add or only `unsure` was chosen.
- Keep confirmed (`confirmed`, `source=speaker_confirmed`) visibly separate from inferred cue fields.
- No label is pre-filled for any historic recording, including the re-enactment. The database starts empty.

## Install

The Mac app looks for `~/Library/Application Support/Pitch/runtime/feedback/tool.py`, or for `PITCH_FEEDBACK_HELPER`. If neither exists, the menus stay hidden and the app behaves as before. `scripts/install_runtime.py` must list `feedback/tool.py` (owned by the lead).

Tests: `/usr/bin/python3 -B -m unittest discover -s tests/feedback -v` uses a temp database only. Each test also asserts that the user's real file was not modified.
