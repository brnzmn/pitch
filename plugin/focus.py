"""Contrastive word focus: one word acoustically standing out from its own phrase.

focus_cues(words, frames, submitted) -> list of ordinary "emphasis" cue dicts.

Inputs are the same ones pitch.py already has after alignment:
  words      pitch-align word list: [{"word", "start", "end"}, ...] (seconds)
  frames     voiced frames [[t, hz, db], ...] (aligner "voiced" when present, else analyzer)
  submitted  the text the user actually sent

Each word is compared only with the other words of its own phrase, using four
standard prominence correlates, each in a natural unit and clipped so that one
tracking artifact (an octave jump, a breath pause) cannot carry a cue alone:

  pitch     upper pitch of the word above the phrase's declination line (per 3 st)
  level     loudest frame of the word above the phrase's typical word level (per 4 dB)
  length    duration per syllable against the phrase norm, final-word lengthening
            discounted (per +60 %)
  pause     silence just before the word, beyond an ordinary 100 ms joint (per 150 ms)

A cue is emitted only when one word clearly wins its phrase: a high total score,
a clear margin over every non-adjacent word, two correlates present and at least
one of them pitch or level (length plus pause alone is a hesitation, not focus).
The word must map to exactly one submitted word through pitch.word_positions;
an ASR disagreement is accepted only when both flanking contexts anchor the gap
to exactly one submitted word. Long dictation is cut into phrases and capped.

The cue is evidence that a word was acoustically set apart, never a meaning.
"""
import difflib
import math
import re

KIND = "emphasis"
PHRASE_BREAK_S = 0.6       # a silence this long starts a new phrase
PHRASE_MAX_WORDS = 14      # longer runs are split so neighbours stay local
MIN_PHRASE_WORDS = 3       # measured words needed for a baseline
MIN_FRAMES = 3             # voiced frames needed to measure a word
MIN_SCORE = 3.5            # sum of four clipped correlates (max 6)
MIN_MARGIN = 1.5           # over the best non-adjacent word in the phrase
MIN_PART = 0.5             # a correlate "counts" from here
MIN_TONAL = 0.75           # pitch or level must reach this
WORDS_PER_CUE = 15         # dictation cap: at most one cue per this many words
MAX_CUES = 3
FILLERS = {"um", "uh", "er", "erm", "hmm", "mm", "ah", "oh"}
CLAUSE_MARK = re.compile(r"[.,;:!?—–]|\s-\s")


def _pitch():
    import pitch  # lazy: pitch.py may import this module
    return pitch


def syllables(word):
    w = word.lower().strip("'")
    n = len(re.findall(r"[aeiouy]+", w))
    if w.endswith("e") and n > 1 and not w.endswith(("le", "ee")):
        n -= 1
    return max(1, n)


def _median(values):
    ordered = sorted(values)
    mid = len(ordered) // 2
    return ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2


def _theil_sen(xs, ys):
    slopes = [(ys[j] - ys[i]) / (xs[j] - xs[i]) for i in range(len(xs)) for j in range(i + 1, len(xs))
              if xs[j] != xs[i]]
    slope = _median(slopes) if slopes else 0.0
    return _median([y - slope * x for x, y in zip(xs, ys)]), slope


def _clip(x):
    return max(-1.0, min(1.5, x))


def punctuation_breaks(audio_tokens, submitted, pitch):
    """Audio indices that start a new clause per the submitted punctuation.

    Only words the recognizer and the submitted text agree on (exact matched
    blocks, both neighbours matched) can move a boundary; a sentence start or a
    comma pause is a routine pitch reset, not focus."""
    spans = [(m.start(), m.end()) for m in pitch.WORD.finditer(submitted)]
    visible = pitch.tokens(submitted)
    to_visible = {}
    matcher = difflib.SequenceMatcher(None, audio_tokens, visible, autojunk=False)
    for a, b, size in matcher.get_matching_blocks():
        for k in range(size):
            to_visible[a + k] = b + k
    breaks = set()
    for i in range(1, len(audio_tokens)):
        j, prev = to_visible.get(i), to_visible.get(i - 1)
        if j is not None and prev == j - 1 and CLAUSE_MARK.search(submitted[spans[j - 1][1]:spans[j][0]]):
            breaks.add(i)
    return breaks


def phrases(audio, breaks=frozenset()):
    """Split aligned words into local phrases at clause marks and long silences, capped in length."""
    out, run = [], []
    for i, (_, start, _) in enumerate(audio):
        if run and (i in breaks or start - audio[run[-1]][2] >= PHRASE_BREAK_S or len(run) >= PHRASE_MAX_WORDS):
            out.append(run)
            run = []
        run.append(i)
    if run:
        out.append(run)
    return out


def score_phrase(audio, run, frames):
    """Return [(score, index, parts, measures)] for measurable words of one phrase."""
    measured = {}
    for i in run:
        token, start, end = audio[i]
        inside = [f for f in frames if start <= f[0] <= end]
        if len(inside) >= MIN_FRAMES and end - start >= .06:
            st = sorted(12 * math.log2(f[1] / 100) for f in inside)
            measured[i] = {"st": st, "db": [f[2] for f in inside]}
    if len(measured) < MIN_PHRASE_WORDS:
        return []
    mids = {i: (audio[i][1] + audio[i][2]) / 2 for i in measured}
    base, slope = _theil_sen([mids[i] for i in measured], [_median(m["st"]) for m in measured.values()])
    level = _median([_median(m["db"]) for m in measured.values()])
    per_syllable = _median([(audio[i][2] - audio[i][1]) / syllables(audio[i][0]) for i in run])
    if per_syllable <= 0:
        return []
    scored = []
    for i, m in measured.items():
        token, start, end = audio[i]
        semis = m["st"][int(.8 * (len(m["st"]) - 1))] - (base + slope * mids[i])
        level_db = max(m["db"]) - level
        ratio = (end - start) / syllables(token) / per_syllable
        if i == run[-1]:
            ratio /= 1.6  # phrase-final lengthening is routine
        parts = {"pitch": _clip(semis / 3), "level": _clip(level_db / 4), "length": _clip((ratio - 1) / .6)}
        if i == run[0]:
            # A clause restarts high after its boundary: half credit for pitch, no pause term.
            parts["pitch"] /= 2
            parts["pause"] = 0.0
        else:
            parts["pause"] = _clip((start - audio[i - 1][2] - .1) / .15)
        scored.append((sum(parts.values()), i, parts,
                       {"semitones": semis, "levelDb": level_db, "durationRatio": ratio}))
    return scored


def winner(scored):
    """The single clearly prominent word of a phrase, or None."""
    if not scored:
        return None
    best = max(scored, key=lambda s: s[0])
    score, i, parts, _ = best
    rivals = [s[0] for s in scored if abs(s[1] - i) > 1]
    if score < MIN_SCORE or (rivals and score - max(rivals) < MIN_MARGIN):
        return None
    if sum(p >= MIN_PART for p in parts.values()) < 2 or max(parts["pitch"], parts["level"]) < MIN_TONAL:
        return None
    return best


def focus_cues(words, frames, submitted):
    """Emphasis cues with focusWord (1-based index into submitted) for clearly focused words."""
    pitch = _pitch()
    audio, previous = [], 0
    for entry in words:
        parts = pitch.tokens(entry.get("word", "")) if isinstance(entry.get("word"), str) else []
        start, end = entry.get("start"), entry.get("end")
        if len(parts) != 1 or not all(pitch.bounded_number(x) for x in (start, end)) or not previous <= start < end:
            return []
        previous = start
        audio.append((parts[0], start, end))
    frames = [f for f in frames if isinstance(f, (list, tuple)) and len(f) == 3
              and all(pitch.bounded_number(x) for x in f) and 40 <= f[1] <= 1000]
    visible = pitch.tokens(submitted)
    if len(audio) < MIN_PHRASE_WORDS or not frames or not visible:
        return []

    found = []
    for run in phrases(audio, punctuation_breaks([a[0] for a in audio], submitted, pitch)):
        best = winner(score_phrase(audio, run, frames))
        if not best or audio[best[1]][0] in FILLERS:
            continue
        score, i, _, measures = best
        _, start, end = audio[i]
        cue = {"kind": KIND, "start": round(start, 2), "end": round(end, 2),
               "confidence": round(min(.85, .6 + (score - MIN_SCORE) * .125), 3),
               "semitones": round(max(-24, min(24, measures["semitones"])), 2),
               "levelDb": round(max(-60, min(60, measures["levelDb"])), 2),
               "durationRatio": round(max(0, min(20, measures["durationRatio"])), 2)}
        probe = dict(cue)
        pitch.word_positions(words, submitted, [probe], 0)
        if "words" in probe and probe["words"][0] == probe["words"][1]:
            index = probe["words"][0]
        elif "betweenWords" in probe and probe["betweenWords"][1] - probe["betweenWords"][0] == 2:
            index = probe["betweenWords"][0] + 1  # ASR misheard it; both sides anchor exactly one word
            cue["betweenWords"] = probe["betweenWords"]
        else:
            continue
        if not 1 <= index <= len(visible) or visible[index - 1] in FILLERS:
            continue
        cue["words"] = [index, index]
        cue["focusWord"] = index
        found.append(cue)

    cap = min(MAX_CUES, max(1, len(audio) // WORDS_PER_CUE))
    found = sorted(found, key=lambda c: -c["confidence"])[:cap]
    return sorted(found, key=lambda c: c["start"])
