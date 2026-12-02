"""Describe the selected recording for the Mac clipboard and waveform review."""

from pitch import emitted
from voice_notes import MAX_NOTES, Transcript, describe


# Manual copy can describe a measured interval even without a verified word.
INTERVALS = {
    "shout": "Possible raised vocal effort",
    "emphasis": "Emphasis heard",
    "isolated_word": "Drawn-out sound",
    "laughter": "Laughter detected",
    "pause": "Pause",
    "rising_pitch": "Rising pitch",
}
ENDINGS = {"rise": "Pitch rose at the end", "fall": "Pitch fell at the end", "level": "Pitch stayed level at the end"}


def overlaps(a, b):
    return a["start"] < b["end"] and b["start"] < a["end"]


def render(text, cues):
    transcript = Transcript(text)
    cues = [c for c in map(emitted, cues) if c and c["recording"] == 1
            and 0 <= c["start"] < c["end"] and 0 <= c["confidence"] <= 1]
    laughter = {1: [c for c in cues if c["kind"] == "laughter"]}
    labels = [c for c in cues if c["kind"] == "speaker_confirmed"]
    notes = []
    for cue in cues:
        kind = cue["kind"]
        observation = describe(transcript, cue, laughter)
        tone_note = False
        if kind == "voice_reading":
            parts = [observation[1]] if observation else []
            tone = cue.get("deliveryTone")
            if not any(overlaps(cue, label) for label in labels):
                if tone in ("positive", "sad", "neutral", "frustrated"):
                    parts.append(f"The model estimates a {tone} tone")
                    tone_note = True
                if cue.get("ironyScore", 0) >= .5:
                    parts.append("The model also flagged possible irony" if parts else "The model flagged possible irony")
                    tone_note = True
            if ending := ENDINGS.get(cue.get("phraseEnding")):
                parts.append(ending)
            if not parts:
                continue
            line = ". ".join(parts)
            # A whole-window reading need not belong to any one word in it.
            rank, timed = (4 if tone_note or observation else 6), True
        elif observation:
            rank, line, timed = observation
        elif kind in INTERVALS:
            line = INTERVALS[kind]
            if anchor := transcript.bracket(cue) or transcript.flanks(cue):
                line += " " + anchor
            elif passage := transcript.passage(cue.get("words")):
                line += f" around {passage}"
            rank, timed = (3 if kind == "shout" else 6), True
        elif kind == "measured_delivery" and cue.get("take") and cue.get("takes"):
            passage = transcript.passage(cue.get("words"))
            word = f" on {passage}" if passage else ""
            line = f"Repeated delivery{word}, take {cue['take']} of {cue['takes']}"
            rank, timed = 6, True
        else:
            continue
        if timed:
            location = f"{cue['start']:.2f}–{cue['end']:.2f} s"
            if kind == "voice_reading" and (bounds := cue.get("words")):
                first, last = bounds
                if 1 <= first <= last <= len(transcript.words):
                    passage = transcript.passage(bounds) or f"words {first}–{last}"
                    location += f", window overlaps {passage}"
            line += f" ({location})"
        notes.append((rank, -cue["confidence"], cue["start"], line + ".", tone_note))
    if not notes:
        return ""

    ranked = sorted(notes)
    # Keep the speaker's explanations first and include a phrase estimate when
    # available, even if a long dictation has many strong acoustic cues.
    preferred = [n for n in ranked if n[0] == 0] + [n for n in ranked if n[4]][:1]
    by_line = {}
    for note in preferred + ranked:
        by_line.setdefault(note[3], note)
        if len(by_line) == MAX_NOTES:
            break
    lines = ["- " + n[3] for n in sorted(by_line.values(), key=lambda n: n[2])]
    return "Voice notes from the dictation. Explicit directions in the message take precedence.\n" + "\n".join(lines)
