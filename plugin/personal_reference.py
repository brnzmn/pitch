"""Bind Pitch's automatic calibration to the same Flow microphone."""
import hashlib
import json
import os
from pathlib import Path
import sqlite3

CALIBRATION = Path.home() / "Library/Application Support/Pitch/calibration"


def microphone_hash(device):
    if not isinstance(device, str) or not device.strip():
        return None
    return hashlib.sha256(device.strip().encode()).hexdigest()


def reference_for(db, key):
    explicit = os.environ.get("PITCH_NEUTRAL_REFERENCE")
    if explicit is not None:
        return explicit
    try:
        meta = json.loads((CALIBRATION / "normal.json").read_text())
        mic = db.execute("SELECT micDevice FROM History WHERE transcriptEntityId=?", (key,)).fetchone()
        expected = microphone_hash(mic[0]) if mic else None
        if expected and meta.get("microphoneHash") == expected and (CALIBRATION / "normal.wav").is_file():
            return str(CALIBRATION / "normal.wav")
    except (OSError, ValueError, TypeError, sqlite3.Error):
        pass
    return ""
