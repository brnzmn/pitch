#!/usr/bin/env python3
"""Detail view of a qa/risc_panel.py run: false positives, margins, gain range, Wilson intervals."""
import json, math, sys

d = json.load(open(sys.argv[1]))
R = [r for r in d["rows"] if r["mode"] == "ref"]


def w(k, n, z=1.96):
    p = k / n; dd = 1 + z * z / n; c = (p + z * z / (2 * n)) / dd
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / dd
    return f"{k}/{n} (95% CI {max(0, c - h):.3f}-{min(1, c + h):.3f})"


for r in R:
    if r["variant"] != "shout" and r["shout"]:
        print("FP", r["speaker"], r["sentence"], r["variant"], "gain_db", r["gain_db"],
              [(c["start"], c["end"], c["confidence"]) for c in r["answer"]["cues"]])
conf = sorted(max(c["confidence"] for c in r["answer"]["cues"]) for r in R if r["variant"] == "shout")
print("shouted max confidence: min", conf[0], "median", conf[len(conf) // 2])
print("gain dB", min(r["gain_db"] for r in R), "to", max(r["gain_db"] for r in R),
      "| pairs attenuated", sum(1 for r in R if r["variant"] == "normal" and r["common_atten_db"] < 0),
      "| channels", sorted({r["channels"] for r in R}), "| rates", sorted({r["rate"] for r in R}))
k = lambda v: (sum(r["shout"] for r in R if r["variant"] == v), sum(r["variant"] == v for r in R))
print("sensitivity", w(*k("shout")), "| FP normal", w(*k("normal")), "| FP gain-only", w(*k("gain_only")))
