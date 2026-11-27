#!/usr/bin/env python3
"""Run the candidate interpreter (pitch-meaning) on every frozen clip and save its raw output plus the
context the receiving model sees (the candidate's own policy.md, then its windows as JSON).

Usage: venv/bin/python -I voice-evals/meaning_cues.py CACHE_DIR CUES.json OUT.json
Wav names follow cues.py: st-<parquet row index>, mu-<MUStARD file stem>.
"""
import json, subprocess, sys
from pathlib import Path
import pyarrow.parquet as pq

M = Path.home() / "Library/Application Support/Pitch/meaning"
cache, base, out = Path(sys.argv[1]), json.load(open(sys.argv[2]))["cues"], Path(sys.argv[3])
policy = (M / "lib/policy.md").read_text().strip()
st = pq.read_table(cache / "dl-stress/test.parquet", columns=["transcription_id", "interpretation_id"]).to_pylist()
wav = {f"st:{r['transcription_id']}:{r['interpretation_id']}": f"st-{i}" for i, r in enumerate(st)}
result, model = {}, None
for cid in sorted(base):
    stem = wav[cid] if cid.startswith("st:") else "mu-" + cid[3:].removesuffix(".wav")
    proc = subprocess.run([M / "bin/pitch-meaning", cache / "wav" / f"{stem}.wav"], capture_output=True, text=True, timeout=300)
    data = json.loads(proc.stdout)
    model = data.pop("model")
    context = f"{policy}\n\nVoice reading for the current user message: " + json.dumps(data, separators=(",", ":"))
    result[cid] = {"raw": data, "context": context}
    print(cid, [(w["tone_top"], w["sarcasm_flag"], w["final_contour"]) for w in data.get("windows", [])], file=sys.stderr)
out.write_text(json.dumps({"model": model, "cues": result}, indent=1, sort_keys=True) + "\n")
