"""Probe how often a change of microphone gain makes ordinary speech look shouted.

Uses public Harvard-sentence readings from the Open Speech Repository, outside
the separate independent QA corpora. No downloaded recording is committed.
"""
import argparse
import array
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
from probe import run, samples, write_wav


def phrases(rate, values):
    block = int(rate * 0.02)
    energy = [sum(x * x for x in values[i:i + block]) / block
              for i in range(0, len(values) - block, block)]
    ranked = sorted(energy)
    threshold = math.sqrt(ranked[len(ranked) // 5] * ranked[len(ranked) * 4 // 5])
    activity = [i * block for i, v in enumerate(energy) if v > threshold]
    cuts = [0]
    for a, b in zip(activity, activity[1:]):
        if b - a > rate * 0.45:
            cuts.append((a + b) // 2)
    cuts.append(len(values))
    return [values[a:b] for a, b in zip(cuts, cuts[1:]) if b - a > rate * 0.8]


def scale_for_rms(values, target_db):
    rms = math.sqrt(sum(x*x for x in values) / len(values))
    factor = 32768 * 10**(target_db/20) / max(1, rms)
    # Ordinary peak limiting represents capture gain on a phone or laptop.
    return array.array("h", (int(min(30000, max(-30000, x * factor))) for x in values))


def check(exe, folder):
    folder.mkdir(parents=True, exist_ok=True)
    results = []
    for index in [10, 30, 40, 60]:
        source = folder / f"OSR_us_000_{index:04d}_8k.wav"
        if not source.exists():
            url = "https://www.voiptroubleshooter.com/open_speech/american/" + source.name
            subprocess.run(["curl", "--fail", "--silent", "--show-error", "--location",
                            "--max-time", "30", url, "-o", str(source)], check=True)
        rate, channels, audio = samples(source)
        assert channels == 1
        sentences = phrases(rate, audio)
        assert len(sentences) >= 4, (source.name, len(sentences))
        reference = folder / f"ref-{index}.wav"
        write_wav(reference, rate, scale_for_rms(sentences[0], -32))
        for i, sentence in enumerate(sentences[1:7], start=1):
            for target in [-32, -16]:
                path = folder / f"phrase-{index}-{i}-{target}.wav"
                write_wav(path, rate, scale_for_rms(sentence, target))
                cues = run(exe, path, reference)
                results.append({"file": path.name, "rms_target_dbfs": target,
                                "shout": any(cue["kind"] == "shout" for cue in cues)})
    for level in [-32, -16]:
        cases = [c for c in results if c["rms_target_dbfs"] == level]
        print(json.dumps({"rms_target_dbfs":level, "false_shouts":sum(c["shout"] for c in cases),
                          "examined":len(cases), "files_with_false_shouts":[c["file"] for c in cases if c["shout"]]}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--cache", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        check(args.executable.resolve(), args.cache or Path(temp))
