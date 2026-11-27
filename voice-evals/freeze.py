#!/usr/bin/env python3
"""Freeze the meaning-eval holdout from dataset metadata only (no audio, no model output).

Usage: venv/bin/python -I voice-evals/freeze.py CACHE_DIR > voice-evals/holdout.json
CACHE_DIR holds dl-stress/test.parquet and dl-mustard/test.parquet (see docs/team/meaning-eval.md).
Selection is a sha256 ranking with a fixed salt, so it is reproducible and blind to content.
"""
import hashlib, json, sys
from pathlib import Path
import pyarrow.parquet as pq

SALT = "pitch-meaning-eval-v1"
rank = lambda key: hashlib.sha256(f"{SALT}:{key}".encode()).hexdigest()
cache = Path(sys.argv[1])
digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()

# StressTest: same transcript, 2 actor deliveries with different gold interpretations.
st = pq.read_table(cache / "dl-stress/test.parquet",
                   columns=["transcription_id", "interpretation_id", "possible_answers", "label"]).to_pylist()
groups = {}
for i, r in enumerate(st):
    groups.setdefault(r["transcription_id"], []).append(i)
pairs = sorted((t for t, rows in groups.items()
                if len(rows) == 2 and len({st[i]["label"] for i in rows}) == 2
                and sorted(st[rows[0]]["possible_answers"]) == sorted(st[rows[1]]["possible_answers"])), key=rank)
stress = {"dev": pairs[:6], "test": pairs[6:26]}

# MUStARD (DynamicSuperb test subset): FRIENDS + BBT only, so show identity cannot predict the label.
mu = pq.read_table(cache / "dl-mustard/test.parquet", columns=["file", "show", "label"]).to_pylist()
pool = {lab: sorted((r["file"] for r in mu if r["show"] in ("FRIENDS", "BBT") and r["label"] == lab), key=rank)
        for lab in (True, False)}
mustard = {"dev": sorted(pool[True][:3] + pool[False][:3], key=rank),
           "test": sorted(pool[True][3:23] + pool[False][3:23], key=rank)}

json.dump({"salt": SALT,
           "sources": {"stresstest": {"parquet_sha256": digest(cache / "dl-stress/test.parquet"), "rows": len(st)},
                       "mustard": {"parquet_sha256": digest(cache / "dl-mustard/test.parquet"), "rows": len(mu)}},
           "stresstest_pairs": stress, "mustard_files": mustard}, sys.stdout, indent=1)
print()
