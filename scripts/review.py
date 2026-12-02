"""Make a standalone waveform review from a Wispr dictation selected on this Mac."""
import argparse
import base64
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


def make_review(key, output=None, initial_passage=None):
    view, audio = library.recording_view(key)
    if not audio or not view["waveform"]:
        raise ValueError("A playable local waveform is unavailable for this take.")
    with tempfile.TemporaryDirectory(prefix="pitch-review-") as work:
        bundle = Path(work) / "review.json"
        bundle.write_text(json.dumps(dict(transcript=view["text"], deliveryNote=view["context"],
                                          passages=view["passages"], initialPassage=initial_passage,
                                          analysis=dict(duration=view["waveform"]["duration"], cues=view["cues"]),
                                          audioBase64=base64.b64encode(audio).decode("ascii"))))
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
