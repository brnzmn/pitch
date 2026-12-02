"""Find a sustained, isolated aligned sound in a longer utterance.

The aligner's voiced-frame track is sampled every 20 ms. Bounding word times
and low surrounding voicing provide independent checks on a CTC word gap.
The timing says nothing about laughter, emotion or why the speaker paused.
"""
from bisect import bisect_left
from statistics import median

import focus


def candidates(words, frames):
    import pitch

    if len(words) < 7 or not frames:
        return []
    tokens = []
    spans = []
    for word in words:
        if not isinstance(word, dict) or not isinstance(word.get("word"), str):
            return []
        parts = pitch.tokens(word["word"])
        start, end = word.get("start"), word.get("end")
        if (len(parts) != 1 or not pitch.bounded_number(start) or not pitch.bounded_number(end)
                or not 0 <= start < end <= pitch.MAX_CAPTURE or spans and start < spans[-1][1]):
            return []
        tokens.append(parts[0])
        spans.append((start, end))

    times = [frame[0] for frame in frames]
    if any(b <= a for a, b in zip(times, times[1:])):
        return []
    measured = []
    for i in range(1, len(spans) - 1):
        start, end = spans[i]
        duration = end - start
        if not .65 <= duration <= 2.5 or tokens[i] in focus.FILLERS:
            continue
        if min(start - spans[i - 1][1], spans[i + 1][0] - end) < .65:
            continue
        left = bisect_left(times, start)
        right = bisect_left(times, end)
        center_voicing = min(1., (right - left) * .02 / duration)
        before = left - bisect_left(times, start - .6)
        after = bisect_left(times, end + .6) - right
        if center_voicing < .40 or max(before, after) > 6:
            continue
        # A long alignment can contain a short burst followed by silence.
        # Require voiced samples through all three portions of the word.
        first_third = bisect_left(times, start + duration / 3)
        last_third = bisect_left(times, end - duration / 3)
        if min(first_third - left, last_third - first_third, right - last_third) < 3:
            continue
        nearby = range(max(0, i - 6), min(len(spans), i + 7))
        baseline = median((spans[j][1] - spans[j][0]) / focus.syllables(tokens[j])
                          for j in nearby if j != i)
        relative = duration / focus.syllables(tokens[i]) / baseline
        if relative >= 2.5:
            measured.append((relative, {"kind": "isolated_word", "start": start, "end": end,
                                        "confidence": round(center_voicing, 2)}))
    return [cue for _, cue in sorted(measured, key=lambda pair: pair[0], reverse=True)]


def located(words, frames, submitted):
    import pitch

    cues = candidates(words, frames)
    if cues:
        pitch.word_positions(words, submitted, cues, 0)
    for cue in cues:
        if "words" in cue and cue["words"][0] == cue["words"][1]:
            return [cue]
        flanks = cue.get("betweenWords")
        if flanks and flanks[1] - flanks[0] == 2:
            return [cue]
    return []
