#!/usr/bin/env python3
"""Local dev check for focus_cues on the six StressTest DEV pairs only (12 clips).

Usage: python3 -I tests/focus/dev_pairs.py [PYARROW_DIR]
Reads holdout.json from the voiceeval lane, selects DEV transcription ids before
touching any row, runs the shipped pitch-analyze and pitch-align read-only on
those clips and writes nothing outside /tmp. TEST rows are never read.
"""
import json
import os
from pathlib import Path
import subprocess
import sys

REPO = Path(__file__).resolve().parents[2]
CACHE = Path.home() / "Library/Caches/Pitch/meaning-eval"
HOLDOUT = Path("/Volumes/disk1/Projects/pitch-wt/voiceeval/voice-evals/holdout.json")
SUP = Path.home() / "Library/Application Support/Pitch"
ANALYZER, ALIGNER = SUP / "runtime/plugin/bin/pitch-analyze", SUP / "align/bin/pitch-align"
OUT = Path("/tmp/focus-dev-features.json")
if len(sys.argv) > 1:
    sys.path.insert(0, sys.argv[1])
sys.path.insert(0, str(REPO / "plugin"))
import focus  # noqa: E402


def features():
    if OUT.exists():
        return json.loads(OUT.read_text())
    import pyarrow.parquet as pq
    dev = set(json.loads(HOLDOUT.read_text())["stresstest_pairs"]["dev"])
    table = CACHE / "dl-stress/test.parquet"
    ids = pq.read_table(table, columns=["transcription_id"]).column(0).to_pylist()
    keep = [i for i, t in enumerate(ids) if t in dev]
    rows = pq.read_table(table, columns=["transcription_id", "transcription", "stress_pattern"]).take(keep).to_pylist()
    out = {}
    for i, r in zip(keep, rows):
        wav = CACHE / "wav" / f"st-{i}.wav"
        a = json.loads(subprocess.run([str(ANALYZER), str(wav)], capture_output=True, check=True, timeout=180,
                                      env=dict(os.environ, PITCH_NEUTRAL_REFERENCE="")).stdout)
        b = json.loads(subprocess.run([str(ALIGNER), str(wav)], capture_output=True, check=True, timeout=180).stdout)
        out[wav.name] = {"pair": r["transcription_id"][:8], "text": r["transcription"],
                         "gold": [g + 1 for g in r["stress_pattern"]["indices"]],
                         "frames": b.get("voiced") or a.get("voiced", []), "words": b.get("words", [])}
    OUT.write_text(json.dumps(out))
    return out


def main():
    clips = features()
    hit = wrong = silent = 0
    for name, c in clips.items():
        cues = focus.focus_cues(c["words"], c["frames"], c["text"])
        toks = c["text"].split()
        got = [c_["focusWord"] for c_ in cues]
        verdict = "silent" if not got else "HIT" if set(got) <= set(c["gold"]) else "WRONG"
        hit, wrong, silent = hit + (verdict == "HIT"), wrong + (verdict == "WRONG"), silent + (verdict == "silent")
        print(f"{name:11} {c['pair']} {verdict:6} gold={[toks[g - 1] for g in c['gold']]} "
              f"got={[(toks[g - 1], q['confidence']) for g, q in zip(got, cues)]}")
    print(f"clips={len(clips)} hit={hit} wrong={wrong} silent={silent}")

    # Submitted text that disagrees with the audio around the focus must never move the cue.
    perturbed = 0
    for name, c in clips.items():
        toks = c["text"].split()
        for g in c["gold"]:
            edited = " ".join(toks[:g - 1] + ["really", "quite"] + toks[g - 1:])
            for cue in focus.focus_cues(c["words"], c["frames"], edited):
                if edited.split()[cue["focusWord"] - 1] != toks[g - 1]:
                    perturbed += 1
    print(f"perturbed-text misplacements={perturbed}")

    # All twelve clips as one dictation: offsets, one long text, the clutter cap applies.
    words, frames, texts, shift = [], [], [], 0.0
    for c in clips.values():
        words += [dict(w, start=w["start"] + shift, end=w["end"] + shift) for w in c["words"]]
        frames += [[f[0] + shift, f[1], f[2]] for f in c["frames"]]
        texts.append(c["text"])
        shift = words[-1]["end"] + 0.8
    text = " ".join(texts)
    long_cues = focus.focus_cues(words, frames, text)
    print(f"concatenated words={len(words)} cues={len(long_cues)} cap={min(focus.MAX_CUES, len(words) // focus.WORDS_PER_CUE)} "
          f"words={[text.split()[c_['focusWord'] - 1] for c_ in long_cues]}")
    return 1 if wrong or perturbed else 0


if __name__ == "__main__":
    sys.exit(main())
