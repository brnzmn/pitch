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


def render(text, cues, passages=()):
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
        notes.append((rank, -cue["confidence"], cue["start"], line + ".", tone_note, cue["end"], kind))
    ranked = sorted(notes)
    confirmations = [n for n in ranked if n[0] == 0]
    # The manual prompt can describe the meaning of particular words as well
    # as their delivery. Reserve space for a measured cue when one is available.
    lines = [n[3] for n in confirmations]
    signals = [n for n in ranked if n[0] != 0]
    localized = [n for n in signals if n[0] <= 3 and n[6] != "shout"]
    if localized:
        localized.sort(key=lambda n: (n[6] != "laughter", n[0], n[1]))
    merged = None
    for passage in passages:
        if len(lines) >= MAX_NOTES - bool(signals):
            break
        source = passage.get("source")
        if source not in ("words", "inference", "audio") or len(passage["quote"]) > 160:
            continue
        description = {"words": "Words", "inference": "Possible reading", "audio": "Delivery estimate"}[source]
        location = (f" ({passage['start']:.2f}–{passage['end']:.2f} s)" if "start" in passage else "")
        line = f'{description} · {passage["title"]} around “{passage["quote"]}”{location}.'
        if localized and not merged and "start" in passage:
            best = localized[0]
            if passage["start"] <= best[2] and best[5] <= passage["end"]:
                line += " " + best[3]
                merged = best
        lines.append(line)
    preferred = [n for n in signals if n[4]][:1]
    if preferred and localized and not merged and len(lines) > len(confirmations) and len(lines) + 2 > MAX_NOTES:
        lines.pop()  # Keep the localized event and the distinct tone measurement.
    chosen = dict.fromkeys(lines)
    for note in (localized[:1] if passages and not merged else []) + preferred + signals:
        if note == merged:
            continue
        if len(chosen) >= MAX_NOTES:
            break
        chosen.setdefault(note[3], None)
    if not chosen:
        return ""
    if not passages:
        chosen = dict.fromkeys(n[3] for n in sorted(ranked, key=lambda n: n[2]) if n[3] in chosen)
    lines = ["- " + line for line in list(chosen)[:MAX_NOTES]]
    return "Voice notes from the dictation. Explicit directions in the message take precedence.\n" + "\n".join(lines)
