"""Make a standalone waveform review from a Wispr dictation selected on this Mac."""
import argparse
import base64
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from datetime import datetime
import wave

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ux"))
from package_review import package
import library


def make_review(key, output=None):
    from library import pitch
    with contextlib.closing(pitch.flow_connection()) as db:
        row = library.selected(db, key)
        audio = db.execute("SELECT audio FROM History WHERE transcriptEntityId=? AND length(audio) BETWEEN 44 AND ?",
                           (key, pitch.MAX_BYTES)).fetchone()
        if not audio:
            raise ValueError("Local audio for this take has expired.")
        with contextlib.closing(pitch.state_connection()) as state:
            cues = pitch.analyze(db, [row], 120, state=state, warm=True)
    text = pitch.recording_text(row)
    note = library.render(text, cues)
    measurements = [c for c in cues if c["kind"] != "speaker_confirmed"]
    with wave.open(io.BytesIO(audio[0]), "rb") as wav:
        duration = wav.getnframes() / wav.getframerate()
    with tempfile.TemporaryDirectory(prefix="pitch-review-") as work:
        bundle = Path(work) / "review.json"
        bundle.write_text(json.dumps(dict(transcript=text, deliveryNote=note, analysis=dict(duration=duration,cues=measurements),
                                          audioBase64=base64.b64encode(audio[0]).decode("ascii"))))
        if output is None:
            dirname = Path.home() / "Library/Application Support/Pitch/Reviews"
            output = dirname / (datetime.now().strftime("Dictation %Y-%m-%d %H-%M-%S-%f") + ".html")
        output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        previous = os.umask(0o077)
        try:
            package(bundle, output)
        finally:
            os.umask(previous)
    return output.resolve()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    selector = parser.add_mutually_exclusive_group(required=True)
    selector.add_argument("--id", help="Exact Flow recording identifier")
    selector.add_argument("--latest", action="store_true")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()
    try:
        key = args.id
        if args.latest:
            recent = library.history()
            if not recent:
                raise ValueError("No recent Codex dictations with local WAV audio.")
            key = recent[0]["id"]
        path = make_review(key, args.output)
        print(path)
        if args.open:
            subprocess.run(["/usr/bin/open", str(path)], check=True)
    except (OSError, ValueError, wave.Error) as exc:
        parser.exit(1, str(exc) + "\n")
