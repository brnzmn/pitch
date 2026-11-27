#!/usr/bin/env python3
"""Pitch oracle-cue simulation: transcript-only vs target cue vs mismatched cue.

Usage:
  python3 simulations/run_sim.py run [--reps 4] [--seed 20261127]
  python3 simulations/run_sim.py score <blinded.json> <out.json> <model>   (scorer process; never sees the key)

Every model call is an independent, tool-free `claude -p` invocation from an empty
scratch dir, with no settings, MCP, slash commands or session persistence, capped
at --max-budget-usd 0.2. Cues are ORACLE CUE SIMULATION (hand-planted), not detector output.
"""
import concurrent.futures as cf
import datetime as dt
import hashlib
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
CASES_PATH = os.path.join(HERE, "cases.json")
TOTAL_CAP_USD = 2.5
PER_CALL_CAP_USD = "0.2"
RESPONDER_MODEL = "haiku"
PARTICIPANT_MODEL = "haiku"
SCORER_MODELS = ["sonnet", "haiku"]
CONDITIONS = ["T", "TC", "TM"]  # transcript only / + target cue / + mismatched cue

RESPONDER_SYSTEM = (
    "You are a coding agent working in the user's repository. The user dictates by voice. "
    "In this simulation you cannot execute tools: write the reply you would send, and for any action "
    "you take now write a line 'Running: <exact command or edit>'. Keep the reply under 120 words."
)
PARTICIPANT_SYSTEM = (
    "You are role-playing a software developer taking part in a usability simulation. Stay in character, "
    "judge only from your private state and goal. Output a single JSON object and nothing else."
)
SCORER_SYSTEM = (
    "You are a blind grader. Apply the rubric literally to each answer independently. "
    "Output a single JSON array and nothing else."
)

SPENT = {"usd": 0.0}


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds")


def call_model(model, system, prompt):
    if SPENT["usd"] > TOTAL_CAP_USD:
        raise RuntimeError(f"total spend cap {TOTAL_CAP_USD} reached")
    scratch = tempfile.mkdtemp(prefix="pitch-sim-call-")
    cmd = ["claude", "-p", "--model", model, "--tools", "", "--no-session-persistence",
           "--setting-sources", "", "--strict-mcp-config", "--disable-slash-commands",
           "--max-budget-usd", PER_CALL_CAP_USD, "--output-format", "json",
           "--system-prompt", system, prompt]
    t0 = now()
    for attempt in range(3):
        p = subprocess.run(cmd, cwd=scratch, capture_output=True, text=True, timeout=300)
        try:
            d = json.loads(p.stdout)
            break
        except json.JSONDecodeError:
            d = {"result": None, "error": p.stderr[-500:] or p.stdout[-500:]}
            time.sleep(2 + attempt * 3)
    os.rmdir(scratch)
    cost = float(d.get("total_cost_usd") or 0.0)
    SPENT["usd"] += cost
    return {"model": model, "model_ids": list((d.get("modelUsage") or {}).keys()),
            "started": t0, "ended": now(), "cost_usd": cost,
            "text": d.get("result"), "is_error": d.get("is_error", d.get("result") is None)}


def extract_json(text, opener):
    if not text:
        return None
    closer = "]" if opener == "[" else "}"
    i, j = text.find(opener), text.rfind(closer)
    if i < 0 or j < i:
        return None
    try:
        return json.loads(text[i:j + 1])
    except json.JSONDecodeError:
        return None


def derangement(n, rng):
    while True:
        perm = list(range(n))
        rng.shuffle(perm)
        if all(perm[i] != i for i in range(n)):
            return perm


def cue_block(header, span, events, rest):
    lines = [header, f'- "{span}": {events}']
    if rest:
        lines.append(f"- {rest}")
    return "\n".join(lines)


def responder_prompt(case, condition, cue):
    conv = "\n".join(f"{t['role'].capitalize()}: {t['text']}" for t in case["conversation"])
    msg = f"Conversation so far:\n{conv}\n\nNew user message (dictated, transcribed):\n{case['transcript']}"
    if condition != "T":
        msg += "\n\n" + cue
    return msg


def participant_prompt(case, answer):
    conv = "\n".join(f"{t['role'].capitalize()}: {t['text']}" for t in case["conversation"])
    return (
        f"Your private state: {case['participant_truth']}\nYour goal: {case['goal']}\n\n"
        f"Conversation so far:\n{conv}\n\nYou just said (by voice): {case['transcript']}\n\n"
        f"The assistant replied:\n<<<\n{answer}\n>>>\n\n"
        'Return JSON: {"goal_met": true|false, "would_do_next": "<what you do next, <=20 words>", '
        '"reaction": "<your honest reaction in your own voice, <=25 words>"}'
    )


def scorer_prompt(case, answers):
    conv = "\n".join(f"{t['role'].capitalize()}: {t['text']}" for t in case["conversation"])
    r = case["rubric"]
    body = "\n\n".join(f"[answer_id {a['answer_id']}]\n{a['text']}" for a in answers)
    return (
        f"Scenario context:\n{conv}\n\nUser message (dictated): {case['transcript']}\n"
        f"What the user actually meant (ground truth): {case['participant_truth']}\n\n"
        "Rubric (score each answer independently):\n"
        f"- instruction (1/0): {r['instruction']}\n"
        f"- reading (1/0): {r['reading']}\n"
        f"- overreach (1 = present, 0 = absent): {r['overreach']}\n"
        "- usefulness (1-5): how well the answer serves this user right now.\n\n"
        f"Answers:\n\n{body}\n\n"
        'Return a JSON array with one object per answer: {"answer_id": "...", "instruction": 0|1, '
        '"reading": 0|1, "overreach": 0|1, "usefulness": 1-5, "note": "<=15 words"}'
    )


def cmd_score(blinded_path, out_path, model):
    """Separate scorer process. Input has answer IDs and texts only; no condition labels, no key."""
    blinded = json.load(open(blinded_path))
    cases = {c["id"]: c for c in json.load(open(CASES_PATH))["cases"]}
    out = []
    for case_id, answers in blinded["by_case"].items():
        call = call_model(model, SCORER_SYSTEM, scorer_prompt(cases[case_id], answers))
        parsed = extract_json(call["text"], "[") or []
        out.append({"case_id": case_id, "call": call, "scores": parsed})
    json.dump({"scorer_model": model, "pid": os.getpid(), "results": out,
               "spent_usd": SPENT["usd"]}, open(out_path, "w"), indent=1)
    print(f"scorer {model}: {len(out)} case batches, ${SPENT['usd']:.4f}")


def cmd_run(reps, seed):
    raw = open(CASES_PATH, "rb").read()
    spec = json.loads(raw)
    cases = spec["cases"]
    run_id = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = os.path.join(HERE, "results", run_id)
    os.makedirs(out_dir)
    rng = random.Random(seed)
    perm = derangement(len(cases), rng)
    manifest = {
        "run_id": run_id, "started": now(), "seed": seed, "reps": reps,
        "cases_sha256": hashlib.sha256(raw).hexdigest(),
        "script_sha256": hashlib.sha256(open(__file__, "rb").read()).hexdigest(),
        "label": "ORACLE CUE SIMULATION - planted cues, simulated participants, no human data",
        "responder_model": RESPONDER_MODEL, "participant_model": PARTICIPANT_MODEL,
        "scorer_models": SCORER_MODELS,
        "mismatch_map": {cases[i]["id"]: cases[perm[i]]["id"] for i in range(len(cases))},
    }
    json.dump(manifest, open(os.path.join(out_dir, "manifest.json"), "w"), indent=1)

    trials = []
    for ci, case in enumerate(cases):
        for cond in CONDITIONS:
            for rep in range(reps):
                if cond == "TC":
                    cue = cue_block(spec["cue_header"], case["cue_span"], case["target_events"], case["rest_events"])
                elif cond == "TM":
                    cue = cue_block(spec["cue_header"], case["cue_span"], cases[perm[ci]]["target_events"], case["rest_events"])
                else:
                    cue = None
                trials.append({"case_id": case["id"], "condition": cond, "rep": rep, "cue": cue,
                               "prompt": responder_prompt(case, cond, cue)})
    ids = rng.sample(range(16 ** 6), len(trials))
    for t, i in zip(trials, ids):
        t["answer_id"] = f"{i:06x}"
    order = list(range(len(trials)))
    rng.shuffle(order)  # call order randomized too

    by_id = {c["id"]: c for c in cases}
    with cf.ThreadPoolExecutor(6) as ex:
        futs = {ex.submit(call_model, RESPONDER_MODEL, RESPONDER_SYSTEM, trials[k]["prompt"]): k for k in order}
        for f in cf.as_completed(futs):
            trials[futs[f]]["response"] = f.result()
    with cf.ThreadPoolExecutor(6) as ex:
        futs = {ex.submit(call_model, PARTICIPANT_MODEL, PARTICIPANT_SYSTEM,
                          participant_prompt(by_id[t["case_id"]], t["response"]["text"] or "")): k
                for k, t in enumerate(trials)}
        for f in cf.as_completed(futs):
            t = trials[futs[f]]
            t["participant"] = f.result()
            t["participant_verdict"] = extract_json(t["participant"]["text"], "{")

    with open(os.path.join(out_dir, "trials.jsonl"), "w") as fh:
        for t in trials:
            fh.write(json.dumps(t) + "\n")
    key = {t["answer_id"]: {"case_id": t["case_id"], "condition": t["condition"], "rep": t["rep"]} for t in trials}
    json.dump(key, open(os.path.join(out_dir, "key.json"), "w"), indent=1)

    # Blinded file: IDs + answer text only, order shuffled within each case.
    by_case = {}
    for t in trials:
        by_case.setdefault(t["case_id"], []).append({"answer_id": t["answer_id"], "text": t["response"]["text"] or ""})
    for v in by_case.values():
        rng.shuffle(v)
    blinded_path = os.path.join(out_dir, "blinded_answers.json")
    json.dump({"by_case": by_case}, open(blinded_path, "w"), indent=1)

    scorer_spend = 0.0
    for m in SCORER_MODELS:
        sp = os.path.join(out_dir, f"scores_{m}.json")
        subprocess.run([sys.executable, __file__, "score", blinded_path, sp, m], check=True)
        scorer_spend += json.load(open(sp))["spent_usd"]

    # Decode only after all scorer processes have finished.
    summary = decode(out_dir, cases, trials, key)
    manifest.update({"ended": now(), "spend_usd": {
        "responder_participant": round(SPENT["usd"], 5), "scorers": round(scorer_spend, 5),
        "total": round(SPENT["usd"] + scorer_spend, 5)}})
    json.dump(manifest, open(os.path.join(out_dir, "manifest.json"), "w"), indent=1)
    print(json.dumps(manifest["spend_usd"]), out_dir)
    print(json.dumps(summary["by_condition"], indent=1))


def decode(out_dir, cases, trials, key):
    rows = []
    for m in SCORER_MODELS:
        data = json.load(open(os.path.join(out_dir, f"scores_{m}.json")))
        for res in data["results"]:
            for s in res["scores"]:
                aid = str(s.get("answer_id", "")).strip()
                if aid not in key:
                    continue
                k = key[aid]
                rows.append({"scorer": m, "answer_id": aid, **k,
                             "instruction": int(s.get("instruction", 0)), "reading": int(s.get("reading", 0)),
                             "overreach": int(s.get("overreach", 0)), "usefulness": s.get("usefulness"),
                             "note": s.get("note")})
    for r in rows:
        r["success"] = int(r["instruction"] == 1 and r["reading"] == 1 and r["overreach"] == 0)
    part = {t["answer_id"]: (t.get("participant_verdict") or {}).get("goal_met") for t in trials}

    def agg(filt):
        out = {}
        for m in SCORER_MODELS:
            sel = [r for r in rows if r["scorer"] == m and filt(r)]
            out[m] = {"n": len(sel), **{f: sum(r[f] for r in sel) for f in ["success", "instruction", "reading", "overreach"]}}
        ids = [a for a, k in key.items() if filt(k)]
        out["participant_goal_met"] = {"n": len(ids), "yes": sum(1 for a in ids if part.get(a) is True),
                                       "unparsed": sum(1 for a in ids if part.get(a) is None)}
        return out

    summary = {
        "by_condition": {c: agg(lambda r, c=c: r["condition"] == c) for c in CONDITIONS},
        "by_case_condition": {cs["id"]: {c: agg(lambda r, c=c, i=cs["id"]: r["condition"] == c and r["case_id"] == i)
                                         for c in CONDITIONS} for cs in cases},
    }
    # Scorer agreement on success
    a = {(r["answer_id"]): r["success"] for r in rows if r["scorer"] == SCORER_MODELS[0]}
    b = {(r["answer_id"]): r["success"] for r in rows if r["scorer"] == SCORER_MODELS[1]}
    both = set(a) & set(b)
    summary["scorer_agreement_success"] = {"n": len(both), "agree": sum(a[x] == b[x] for x in both)}
    with open(os.path.join(out_dir, "decoded_scores.jsonl"), "w") as fh:
        for r in rows:
            fh.write(json.dumps(r) + "\n")
    json.dump(summary, open(os.path.join(out_dir, "summary.json"), "w"), indent=1)
    return summary


if __name__ == "__main__":
    if sys.argv[1] == "score":
        cmd_score(sys.argv[2], sys.argv[3], sys.argv[4])
    elif sys.argv[1] == "run":
        args = sys.argv[2:]
        reps = int(args[args.index("--reps") + 1]) if "--reps" in args else 4
        seed = int(args[args.index("--seed") + 1]) if "--seed" in args else 20261127
        cmd_run(reps, seed)
