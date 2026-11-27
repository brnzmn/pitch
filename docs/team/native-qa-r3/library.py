"""Synthetic Pitch library for native QA. Invented dictations only.

Prompt context is built by the INSTALLED runtime code (pitch.context and
conversation.confirmed), reading labels from PITCH_FEEDBACK_DB (a temp file).
"""
import json
import os
import sys
from pathlib import Path

RT = Path.home() / "Library/Application Support/Pitch/runtime"
sys.path.insert(0, str(RT / "plugin"))
assert os.environ.get("PITCH_FEEDBACK_DB", "").startswith("/tmp/pitchqa/"), "refusing: feedback DB must be a temp fixture"
import conversation  # noqa: E402
import pitch  # noqa: E402

ITEMS = [
    {"id": "fx-1", "date": "2026-11-27 09:00:00.000 +00:00", "title": "Ship the onboarding copy today, and keep the tone light."},
    {"id": "fx-2", "date": "2026-11-27 08:42:00.000 +00:00", "title": "Can you summarise the three open questions from the demo?"},
]
CUES = {
    "fx-1": [
        {"kind": "emphasis", "start": 1.2, "end": 1.48, "words": [5, 5], "recording": 0},
        {"kind": "voice_reading", "start": 0.0, "end": 3.1, "deliveryTone": "positive", "phraseEnding": "fall",
         "syllablesPerSecond": 4.2, "recording": 0},
    ],
    "fx-2": [],
}
DURATION = {"fx-1": 3.2, "fx-2": 3.0}

cmd = sys.argv[1]
if cmd == "list":
    print(json.dumps(ITEMS))
elif cmd == "detail":
    key = sys.argv[2]
    text = next(x["title"] for x in ITEMS if x["id"] == key)
    cues = [dict(c, confidence=0.8) for c in CUES[key]]
    # Mirrors installed pitch.py analyze() lines 422-434 for one recording.
    word_count = len(pitch.tokens(text))
    for label in conversation.confirmed(key, DURATION[key]):
        if word_count:
            label["takeWords"] = [1, word_count]
        if label["scope"] == "event":
            match = next((c for c in cues if c["kind"] == label["onCue"] and round(c["start"], 2) == round(label["start"], 2)
                          and round(c["end"], 2) == round(label["end"], 2)), None)
            if match:
                label.update({k: match[k] for k in ("words", "betweenWords", "afterWord", "beforeWord") if k in match})
        cues.append(label)
    for cue in cues:
        cue["recording"] = 1
    context = pitch.context(cues) if cues else ""
    print(json.dumps({"id": key, "text": text, "context": context, "cues": cues}))
else:
    sys.exit("review is disabled in the synthetic fixture")
