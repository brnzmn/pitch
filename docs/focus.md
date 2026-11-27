# Contrastive word focus (`plugin/focus.py`)

`focus_cues(words, frames, submitted)` returns `emphasis` cues for a word that clearly stands out
acoustically from its own phrase: "I wanted the BLUE one" vs "I wanted the blue ONE". A cue is
evidence that one word was set apart. It does not say what the speaker meant.

```
pitch-align words ──┐
voiced [t,hz,db] ───┼─► clause phrases ─► score each word vs its phrase ─► clear winner? ─► word_positions ─► cue
submitted text ─────┘   (punctuation,       pitch over declination,       score ≥ 3.5,        exact word, or a
                         ≥0.6 s silence,     level, length/syllable,      margin ≥ 1.5,       one-word ASR slip
                         ≤14 words)          pause before                 2 correlates,       anchored both sides
                                                                          pitch or level
```

## Cue

```json
{"kind": "emphasis", "start": 1.34, "end": 1.54, "confidence": 0.85,
 "words": [3, 3], "focusWord": 3, "semitones": 8.2, "levelDb": 6.2, "durationRatio": 1.76}
```

`focusWord` is the 1-based index into the submitted text. `semitones` is upper pitch above the phrase
declination line. `levelDb` is the loudest frame against the phrase's typical word level.
`durationRatio` is length per syllable against the phrase norm. Confidence runs from 0.60 to 0.85.

## What keeps it quiet

- **Weak evidence:** each correlate is clipped to the range -1 to +1.5. A word needs a total of at least 3.5 out of 6, at least two correlates, and pitch or level among them. Lengthening plus a pause alone reads as hesitation.
- **No clear winner:** the word must beat every non-adjacent word in its phrase by 1.5. Adjacent pairs such as "two days" may share focus.
- **Routine resets:** clause boundaries come from the submitted punctuation, applied only where the ASR and the text agree. A clause-initial word gets half pitch credit and no pause term. Phrase-final lengthening is discounted.
- **ASR mismatch:** the word must map through `pitch.word_positions` to exactly one submitted word. A misheard word ("skap" for "skip") counts only when both flanking contexts anchor a gap of exactly one word. Words absent from the text, and repeated sentences that cannot be anchored uniquely, are dropped.
- **Long dictation:** at most one cue per phrase, one per 15 words and 3 per recording. The highest-confidence cues are kept.

## Dev results (2026-11-27)

These runs use the six StressTest DEV pairs only (12 clips), the shipped `pitch-analyze` and
`pitch-align`, and no personal reference. Run `python3 -I tests/focus/dev_pairs.py PYARROW_DIR` to repeat them.

| Clip | Gold | Emitted |
|---|---|---|
| st-20 / st-21 | *this* / *two days* | this 0.85 / silent |
| st-57 / st-58 | *They* / *the issue* | silent / silent |
| st-65 / st-66 | *political* / *science* | silent / science 0.68 |
| st-104 / st-105 | *James* / *pilot* | James 0.71 / pilot 0.66 |
| st-198 / st-199 | *them* / *leaving* | silent / leaving 0.72 |
| st-200 / st-201 | *skip* (ASR "skap") / *this* | skip 0.76 / this 0.68 |

That gives 7 hits, 0 wrong words and 5 silent clips. Two pairs are fully separated by focus word.
When two words are inserted before the focus word in the submitted text, no cue is misplaced. With
all 12 clips concatenated into one 86-word dictation, the function emits 3 cues (the cap), all on
gold words.

Benign controls produced 0 cues out of 12. Those were 6 macOS `say` neutral reads (two voices,
including a 70-word dictation and an ASR split of "tomorrow") and 6 MUStARD DEV sitcom clips. The
strongest MUStARD candidates, "bats" (5.5) and "brains" (4.4), were ASR words missing from the
submitted text, so they were dropped. `say` ignores `[[emph +]]` for these voices, so TTS cannot
produce focus examples. The synthetic contrastive pair lives in `tests/focus/test_focus.py`.

## Integration (main hook, not done here)

1. In `pitch.analyze()`, run the aligner whenever voiced frames exist. Today it runs only for `cues or repeats`.
2. After `word_positions(words, text, cues, 0)`, call `cues.extend(focus.focus_cues(words, frames, text))`. Pass `frames` as the aligner `voiced` list when present, otherwise the analyzer `voiced` list (the same choice as repeat cues). Running `word_positions` again on a focus cue is idempotent.
3. Add `"focusWord"` to `CUE_KEYS`. Otherwise `emitted()` strips it and the cue falls back to a plain `emphasis` span.
4. Bump the prepared-cache suffix in the `analyze()` key so cached cues get recomputed.
5. Add one guide line in `context()`: an emphasis cue with `focusWord` marks that word as acoustically set apart from its phrase by pitch, level or length. It is delivery evidence, not a meaning.
6. Optionally drop analyzer `emphasis` cues that overlap a focus cue, to avoid double-reporting.
