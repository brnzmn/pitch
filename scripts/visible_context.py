"""Turn bounded acoustic readings into plain-language notes in a user-visible prompt."""
import re

WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)*", re.UNICODE)
NAMES = {"speaker_confirmed": "speaker-confirmed meaning", "voice_reading": "voice reading", "laughter": "laughter", "shout": "possible raised voice", "emphasis": "emphasis",
         "pause": "a pause", "rising_pitch": "rising pitch", "measured_delivery": "a repeated word"}


def render(text, cues):
    words = WORD.findall(text)

    def quote(first, last):
        if not (isinstance(first, int) and isinstance(last, int) and 1 <= first <= last <= len(words)):
            return None
        excerpt = words[first - 1:last]
        if len(excerpt) > 8:
            excerpt = excerpt[:3] + ["…"] + excerpt[-3:]
        return "“" + " ".join(excerpt) + "”"

    lines = []
    # Speaker corrections must remain visible even on a long annotated recording.
    chosen = sorted(cues, key=lambda c: c["kind"] != "speaker_confirmed")[:24]
    for cue in sorted(chosen, key=lambda c: (c.get("recording", 1), c["start"])):
        name = NAMES.get(cue["kind"])
        if name is None:
            continue
        after = quote(cue.get("afterWord"), cue.get("afterWord"))
        before = quote(cue.get("beforeWord"), cue.get("beforeWord"))
        near = quote(*cue["words"]) if "words" in cue else None
        bounds = cue.get("betweenWords", [])
        if after and before:
            location = f" after {after}, before {before}"
        elif after:
            location = f" after {after}"
        elif before:
            location = f" before {before}"
        elif near:
            location = f" near {near}"
        elif len(bounds) == 2:
            inside = quote(bounds[0] + 1, bounds[1] - 1)
            location = f" near {inside}" if inside else ""
        else:
            location = ""
        if cue["kind"] == "measured_delivery":
            name = f"repetition {cue['take']} of {cue['takes']} measured"
            # Pitch tracking can briefly jump an octave in a creaky vowel.
            if "semitones" in cue:
                name += f", {cue['semitones']:+.1f} semitones relative to the other takes"
            name += f", {cue['durationS']:.2f} seconds"
            if "moveSemitones" in cue:
                name += f", pitch changed {cue['moveSemitones']:+.1f} semitones within the word"
        if "focusWord" in cue:
            name = "this word stands out from the surrounding phrase"
        if cue["kind"] == "voice_reading":
            tone = cue.get("deliveryTone")
            ending = cue.get("phraseEnding")
            observations = []
            if "windowLaughter" in cue:
                observations.append("possible laughter somewhere in this interval")
            if tone and tone != "uncertain":
                observations.append(f"the voice may sound {tone}")
            if ending in ("rise","fall"):
                observations.append("the phrase ended with " + ("rising pitch" if ending == "rise" else "falling pitch"))
            if cue.get("ironyScore", 0) >= .5:
                observations.append("the delivery may invite a nonliteral reading if it fits the conversation")
            if not observations:
                continue
            name = ", ".join(observations)
        elif cue["kind"] == "speaker_confirmed":
            labels = {"playful":"playful or teasing", "appreciation":"sincere appreciation", "correction":"a correction",
                      "question":"a question", "instruction":"an emphatic instruction", "unsure":"uncertain"}
            name = "I marked my intended meaning as " + labels[cue["speakerIntent"]]
        lines.append(f"At {cue['start']:.2f}–{cue['end']:.2f}s{location}: {name}.")
    if not lines:
        return ""
    return ("Voice notes from my dictation. Use these as context when answering my message.\n" +
            "\n".join(lines))
