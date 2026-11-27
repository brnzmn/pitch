#!/usr/bin/env python3
"""Model-free check: does the candidate's own sarcasm_flag separate the frozen MUStARD test clips?
Usage: python3 voice-evals/direct_flag.py HOLDOUT.json MEANING.json RESULTS.jsonl (RESULTS gives gold labels)."""
import json, sys
holdout, meaning = json.load(open(sys.argv[1])), json.load(open(sys.argv[2]))["cues"]
gold = {r["id"]: r["gold"] for r in map(json.loads, open(sys.argv[3])) if r["set"] == "mustard"}
tab = {}
for f in holdout["mustard_files"]["test"]:
    w = meaning[f"mu:{f}"]["raw"]["windows"]
    flag = any(x.get("sarcasm_flag") == "above_threshold" for x in w)
    tab[(gold[f"mu:{f}"], flag)] = tab.get((gold[f"mu:{f}"], flag), 0) + 1
s, i = (tab.get(("S", True), 0), tab.get(("S", False), 0)), (tab.get(("I", True), 0), tab.get(("I", False), 0))
print(f"sarcasm_flag above_threshold: sarcastic {i[0]}/{sum(i)} flagged (recall), sincere {s[0]}/{sum(s)} flagged (false alarm)")
