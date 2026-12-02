"""Build the waveform and locate transcript words for an explicitly opened take."""
from array import array
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import wave

import pitch
from passages import matched_timings


def envelope(audio, columns=640):
    """Peak level across all channels in each consecutive group of PCM frames."""
    if not audio:
        return None
    try:
        with wave.open(io.BytesIO(audio), "rb") as wav:
            frames, rate = wav.getnframes(), wav.getframerate()
            width = wav.getsampwidth()
            if not frames or not rate or width not in (1, 2, 3, 4):
                return None
            count = min(columns, frames)
            peaks = []
            for i in range(count):
                n = (i + 1) * frames // count - i * frames // count
                data = wav.readframes(n)
                if len(data) != n * wav.getnchannels() * width:
                    return None
                if width == 1:
                    peak = max(abs(min(data) - 128), abs(max(data) - 128))
                elif width == 3:
                    peak = max(abs(int.from_bytes(data[j:j+3], "little", signed=True))
                               for j in range(0, len(data), 3))
                else:
                    samples = array("h" if width == 2 else "i")
                    samples.frombytes(data)
                    if sys.byteorder != "little":
                        samples.byteswap()
                    peak = max(abs(min(samples)), abs(max(samples)))
                peaks.append(peak)
            scale = max(peaks) or 1
            return {"duration": frames / rate, "peaks": [round(p / scale, 4) for p in peaks]}
    except (EOFError, RuntimeError, wave.Error):
        return None


def word_timings(state, audio, text, duration, words=None):
    aligner = Path(os.environ.get("PITCH_ALIGNER", pitch.DEFAULT_ALIGNER))
    if not text or not aligner.is_file():
        return []
    # Each entry binds a numeric transcript position to measured audio. Include
    # the actual audio, transcript and tool revision to support replaced takes.
    key = pitch.digest(json.dumps([1, hashlib.sha256(audio).hexdigest(), text, pitch.model_stamp(aligner)]))
    state.execute("CREATE TABLE IF NOT EXISTS view_word_times (capture TEXT PRIMARY KEY, timings TEXT NOT NULL)")
    row = state.execute("SELECT timings FROM view_word_times WHERE capture=?", (key,)).fetchone()
    if row:
        try:
            timings = json.loads(row[0])
            if isinstance(timings, list):
                return timings
        except ValueError:
            pass
    if words is None:
        with tempfile.TemporaryDirectory(prefix="pitch-word-times-") as directory:
            path = Path(directory) / "take.wav"
            path.write_bytes(audio)
            try:
                response = subprocess.run([str(aligner), str(path)], stdout=subprocess.PIPE,
                                          stderr=subprocess.DEVNULL, check=True, timeout=min(45, 10 + duration))
                words = json.loads(response.stdout)["words"]
            except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
                return []
    matches = matched_timings(text, words)
    timings = [{"index": w["index"], "start": w["start"], "end": w["end"]} for w in matches
               if 0 <= w["start"] < w["end"] <= duration]
    with state:
        state.execute("INSERT OR REPLACE INTO view_word_times VALUES (?,?)", (key, json.dumps(timings)))
    return timings
