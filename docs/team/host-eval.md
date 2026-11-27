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

## Observations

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
