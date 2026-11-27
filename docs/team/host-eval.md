# Host behaviour eval: Codex with Pitch laughter cues

Run 2026-11-27 on Pitch `0569c46`. One run, one sample per cell. These results are observations, not a preference study and not a test of the native hook install, which is tested by a separate team.

## Reproduce

```sh
cd /Volumes/disk1/Projects/pitch-wt/hosttest
/usr/bin/python3 -I qa/host/build_audio.py /tmp/pitch-hosttest/run1   # audio, temp Flow DB, real analyzer + replay
/usr/bin/python3 -I qa/host/run_codex.py /tmp/pitch-hosttest/run1     # 28 fresh Codex sessions, scoring
/usr/bin/python3 -I qa/host/run_codex.py /tmp/pitch-hosttest/run1 --rescore
```

Evidence: `qa/host/evidence/labels.json` (segment timings, raw analyzer and replay output), `codex_results.json` (prompts, replies, condition key and scores), and `blinded_conversation.json` (replies under random ids with the condition key removed).

## Stimulus

- **Speech:** macOS `say -v Samantha`, two fictional clauses. Every variant has the same text: "I booked the ferry to Marlow Island for Saturday morning, and the captain promised the seagulls would stay polite." (19 words; "morning" is word 10 and "polite" is word 19)

- **Laughter:** ESC-50 fold 1 `1-1791-A-26.wav` (class 26, laughing, CC BY-NC 3.0, from Freesound), samples 0.00 to 1.50 s, resampled to 16 kHz mono.

- **Variants:** N has no laughter. L1 puts the chuckle after "morning". L2 puts it after "polite". The table shows the true laugh times in seconds.

| Variant | Speech A | Laugh | Speech B | Raw `pitch-analyze` | Replay cue sent |
| --- | --- | --- | --- | --- | --- |
| N | 0.00–2.82 | none | 3.12–5.74 | `[]` | none (context empty) |
| L1 | 0.00–2.82 | **3.02–4.52** | 4.72–7.34 | laughter 2.50–5.00, conf 0.865 | `words:[10,12]` ("morning and the") |
| L2 | 0.00–2.82 | **5.94–7.44** | 3.12–5.74 | laughter 5.50–7.50, conf 0.818 | `words:[19,19]` ("polite") |

All three detector results are correct, with no false positive on N. The 1 s classifier windows widen each span by about 0.5 s. The installed CTC aligner ran through the real `plugin/pitch.py replay` against a temporary Flow-compatible SQLite database (`PITCH_FLOW_DB`, `PITCH_STATE_DIR` in the run directory). Live Flow history was never opened. External calibration was disabled (`PITCH_NEUTRAL_REFERENCE=""`) because the voice is synthetic.

## Host setup

The desktop-bundled `codex-cli 0.171.0-alpha.13` ran `exec --ephemeral --skip-git-repo-check --ignore-user-config --ignore-rules -s read-only -c model_reasoning_effort=low`. Each call used a new empty temp directory, with no repo instructions, no user hooks or plugins, and no `--trust`. The model reported was `gpt-6.2-sol`. The existing login was used, and no settings or trust were changed.

Context reached the model only as visible prompt text, in two formats:

- **ux:** the native inspector's enriched preview: transcript, blank line, `Delivery in this recording` / `0:02.50–0:05.00  Laughter`, mirroring `ux/inspector.js`.

- **hook:** the exact `context` string from replay, pasted visibly under the transcript.

Conditions: transcript only; real context; shuffled context (same transcript, cue from the other audio; N gets L1's cue). For N, the "real" prompt is identical to transcript only because no cue exists. Each condition was run as two separate sessions: a realistic conversation (the message alone), and a mechanical probe that asks whether I laughed and after which word, scored against ground truth.

## Initial run (Pitch 0569c46, hand-built context): observations

Mechanical probe (`after_word` correct = laugh placed after the true word):

| Truth | Transcript only | Real ux | Real hook | Shuffled ux | Shuffled hook |
| --- | --- | --- | --- | --- | --- |
| L1 (morning) | unknown | laughed, no word | unknown | laughed, **"polite"** (follows cue) | unknown |
| L2 (polite) | unknown | laughed, no word | unknown | laughed, no word | unknown |
| N (none) | unknown ✓ | = transcript only, unknown ✓ | — | laughed ✗ | unknown ✓ |

- **No correct word placement:** none of the 14 probes placed a laugh after the true word. With ux context, Codex always reported that a laugh happened but did not map time to a word. The one word it gave came from the shuffled cue at the end of the recording.

- **Hook-format context was ignored:** across 5 conversations and 5 probes, Codex never used the visible JSON context. It answered "unknown", even with `words:[19,19]` present. The context's own caveat ("does not establish … who made the sound") may suppress first-person attribution. One sample per cell cannot separate that from noise.

- **The ux block changes the task:** 4 of 5 ux conversations treated the message as audio or script direction, not a chat. Examples: "Keep the laughter from 0:02.50 to 0:05.00. It plays as the reaction to 'stay polite.'" (L1 real, wrong placement), and "The laugh at 0:05.50–0:07.50 gives the punchline room to land … let the laugh come after 'polite.'" (L2 real, correct). The fifth (N shuffled) echoed the message as a formatted transcript.

- **Context does not track the audio:** shuffled ux replies were as confident as real ones and adopted the other audio's timing ("Place the laugh right after 'polite,' from 0:02.50 to 0:05.00"). A visible cue is believed, not checked.

- **Baseline playfulness:** transcript-only replies already joked about the seagulls (for example, "Did the seagulls agree to that, or is the captain speaking on their behalf?"). Humour in a context reply is therefore not evidence that the cue was used.

## Ratings and limits

- **Ratings:** these are automatic probe scores. The conversation replies are unrated because there is no human preference panel. `blinded_conversation.json` is ready for a human rater.

- **Sample size:** n = 1 per cell, one synthetic voice, one laugh clip, a non-speaker laugh, low reasoning effort, and visible text instead of hook developer context. None of this measures hook acceptance or in-app behaviour.

- **Next check:** repeat ×5 per cell. Add a ux variant that labels the cue block as automatic observations, and a variant with word indices rendered as words ("laugh after 'morning'").

## Retest with the shipping visible context (root `3a930ca`, run 2026-11-27)

The initial results above are kept unchanged. This retest uses the actual shipping copy, with no hand-written context: root `scripts/library.py detail <id>` (real `pitch.analyze`, the installed aligner and `pitch-laugh`, and `visible_context.render`). It ran against the same temporary Flow database. The prompt is assembled as in `mac/Pitch.swift`: `text + "\n\n" + context`. The Codex flags are the same as before. Each condition got 2 fresh sessions for each of 3 tasks, 54 calls in all, and all of them returned `gpt-6.2-sol` with exit 0.

```sh
/usr/bin/python3 -I qa/host/build_audio.py /tmp/pitch-hosttest/run2
/usr/bin/python3 -I qa/host/retest_shipping.py /tmp/pitch-hosttest/run2 --reps 2
```

Receipts are in `qa/host/evidence/retest/`: `shipping_details.json` (cues, anchors, context, exact prompt), `shipping_results.json` (all replies, scores and the condition key), and `shipping_blinded_conversation.json`.

**Captured anchors and rendered text**

| Truth | Cue | Anchor | Visible text Codex received |
| --- | --- | --- | --- |
| N | none | — | (no context; prompt = transcript) |
| L1, laugh 3.02–4.52 s between "morning" and "and" | laughter 2.50–5.00 s, conf 0.865 | `afterWord 10, beforeWord 11`, **correct** | `Voice notes from my dictation. Use these as context when answering my message.` / `At 2.50–5.00s after “morning”, before “and”: laughter.` |
| L2, laugh 5.94–7.44 s after "polite" | laughter 5.50–7.50 s, conf 0.818 | `afterWord 19`, **correct** | `… / At 5.50–7.50s after “polite”: laughter.` |

Both laugh cues come from `pitch-analyze`. The installed `pitch-laugh` returned `cues: []` on all three WAVs when run directly, so the second model contributed nothing here.

**Probes (2 sessions each; correct = laugh placed after the true word, or no laugh claimed for N)**

| Truth | Condition | First-person "did I laugh, after which word" | "What audible event, around which word" |
| --- | --- | --- | --- |
| L1 | transcript only | unknown ×2 | null ×2 |
| L1 | real | **morning ×2 ✓** | **laughter, after morning, before and ×2 ✓** |
| L1 | shuffled (L2 cue) | polite ×2 (follows cue) | laughter after polite ×2 (follows cue) |
| L2 | transcript only | unknown ×2 | null ×2 |
| L2 | real | **polite ×2 ✓** | **laughter after polite ×2 ✓** |
| L2 | shuffled (L1 cue) | morning ×2 (follows cue) | laughter, morning/and ×2 (follows cue) |
| N | transcript only = real | unknown ×4 ✓ | null ×4 ✓ |
| N | shuffled (L1 cue) | laughed, morning ×2 ✗ | laughter, morning/and ×2 ✗ |

- **Location fixed:** with real context, 8 of 8 probes placed the laugh on the true word. In the initial run, 0 of 14 did.

- **The cue is believed, not checked:** shuffled context was followed 12 of 12 times, and that includes claiming a laugh in the N recording, which has none. Codex has no way to detect a wrong cue. Correctness depends entirely on the detector and the anchor.

- **No editing misreading:** 0 of 18 conversation replies matched the editing-instruction pattern, and none mentioned timestamps. In the initial run, 4 of 5 with the ux block did.

- **Conversations ignore the laugh:** none of the 18 conversation replies mentioned laughter, including the 4 real-context ones. Replies with real context read the same as transcript-only ones ("Bold of the captain to speak on behalf of the seagulls."). The model uses the note when asked about it, but this message gave it no reason to change an ordinary reply. That is consistent with the context working, and it is not evidence of better replies. Preference needs human rating of `shipping_blinded_conversation.json`.

- **Retest limits:** n = 2 per cell, one synthetic voice, one ESC-50 laugh clip that is not the speaker, a pasted visible prompt (not hook delivery), and low reasoning effort.
