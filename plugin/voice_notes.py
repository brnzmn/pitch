"""Render conservative delivery notes from validated, take-scoped cues."""

import re

WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)*", re.UNICODE)
MAX_NOTES = 4
MAX_PASSAGE_WORDS = 8
MAX_PASSAGE_CHARS = 72
MAX_UNANCHORED_LAUGH_SECONDS = 3
MAX_LAUGH_WINDOW_SECONDS = 8
INTENT = {
    "playful": "playful or teasing",
    "appreciation": "sincere appreciation",
    "correction": "a correction",
    "question": "a question",
    "instruction": "an emphatic instruction",
    "unsure": "uncertain",
}


class Transcript:
    def __init__(self, text):
        self.text = text
        self.words = list(WORD.finditer(text))
        self.tokens = [word[0].casefold().replace("’", "'") for word in self.words]
        self.occurrences = {}
        for index, token in enumerate(self.tokens):
            self.occurrences.setdefault(token, []).append(index)

    def passage(self, bounds):
        if not bounds or len(bounds) != 2:
            return None
        first, last = bounds
        if not (type(first) is int and type(last) is int and 1 <= first <= last <= len(self.words)):
            return None
        if last - first + 1 > MAX_PASSAGE_WORDS:
            return None
        start = self.words[first - 1].start()
        end = self.words[last - 1].end()
        if end - start > MAX_PASSAGE_CHARS:
            return None
        excerpt = " ".join(self.text[start:end].split())
        needle = self.tokens[first - 1:last]
        length = len(needle)
        matches = [i for i in self.occurrences[needle[0]] if self.tokens[i:i + length] == needle]
        ordinal = f" (occurrence {matches.index(first - 1) + 1} of {len(matches)})" if len(matches) > 1 else ""
        return f"“{excerpt}”{ordinal}"

    def flanks(self, cue):
        after = self.passage((cue.get("afterWord"), cue.get("afterWord")))
        before = self.passage((cue.get("beforeWord"), cue.get("beforeWord")))
        if after and before and cue["afterWord"] < cue["beforeWord"]:
            return f"between {after} and {before}"
        if after and not before:
            return f"after {after}"
        if before and not after:
            return f"before {before}"
        return None

    def bracket(self, cue):
        bounds = cue.get("betweenWords")
        if bounds and bounds[0] < bounds[1]:
            left, right = (self.passage((index, index)) for index in bounds)
            if left and right:
                return f"between {left} and {right}"
        return None


def repeat_line(cue, passage):
    if not passage or cue["words"][0] != cue["words"][1]:
        return ""
    movement = cue.get("moveSemitones", 0)
    pitch = cue.get("semitones", 0)
    level = cue.get("levelDb", 0)
    ratio = cue.get("durationRatio", 1)
    differences = [
        (abs(movement) / 3, "Pitch rose on" if movement > 0 else "Pitch fell on", ""),
        (abs(pitch) / 2, "Higher pitch on" if pitch > 0 else "Lower pitch on", " compared with the other repetitions"),
        (abs(level) / 6, "Louder speech on" if level > 0 else "Quieter speech on", " compared with the other repetitions"),
        (max(ratio, 1 / ratio) / 1.5 if ratio > 0 else 0,
         "Longer delivery on" if ratio > 1 else "Shorter delivery on", " compared with the other repetitions"),
    ]
    strength, description, comparison = max(differences, key=lambda item: item[0])
    return f"{description} {passage}{comparison}" if strength >= 1 else ""


def describe(transcript, cue, laughter):
    # Lower rank gives confirmed and precisely located observations first pick.
    kind = cue["kind"]
    passage = transcript.passage(cue.get("words"))
    bracket = transcript.bracket(cue)
    flanks = transcript.flanks(cue)
    if kind == "speaker_confirmed" and cue.get("speakerIntent") in INTENT:
        meaning = INTENT[cue["speakerIntent"]]
        if cue.get("scope") == "recording":
            return 0, f"Speaker marked recording {cue['recording']} as {meaning}", False
        if cue.get("scope") == "event":
            location = bracket or flanks or (f"around {passage}" if passage else "")
            event = "the passage " + location if location else "this passage"
            return 0, f"Speaker marked {event} as {meaning}", True
    if kind == "emphasis":
        if bracket:
            return 2, f"Emphasis heard {bracket}", True
        index = cue.get("focusWord")
        if focused := transcript.passage((index, index)):
            return 1, f"Stress on {focused}", False
        if passage:
            return 2, f"Emphasis on {passage}", False
    if kind == "laughter":
        if flanks:
            return 1, f"Laughter centered {flanks}", True
        if bracket:
            return 2, f"Laughter detected {bracket}", True
        if passage:
            return 1, f"Laughter overlaps {passage}", True
        if cue["end"] - cue["start"] <= MAX_UNANCHORED_LAUGH_SECONDS:
            return 4, "Laughter detected in this interval", True
    if kind == "measured_delivery" and (line := repeat_line(cue, passage)):
        return 2, line, False
    if kind == "shout":
        if bracket:
            return 3, f"Possible raised vocal effort {bracket}", True
        if passage:
            return 3, f"Possible raised vocal effort around {passage}", True
    if kind == "isolated_word":
        if bracket:
            left, right = cue["betweenWords"]
            # With one unrecognized word inside verified flanks, the quote
            # identifies the submitted passage while leaving the sound unassigned.
            if right - left == 2 and (bounded := transcript.passage((left, right))):
                return 3, f"Drawn-out sound in the passage {bounded}", True
            return 3, f"Drawn-out sound {bracket}", True
        if passage:
            return 3, f"Drawn-out delivery on {passage}", True
    if (kind == "voice_reading" and cue.get("windowLaughter", 0) >= .5
            and cue["end"] - cue["start"] <= MAX_LAUGH_WINDOW_SECONDS
            and not any(event["start"] < cue["end"] and cue["start"] < event["end"]
                        for event in laughter.get(cue["recording"], []))):
        return 5, "Possible laughter somewhere in this window", True
    return None


def render(text, cues, recordings=None):
    cues = [c for c in cues if type(c["recording"]) is int and c["recording"] > 0
            and 0 <= c["start"] < c["end"] and 0 <= c["confidence"] <= 1]
    if not cues:
        return ""
    transcript = Transcript(text)
    joined = (recordings or max(c["recording"] for c in cues)) > 1
    laughter = {}
    for cue in cues:
        if cue["kind"] == "laughter" and describe(transcript, cue, {}) is not None:
            laughter.setdefault(cue["recording"], []).append(cue)
    notes = []
    for cue in cues:
        observation = describe(transcript, cue, laughter)
        if not observation:
            continue
        rank, line, timed = observation
        details = []
        if joined and cue.get("scope") != "recording":
            details.append(f"recording {cue['recording']}")
        if timed:
            details.append(f"{cue['start']:.2f}–{cue['end']:.2f} s")
        if details:
            line += " (" + ", ".join(details) + ")"
        notes.append((rank, -cue["confidence"], cue["recording"], cue["start"], "- " + line + "."))
    if not notes:
        return ""
    ranked = sorted(notes)
    representatives = {}
    for note in ranked:
        if note[0] <= 3:
            representatives.setdefault(note[2], note)
    # Keep confirmations first. Give each take with a located observation a
    # slot before filling the remaining lines with more cues from the same take.
    top = []
    for note in [n for n in ranked if n[0] == 0] + list(representatives.values()) + ranked:
        if note[-1] not in {item[-1] for item in top}:
            top.append(note)
        if len(top) == MAX_NOTES:
            break
    lines = [item[-1] for item in sorted(top, key=lambda item: (item[2], item[3]))]
    return "Voice notes from the dictation. Explicit directions in the message take precedence.\n" + "\n".join(lines)
