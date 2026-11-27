"""Run repeatable development probes against the real native analyzer.

Public files are downloaded only by this script on explicit invocation.
The application has no network dependency.
"""
import argparse
import array
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile
import urllib.request
import wave

SNE = "https://raw.githubusercontent.com/shikhabaghel/SNE-Speech-Corpus/master"
ESC = "https://raw.githubusercontent.com/karolpiczak/ESC-50/master/audio"
KINDS = {"laughter", "shout", "emphasis", "rising_pitch", "pause"}


def fetch(url, path):
    if not path.exists():
        urllib.request.urlretrieve(url, path)


def samples(path):
    with wave.open(str(path), "rb") as f:
        assert f.getsampwidth() == 2
        return f.getframerate(), f.getnchannels(), array.array("h", f.readframes(f.getnframes()))


def write_wav(path, rate, data):
    with wave.open(str(path), "wb") as f:
        f.setparams((1, 2, rate, len(data), "NONE", "NONE"))
        f.writeframes(array.array("h", data).tobytes())


def sne(folder, speaker, mode, sentence):
    stem = f"Spk{speaker}_s{sentence}.wav"
    source = folder / f"{mode}-{stem}"
    fetch(f"{SNE}/{mode}/Spk{speaker}/{stem}", source)
    rate, channels, data = samples(source)
    assert channels == 2
    path = folder / f"mic-{source.name}"
    write_wav(path, rate, data[1::2])  # Second channel is the microphone, first is EGG.
    return path


def run(executable, file, ref=None):
    env = {**os.environ, "PITCH_NEUTRAL_REFERENCE": str(ref) if ref else ""}
    output = subprocess.check_output([executable, file], env=env, timeout=30)
    result = json.loads(output)
    assert math.isfinite(result["duration"]) and result["duration"] > 0
    for cue in result["cues"]:
        assert cue["kind"] in KINDS
        assert 0 <= cue["start"] < cue["end"] <= result["duration"]
        assert 0 <= cue["confidence"] <= 1
    return result["cues"]


def probe(executable, folder):
    folder.mkdir(exist_ok=True, parents=True)
    records = []

    def record(case, path, kind, expected, ref=None):
        cues = run(executable, path, ref)
        detected = any(cue["kind"] == kind for cue in cues)
        records.append(dict(case=case, file=path.name, cue=kind, expected=expected, observed=detected))

    silence = folder / "synthetic-silence.wav"
    write_wav(silence, 16000, [0] * 16000)
    assert run(executable, silence) == []
    short = folder / "synthetic-short.wav"
    write_wav(short, 16000, [0] * 200)
    assert run(executable, short) == []

    for speaker in range(1, 5):
        normal = sne(folder, speaker, "NormalSpeech", 2)
        shouted = sne(folder, speaker, "ShoutedSpeech", 2)
        reference = sne(folder, speaker, "NormalSpeech", 1)
        rate, _, voice = samples(normal)
        amplified = folder / f"gain-{normal.name}"
        factor = min(3, 31000 / max(abs(v) for v in voice))
        write_wav(amplified, rate, [int(v * factor) for v in voice])
        for path, label, expected in [(normal, "normal", False), (shouted, "shouted", True),
                                      (amplified, "gain-only", False)]:
            record(label, path, "shout", expected, ref=reference)
            record("uncalibrated-" + label, path, "shout", expected)

        # Same speaker says two sentences normally, then repeats the second shouting.
        # Check the event's actual interval rather than merely its presence in the file.
        _, _, first = samples(reference)
        _, _, final = samples(shouted)
        gap = array.array("h", [0]) * int(0.8 * rate)
        beginning = first + gap + voice + gap
        transition = len(beginning) / rate
        sequence = folder / f"sequence-Spk{speaker}.wav"
        write_wav(sequence, rate, beginning + final)
        events = [e for e in run(executable, sequence) if e["kind"] == "shout"]
        localized = bool(events) and all(e["start"] >= transition - 0.25 and e["end"] > transition
                                         for e in events)
        records.append(dict(case="normal-to-shout", file=sequence.name, cue="shout",
                            expected=True, observed=localized))

    for name, category, expected in [
        ("1-1791-A-26.wav", "laugh", True), ("1-30039-A-26.wav", "laugh", True),
        ("1-30043-A-26.wav", "laugh", True), ("1-19111-A-24.wav", "cough", False),
        ("1-104089-A-22.wav", "clap", False),
    ]:
        file = folder / name
        fetch(f"{ESC}/{name}", file)
        record(category, file, "laughter", expected)
    summary = {}
    for r in records:
        key = r["case"]
        n = summary.setdefault(key, {"detected": 0, "examined": 0})
        n["examined"] += 1
        n["detected"] += int(r["observed"])
    print(json.dumps({"silence_and_short_silence": "pass", "cases": records, "summary": summary}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--cache", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        probe(args.executable.resolve(), args.cache or Path(tmp))
