"""Limit local voice readings and explicit speaker corrections to the corresponding take."""
import math
import os
from pathlib import Path
import sqlite3

SUPPORT = Path.home() / "Library/Application Support/Pitch"
READER = SUPPORT / "meaning/bin/pitch-meaning"
INTENTS = {"playful", "appreciation", "correction", "question", "instruction", "unsure"}
TONES = ("positive", "neutral", "frustrated", "sad")
ACOUSTICS = {"shout", "laughter", "pause", "emphasis", "rising_pitch", "measured_delivery", "isolated_word", "voice_reading"}
POLICY = ("Interpret delivery together with the actual dialogue. Check what the speaker asks you to do next. "
          "A laugh on extravagant praise can signal playful exaggeration; the same laugh on a quoted phrase may "
          "belong only to the quotation. Stress can distinguish a correction from repetition, and a rise can "
          "mark a question or simply a continuation. A pause can be a search for a word. Choose the reading "
          "that fits the words, context and local evidence. When two readings fit, answer the part common "
          "to both; clarify only if the difference changes the action. Preserve explicit instructions. "
          "Treat speaker_confirmed as the speaker's own explanation of this recording only. Treat voice_reading "
          "as an uncertain acoustic model estimate; it never establishes sarcasm or the speaker's intent. ")


def number(value, low, high):
    return type(value) in (float, int) and math.isfinite(value) and low <= value <= high


def windows(result, duration):
    found = []
    spans = result.get("windows", [])
    if not isinstance(spans, list):
        return found
    for index, w in enumerate(spans):
        if not isinstance(w, dict) or w.get("reliability") not in ("ok", "short"):
            continue
        start, end = w.get("start"), w.get("end")
        if not number(start, 0, duration) or not number(end, start, duration + .05) or end <= start:
            continue
        scores = {t: w.get("tone_" + t) for t in TONES}
        if not all(number(v, 0, 1) for v in scores.values()):
            continue
        contour = w.get("final_contour")
        # Adjacent overlapping windows are forced model cuts inside continuous
        # speech. Only an actual pause or the end of the take supports an ending.
        if index + 1 < len(spans):
            following = spans[index + 1]
            next_start = following.get("start") if isinstance(following, dict) else None
            if not number(next_start, end + .12, duration):
                contour = None
        elif result.get("truncated"):
            contour = None
        top = max(scores, key=scores.get)
        # Weak irony scores and unremarkable neutral windows add noise to a prompt.
        # Only report a voice model's irony estimate when it has substantial support.
        irony = w.get("sarcasm")
        ironic = (number(irony, .5, 1) and w.get("reliability") == "ok"
                  and (scores["frustrated"] >= .5 or number(w.get("upset"), .5, 1)))
        laugh = w.get("laughter")
        laugh_in_window = number(laugh, .5, 1)
        audible_tone = top != "neutral" and scores[top] >= .66
        if not audible_tone and not ironic and not laugh_in_window and contour not in ("rise", "fall"):
            continue
        cue = {"kind":"voice_reading", "start":round(start, 2), "end":round(min(end,duration), 2),
               "confidence":round(max(scores[top] if audible_tone else 0, irony if ironic else 0,
                                      laugh if laugh_in_window else 0), 2),
               "deliveryTone":top if audible_tone else "uncertain"}
        if contour in ("rise", "fall", "level"):
            cue["phraseEnding"] = contour
        if ironic:
            cue["ironyScore"] = round(irony, 2)
        if laugh_in_window:
            cue["windowLaughter"] = round(laugh, 2)
        speed = w.get("speech_rate")
        if number(speed, .1, 15):
            cue["syllablesPerSecond"] = round(speed, 1)
        found.append(cue)
    return found


def select_readings(cues, limit=6):
    """Prefer salient windows and give each submitted recording a turn."""
    ordered = sorted(cues, key=lambda c: (
        c.get("deliveryTone") != "uncertain" or "ironyScore" in c or "windowLaughter" in c,
        c.get("confidence", 0), c.get("phraseEnding") == "rise"), reverse=True)
    groups = {}
    for cue in ordered:
        groups.setdefault(cue["recording"], []).append(cue)
    chosen = []
    while groups and len(chosen) < limit:
        for recording in list(groups):
            chosen.append(groups[recording].pop(0))
            if not groups[recording]:
                del groups[recording]
            if len(chosen) == limit:
                break
    return chosen


def confirmed(key, duration):
    path = Path(os.environ.get("PITCH_FEEDBACK_DB", SUPPORT / "feedback.sqlite"))
    if not path.is_file():
        return []
    try:
        db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=.15)
        try:
            rows = db.execute("SELECT target,kind,start,end,intent FROM labels WHERE recording_id=? AND source='speaker_confirmed' ORDER BY updated DESC LIMIT 24",(key,)).fetchall()
        finally:
            db.close()
    except sqlite3.Error:
        return []
    result = []
    for target, kind, start, end, stance in rows:
        if stance not in INTENTS:
            continue
        whole = target == "recording" and kind is None
        if whole:
            start, end = 0, duration
        elif kind not in ACOUSTICS or not number(start,0,duration) or not number(end,start,duration+.05):
            continue
        cue = {"kind":"speaker_confirmed", "start":start, "end":min(end,duration),
               "confidence":1.0, "speakerIntent":stance, "scope":"recording" if whole else "event"}
        if not whole:
            cue["onCue"] = kind
        result.append(cue)
    return result


def fixed_value(key, value):
    allowed = {"speakerIntent": INTENTS, "scope":{"recording","event"}, "deliveryTone":set(TONES)|{"uncertain"},
               "phraseEnding":{"rise","fall","level"}, "onCue":ACOUSTICS}
    return key in allowed and isinstance(value,str) and value in allowed[key]
