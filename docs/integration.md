# Wispr Flow to Codex

Pitch uses the dictation gesture and text insertion that Flow already supplies. On a Codex prompt submission, the plugin checks Flow’s local history for the audio that produced the submitted text. Flow must retain history locally for this adapter to work. Flow’s microphone and transcription settings stay under the user’s control. The Pitch hook itself runs offline. [Flow’s local data settings](https://docs.wisprflow.ai/articles/4465314211-Delete-transcripts-and-history-in-Wispr-Flow)

## Install boundary

Build the native analyzer into `plugin/bin/pitch-analyze` before installing the local marketplace. The Codex plugin manifest enables one `UserPromptSubmit` command. The local hook uses macOS’s `/usr/bin/python3` and its standard library. The optional word aligner lives at `~/Library/Application Support/Pitch/align/bin/pitch-align`.

Codex installs the plugin from the repo marketplace. In the desktop app, choose **Review hooks** in the composer or **Settings → Hooks** to trust the installed definition. Updated scripts can require another trust review. Desktop and CLI installations and trust must be checked on the surface where the user dictates. [Codex bundled hooks](https://developers.openai.com/codex/hooks#plugin-bundled-hooks) · [Codex plugin packaging](https://developers.openai.com/plugins/build/plugins)

## How the match works

- The hook reads `History` from `~/Library/Application Support/Wispr Flow/flow.sqlite` through a read-only SQLite URI and checks the indexed recording start times. It uses the last completed paste into `com.openai.codex`. Recording duration determines when dictation ended, so a long take can still qualify immediately after release.
- The complete submitted text must match one capture or an uninterrupted sequence of Flow pastes. The adapter preserves case, punctuation, accents and word order, and normalizes Unicode composition and whitespace. A submission can join several takes. An intervening paste in another app, a typed edit, an ambiguous repeated take, an archived recording, a gap over 90 seconds, or submission more than 90 seconds after recording ends returns an ordinary prompt.
- Flow does not provide a reliable Codex turn identifier in the inspected rows. A manually typed or copied duplicate of one recent, unclaimed capture is indistinguishable from its original paste. For stronger provenance, a future capture surface needs to carry a unique recording identifier into the prompt.
- Matching captures are claimed together in a separate local state database under `~/Library/Application Support/Pitch`. Retries of the same session, turn and text return the same context. A different turn cannot reclaim an already delivered recording. Flow history is read-only throughout.
- The analyzer evaluates each WAV locally. Event times are relative to the start of the indicated capture. The optional local aligner supplies event word indices only where overlapping, time-aligned speech can be uniquely located in the submitted words. When the central word differs between recognizers or an event falls in a gap, two unique three-word phrases can establish exclusive flanking indices (`betweenWords`). An ambiguous alignment keeps its time range. The displayed indices count words across the entire submitted message starting at one. Several takes retain their individual recording numbers.
- Codex places hook output in developer context. Pitch transmits a fixed event vocabulary, recording ordinals, numeric times, confidence scores and optional word indices. Captured text, inferred motives, classifier strings and screen content are excluded. The plugin never rewrites the user’s text. [Codex event contract](https://developers.openai.com/codex/hooks#userpromptsubmit)
- The synchronous inference budget is 7.5 seconds. Audio takes priority over optional alignment. On missing history, a broken model, or an analysis timeout, ordinary dictation continues. The optional `warm --watch` process fills the local cue cache shortly after Flow finishes a take. It polls once a second, checks recent Codex history, and avoids running the model again on a cached capture. Warm state contains numeric cues and hashes. Transient audio files live in a process-owned temporary directory.

## Entry points

From the project checkout, run the integration tests with `/usr/bin/python3 -B -m unittest discover -s tests/flow -v`. These use a temporary Flow database, fake acoustic results and the command defined in the **actual plugin hook manifest**.

| Entry point | Input | Output |
| --- | --- | --- |
| `plugin/pitch.py hook` | Codex hook event JSON on standard input | Codex hook context, or empty success |
| `plugin/pitch.py replay --id RECORDING_ID` | One existing Flow recording ID, with more `--id` arguments for consecutive takes | JSON with cues and the exact context the adapter would attach. Runs independently of claims and recency. |
| `plugin/pitch.py warm` | Recently completed Flow dictations for Codex | Local observations prepared for subsequent hook calls |
| `plugin/pitch.py warm --watch` | Same as warm, until stopped | Reuses the cache while submissions remain independently matched and claimed |

`PITCH_FLOW_DB`, `PITCH_ANALYZER`, `PITCH_ALIGNER` and `PITCH_STATE_DIR` select a different local database, executable or state directory for testing. Audio is passed as a WAV path. The analyzer writes `{duration,cues:[{kind,start,end,confidence}]}`. The aligner writes `{words:[{word,start,end}]}`. Both use seconds from the beginning of the WAV.

Wispr’s history schema is a local implementation detail. A future Flow update that changes it can disable context until the adapter is updated. Recordings from Codex’s built-in microphone require a separate capture adapter.
