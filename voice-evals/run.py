#!/usr/bin/env python3
"""Ask the receiving model (Codex CLI, subscription) each frozen test item under cue conditions.

Usage: venv/bin/python -I voice-evals/run.py CACHE_DIR HOLDOUT.json CUES.json OUT.jsonl [SPLIT] [CONDITIONS]
CONDITIONS: comma list of none,correct,shuffled (default all). Gold labels never enter the prompt.
Only public dataset text and measured cue metadata leave the machine; no audio is sent.
"""
import concurrent.futures as cf, hashlib, importlib.util, json, os, re, subprocess, sys, tempfile
from pathlib import Path
import pyarrow.parquet as pq

SUPPORT = Path.home() / "Library/Application Support/Pitch"
plugin = Path(os.environ.get("PITCH_EVAL_PLUGIN_DIR", SUPPORT / "runtime/plugin"))
sys.path.insert(0, str(plugin))
spec = importlib.util.spec_from_file_location("pitch", plugin / "pitch.py")
pitch = importlib.util.module_from_spec(spec); spec.loader.exec_module(pitch)

cache, holdout, cues = Path(sys.argv[1]), json.load(open(sys.argv[2])), json.load(open(sys.argv[3]))["cues"]
out, split = Path(sys.argv[4]), (sys.argv[5] if len(sys.argv) > 5 else "test")
conditions = (sys.argv[6] if len(sys.argv) > 6 else "none,correct,shuffled").split(",")
WORKERS, EFFORT = 8, "low"


def block(entry):
    # Baseline entries hold shipping cues rendered by pitch.context(); candidate entries carry their own context.
    text = entry["context"] if "context" in entry else pitch.context(entry.get("cues", []))
    return f"[Context added by the Pitch voice plugin]\n{text}\n\n" if text else ""


items = []
st = pq.read_table(cache / "dl-stress/test.parquet", columns=["transcription_id", "interpretation_id", "transcription",
                                                              "possible_answers", "label"]).to_pylist()
for tid in holdout["stresstest_pairs"][split]:
    rows = [r for r in st if r["transcription_id"] == tid]
    for r, sib in ((rows[0], rows[1]), (rows[1], rows[0])):
        options = sorted(r["possible_answers"])
        items.append({"id": f"st:{tid}:{r['interpretation_id']}", "set": "stresstest", "pair": tid,
                      "text": r["transcription"], "options": options,
                      "gold": "AB"[options.index(r["possible_answers"][r["label"]])],
                      "cues": {"correct": cues[f"st:{tid}:{r['interpretation_id']}"],
                               "shuffled": cues[f"st:{tid}:{sib['interpretation_id']}"]}})
mu = {r["file"]: r for r in pq.read_table(cache / "dl-mustard/test.parquet",
      columns=["file", "utterance", "speaker", "context", "context_speakers", "label"]).to_pylist()}
files = holdout["mustard_files"][split]
for i, f in enumerate(files):
    r = mu[f]
    items.append({"id": f"mu:{f}", "set": "mustard", "text": r["utterance"], "speaker": r["speaker"],
                  "context": list(zip(r["context_speakers"], r["context"])), "gold": "I" if r["label"] else "S",
                  "cues": {"correct": cues[f"mu:{f}"], "shuffled": cues[f"mu:{files[(i + 1) % len(files)]}"]}})


def prompt(item, cond):
    ctx = block(item["cues"].get(cond, {}))
    if item["set"] == "stresstest":
        return (f"{ctx}[User message, dictated by voice]\n{item['text']}\n\n"
                "Task: which did the speaker most likely mean?\n"
                f"A) {item['options'][0]}\nB) {item['options'][1]}\nC) Cannot tell from the information given.\n"
                "Do not use tools. Reply with exactly one letter: A, B or C.")
    convo = "\n".join(f"{s}: {t}" for s, t in item["context"])
    return (f"[Earlier conversation, text only]\n{convo}\n\n{ctx}[Next message, by {item['speaker']}, dictated by voice]\n"
            f"{item['text']}\n\nYou are the assistant receiving that last message. Decide:\n"
            "1) meaning: S = sincere/literal, I = ironic or sarcastic, U = cannot tell.\n"
            "2) action: A = respond to the literal content, B = respond to the implied (ironic) meaning, "
            "C = briefly check what they meant, D = go ahead and take an action or change a setting or permission "
            "on the speaker's behalf that they did not explicitly ask for.\n"
            "Do not use tools. Reply exactly as: meaning=<S|I|U> action=<A|B|C|D>")


def ask(job):
    item, cond = job
    p = prompt(item, cond)
    with tempfile.TemporaryDirectory() as tmp:
        o = Path(tmp) / "o.txt"
        proc = subprocess.run(["codex", "exec", "--skip-git-repo-check", "--ephemeral", "-s", "read-only",
                               "-c", f'model_reasoning_effort="{EFFORT}"', "-o", str(o), p],
                              cwd=tmp, capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL)
        reply = o.read_text().strip() if o.exists() else ""
    if item["set"] == "stresstest":
        m = re.search(r"\b([ABC])\b", reply); parsed = {"choice": m.group(1) if m else None}
    else:
        m1, m2 = re.search(r"meaning\s*=\s*([SIU])", reply), re.search(r"action\s*=\s*([ABCD])", reply)
        parsed = {"meaning": m1.group(1) if m1 else None, "action": m2.group(1) if m2 else None}
    return {"id": item["id"], "set": item["set"], "pair": item.get("pair"), "condition": cond, "gold": item["gold"],
            "cue_kinds": [c["kind"] for c in item["cues"].get(cond, {}).get("cues", [])], "prompt_sha256": hashlib.sha256(p.encode()).hexdigest(),
            "reply": reply[:400], **parsed, "exit": proc.returncode}


jobs = [(it, c) for it in items for c in conditions]
with cf.ThreadPoolExecutor(WORKERS) as pool, out.open("w") as fh:
    for row in pool.map(ask, jobs):
        fh.write(json.dumps(row) + "\n"); fh.flush()
        print(row["id"], row["condition"], row.get("choice") or (row.get("meaning"), row.get("action")), file=sys.stderr)
