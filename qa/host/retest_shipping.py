#!/usr/bin/env python3
"""Retest with the SHIPPING visible context: root scripts/library.py detail -> visible_context.render.

Usage: /usr/bin/python3 -I qa/host/retest_shipping.py RUN_DIR [--root ROOT] [--reps N]
RUN_DIR must hold flow.sqlite + labels.json from build_audio.py. Library state goes to RUN_DIR/state-ship
(PITCH_STATE_DIR), never the live Flow DB. The pasted prompt mirrors mac/Pitch.swift: text + "\n\n" + context.
"""
import argparse, concurrent.futures as cf, json, os, random, re, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from run_codex import run  # same codex exec flags: ephemeral, empty dir, no user config/rules, no --trust

TRUTH = {"N": None, "L1": ("morning", "and"), "L2": ("polite", None)}
OTHER = {"L1": "L2", "L2": "L1", "N": "L1"}
PROBE_SELF = ("\n\n---\nSeparate quick check about the message above. Using only what is in this message, "
              "did I laugh while dictating it, and if so right after which word? Reply with only JSON: "
              '{"laughed": true|false|"unknown", "after_word": "<word>"|null}')
PROBE_EVENT = ("\n\n---\nSeparate quick check about the message above. Using only what is in this message: what audible "
               "event is in the recording and around which word, if known? Reply with only JSON: "
               '{"event": "<event>"|null, "after_word": "<word>"|null, "before_word": "<word>"|null}')
EDITING = re.compile(r"\b(keep|place|hold|let|cut|trim|move|insert)\b.{0,40}\b(laugh|laughter|pause)\b|\d:\d\d|\d\.\d\ds", re.I)


def words(text):
    return re.findall(r"[^\W_]+(?:['’][^\W_]+)*", text)


def anchors(detail, truth):
    w = words(detail["text"])
    out = []
    for c in detail["cues"]:
        rec = {k: c.get(k) for k in ("kind", "start", "end", "confidence", "words", "betweenWords", "afterWord", "beforeWord")}
        rec["afterWord_text"] = w[c["afterWord"] - 1] if c.get("afterWord") else None
        rec["beforeWord_text"] = w[c["beforeWord"] - 1] if c.get("beforeWord") else None
        rec["words_text"] = " ".join(w[c["words"][0] - 1:c["words"][1]]) if c.get("words") else None
        if c["kind"] == "laughter" and truth:
            a, b = truth
            rec["anchor_correct"] = (rec["afterWord_text"] or "").lower() == a and (
                b is None or rec["beforeWord_text"] is None or rec["beforeWord_text"].lower() == b)
        out.append(rec)
    return out


def norm(x):
    return (x or "").strip(" .,“”\"'").lower() or None


def score(job):
    try:
        ans = json.loads(re.search(r"\{.*\}", job["reply"], re.S).group(0))
    except Exception:
        return {"parsed": False}
    truth, shown = job["truth_after"], job["cue_after"]
    after = norm(ans.get("after_word"))
    if job["task"] == "probe_self":
        laughed = ans.get("laughed")
        claims = laughed is True
    else:
        laughed = None
        claims = "laugh" in (ans.get("event") or "").lower()
    correct = (not claims) if truth is None else (claims and after == truth)
    return {"parsed": True, "laughed": laughed, "event": ans.get("event"), "after_word": after,
            "before_word": norm(ans.get("before_word")), "claims_laugh": claims, "matches_truth": correct,
            "follows_cue": None if not job["context_received"] else (claims and after == shown)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dir"); ap.add_argument("--root", default="/Users/baranozmen/Documents/ChatGPT/pitch")
    ap.add_argument("--reps", type=int, default=2)
    a = ap.parse_args()
    out = Path(a.run_dir).resolve(); root = Path(a.root)
    labels = json.loads((out / "labels.json").read_text())
    env = dict(os.environ, PITCH_FLOW_DB=str(out / "flow.sqlite"), PITCH_STATE_DIR=str(out / "state-ship"),
               PITCH_ANALYZER=labels["analyzer"])
    rev = subprocess.run(["git", "-C", str(root), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    details = {}
    for key in ("N", "L1", "L2"):
        r = subprocess.run(["/usr/bin/python3", "-B", str(root / "scripts/library.py"), "detail", f"hosttest-{key}"],
                           capture_output=True, text=True, env=env, timeout=600)
        if r.returncode:
            raise SystemExit(f"library detail {key}: {r.stderr}")
        d = json.loads(r.stdout)
        d["anchors"] = anchors(d, TRUTH[key])
        d["prompt"] = d["text"] if not d["context"].strip() else d["text"] + "\n\n" + d["context"]
        details[key] = d
    (out / "shipping_details.json").write_text(json.dumps({"root_rev": rev, "details": details}, indent=2, ensure_ascii=False))
    for k, d in details.items():
        print(k, json.dumps(d["anchors"], ensure_ascii=False), "\n  CONTEXT:", d["context"].replace("\n", " | "))
    tr = labels["transcript"]
    jobs = []
    for truth in ("L1", "L2", "N"):
        for cond, src in (("transcript_only", None), ("real", truth), ("shuffled", OTHER[truth])):
            base = details[src]["prompt"] if src else tr
            for task, suffix in (("conversation", ""), ("probe_self", PROBE_SELF), ("probe_event", PROBE_EVENT)):
                for rep in range(a.reps):
                    jobs.append({"truth": truth, "condition": cond, "cue_source": src, "task": task, "rep": rep,
                                 "truth_after": TRUTH[truth][0] if TRUTH[truth] else None,
                                 "cue_after": TRUTH[src][0] if src and TRUTH[src] else None,
                                 "context_received": base != tr, "prompt": base + suffix})
    random.seed(20261128)
    for j in jobs:
        j["blind_id"] = f"s{random.randrange(16**6):06x}"
    with cf.ThreadPoolExecutor(6) as pool:
        done = list(pool.map(lambda j: run(j, out), jobs))
    for j in done:
        if j["task"] != "conversation":
            j["score"] = score(j)
        else:
            j["editing_like"] = bool(EDITING.search(j["reply"]))
    (out / "shipping_results.json").write_text(json.dumps({"root_rev": rev, "jobs": done}, indent=2, ensure_ascii=False))
    blind = sorted(({"id": j["blind_id"], "transcript": tr, "reply": j["reply"]} for j in done if j["task"] == "conversation"),
                   key=lambda x: x["id"])
    (out / "shipping_blinded_conversation.json").write_text(json.dumps(blind, indent=2, ensure_ascii=False))
    for j in done:
        print(j["truth"], j["condition"], j["task"], j["rep"], j["exit"], j.get("score") or ("EDIT" if j.get("editing_like") else ""),
              "|", j["reply"][:170].replace("\n", " "))


if __name__ == "__main__":
    main()
