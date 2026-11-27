"""Pick a typical six-second stretch from recent Flow recordings on the same microphone."""
import argparse
import hashlib
import json
import io
import os
import sqlite3
import wave
from pathlib import Path

import numpy as np


def candidate(raw):
    with wave.open(io.BytesIO(raw)) as sound:
        if sound.getsampwidth() != 2 or sound.getnchannels() != 1:
            return None
        rate = sound.getframerate()
        signal = np.frombuffer(sound.readframes(sound.getnframes()), dtype="<i2")
    # Measure the center, away from hotkey and end-of-recording noise.
    samples = signal[max(0, len(signal) // 2 - rate * 3):len(signal) // 2 + rate * 3]
    if len(samples) < 3 * rate:
        return None
    if np.mean(np.abs(samples.astype(float)) > 32500) > .001:
        return None
    width = int(.045 * rate)
    pitch, energy = [], []
    for i in range(0, len(samples) - width, width):
        frame = samples[i:i + width].astype(float) / 32768
        frame -= frame.mean()
        rms = np.sqrt(np.mean(frame ** 2))
        if rms < .005:
            continue
        ac = np.correlate(frame, frame, mode="full")[width - 1:]
        lo, hi = int(rate / 380), int(rate / 70)
        period = lo + np.argmax(ac[lo:hi])
        if ac[period] > ac[0] * .48:
            pitch.append(np.log2(rate / period))
            energy.append(20 * np.log10(rms))
    if len(pitch) < len(samples) / width * .30:
        return None
    return np.array([np.median(pitch), np.median(energy)]), rate, samples


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path.home() / "Library/Application Support/Wispr Flow/flow.sqlite")
    parser.add_argument("--output", type=Path, default=Path.home() / "Library/Application Support/Pitch/calibration/normal.wav")
    args = parser.parse_args()
    meta = args.output.with_suffix(".json")
    if args.output.exists() and meta.exists():
        print("Existing personal reference retained.")
        return
    db = sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        db.execute("PRAGMA query_only=ON")
        rows = db.execute("""SELECT transcriptEntityId, micDevice FROM History
            WHERE app = 'com.openai.codex' AND status = 'formatted' AND isArchived = 0
            AND duration BETWEEN 4 AND 90 AND length(audio) BETWEEN 44 AND 9000000
            ORDER BY timestamp DESC LIMIT 32""").fetchall()
        if not rows or not isinstance(rows[0][1], str) or not rows[0][1].strip():
            raise SystemExit("No eligible local Flow takes with a known microphone.")
        options = []
        for key, mic in rows:
            if mic == rows[0][1]:
                raw = db.execute("SELECT audio FROM History WHERE transcriptEntityId = ?", (key,)).fetchone()[0]
                try:
                    item = candidate(raw)
                except (ValueError, wave.Error, EOFError):
                    continue
                if item:
                    options.append(item)
    finally:
        db.close()
    if len(options) < 5:
        raise SystemExit("Too few voiced takes for a personal reference.")
    features = np.stack([item[0] for item in options])
    middle = np.median(features, axis=0)
    spread = np.maximum(np.median(np.abs(features - middle), axis=0), [.10, 1.0])
    index = np.argmin(np.sum(np.abs(features - middle) / spread, axis=1))
    _, rate, samples = options[index]
    args.output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    recording = io.BytesIO()
    with wave.open(recording, "wb") as out:
        out.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        out.writeframes(samples.tobytes())
    content = recording.getvalue()
    if args.output.exists():
        if args.output.read_bytes() != content:
            raise SystemExit("Existing recording retained. Its microphone provenance could not be confirmed.")
    else:
        with args.output.open("xb") as target:
            os.fchmod(target.fileno(), 0o600)
            target.write(content)
    info = {"microphoneHash": hashlib.sha256(rows[0][1].strip().encode()).hexdigest(),
            "method": "median pitch and level", "eligibleTakes": len(options)}
    with meta.open("x") as target:
        os.fchmod(target.fileno(), 0o600)
        json.dump(info, target)
    print(f"Selected {len(samples)/rate:.2f}s closest to the median pitch and level of {len(options)} takes on the most recent eligible microphone.")


if __name__ == "__main__":
    main()
