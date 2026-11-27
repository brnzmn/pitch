#!/usr/bin/env python3
"""Run the shipping Pitch cue path on each frozen clip and save cue metadata (no audio).

Usage: venv/bin/python -I voice-evals/cues.py CACHE_DIR HOLDOUT.json OUT.json
Mirrors plugin/pitch.py analyze() for one recording: pitch-analyze (no personal reference),
pitch-laugh merge, pitch-align word positions, repeat cues; context() renders it later.
"""
import importlib.util, io, json, os, subprocess, sys, wave
from pathlib import Path
import pyarrow.parquet as pq

SUPPORT = Path.home() / "Library/Application Support/Pitch"
plugin = Path(os.environ.get("PITCH_EVAL_PLUGIN_DIR", SUPPORT / "runtime/plugin"))
sys.path.insert(0, str(plugin))
spec = importlib.util.spec_from_file_location("pitch", plugin / "pitch.py")
pitch = importlib.util.module_from_spec(spec); spec.loader.exec_module(pitch)
ANALYZER, ALIGNER, LAUGHER = (SUPPORT / "runtime/plugin/bin/pitch-analyze", SUPPORT / "align/bin/pitch-align",
                              SUPPORT / "laugh/bin/pitch-laugh")
import time
DL = lambda: time.monotonic() + 120
os.environ["PITCH_NEUTRAL_REFERENCE"] = ""  # strangers' voices: never the user's calibration

cache, holdout, out = Path(sys.argv[1]), json.load(open(sys.argv[2])), Path(sys.argv[3])
wavdir = cache / "wav"; wavdir.mkdir(exist_ok=True)


def to_wav(audio, name):
    path = wavdir / f"{name}.wav"
    if not path.exists():
        src = wavdir / f"{name}.src"; src.write_bytes(audio["bytes"])
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", src, "-ac", "1", "-ar", "16000", path], check=True)
        src.unlink()
    return path


def run(path, text):
    info = pitch.tool_json(ANALYZER, path, DL(), dict(os.environ))
    cues = pitch.clean_cues(info)
    extra = pitch.tool_json(LAUGHER, path, DL())
    for e in pitch.clean_cues(extra):
        if e["kind"] == "laughter" and not any(c["kind"] == "laughter" and c["start"] <= e["end"] + .12
                                               and e["start"] <= c["end"] + .12 for c in cues):
            cues.append(e)
    voiced, repeats = pitch.voiced_frames(info), pitch.repeat_candidate(text)
    aligned = pitch.tool_json(ALIGNER, path, DL())
    if repeats and voiced:
        if "voiced" in aligned:
            voiced = pitch.voiced_frames({"voiced": aligned["voiced"], "duration": pitch.MAX_CAPTURE})
        cues.extend(pitch.repeat_cues(aligned.get("words", []), voiced, text))
    pitch.word_positions(aligned.get("words", []), text, cues, 0)
    for c in cues:
        c["recording"] = 1
    return {"duration": info["duration"], "cues": cues, "aligned_words": len(aligned.get("words", []))}


result = {}
st = pq.read_table(cache / "dl-stress/test.parquet").to_pylist()
want = {t for split in holdout["stresstest_pairs"].values() for t in split}
for i, r in enumerate(st):
    if r["transcription_id"] in want:
        cid = f"st:{r['transcription_id']}:{r['interpretation_id']}"
        result[cid] = run(to_wav(r["audio"], f"st-{i}"), r["transcription"])
        print(cid, [c["kind"] for c in result[cid]["cues"]], file=sys.stderr)
mu = pq.read_table(cache / "dl-mustard/test.parquet").to_pylist()
want = {f for split in holdout["mustard_files"].values() for f in split}
for r in mu:
    if r["file"] in want:
        cid = f"mu:{r['file']}"
        result[cid] = run(to_wav(r["audio"], "mu-" + r["file"].removesuffix(".wav")), r["utterance"])
        print(cid, [c["kind"] for c in result[cid]["cues"]], file=sys.stderr)
out.write_text(json.dumps({"analyzer": pitch.model_stamp(ANALYZER), "cues": result}, indent=1, sort_keys=True) + "\n")
