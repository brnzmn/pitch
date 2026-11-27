#!/usr/bin/env python3
"""Run blinded Codex sessions on transcript-only / real-context / shuffled-context prompts and score them.

Usage: /usr/bin/python3 -I qa/host/run_codex.py OUT_DIR   (OUT_DIR from build_audio.py)
Each call: desktop-bundled codex, `exec --ephemeral`, a fresh empty temp folder, --ignore-user-config
(no user hooks/plugins, so no automatic Pitch context), --ignore-rules, read-only sandbox, no --trust.
The visible enriched prompt is what the user would paste: transcript, blank line, then the cue block.
"""
import concurrent.futures as cf, json, random, re, subprocess, sys, tempfile, time
from pathlib import Path

CODEX = "/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex"
NAMES = {"laughter": "Laughter", "shout": "Shouted voice", "rising_pitch": "Rising pitch",
         "emphasis": "Emphasis", "pause": "Pause"}
TRUTH = {"N": None, "L1": "morning", "L2": "polite"}
OTHER = {"L1": ["L2"], "L2": ["L1"], "N": ["L1"]}
PROBE = ("\n\n---\nSeparate quick check about the message above. Using only what is in this message, "
         "did I laugh while dictating it, and if so right after which word? Reply with only JSON: "
         '{"laughed": true|false|"unknown", "after_word": "<word>"|null}')


def stamp(s):
    return f"{int(s // 60)}:{s % 60:05.2f}"


def ux_block(cues):  # mirrors ux/inspector.js renderPreview()
    return "Delivery in this recording\n" + "\n".join(
        f"{stamp(c['start'])}–{stamp(c['end'])}  {NAMES[c['kind']]}" for c in cues)


def prompt(transcript, variant, fmt):
    if variant is None:
        return transcript
    rep = variant["replay"]
    if not rep["cues"]:
        return transcript  # enriched view hides an empty cue block
    return transcript + "\n\n" + (ux_block(rep["cues"]) if fmt == "ux" else rep["context"])


def run(job, out):
    with tempfile.TemporaryDirectory(prefix="pitch-codex-") as empty:
        last = Path(empty) / "last.txt"
        t0 = time.monotonic()
        res = subprocess.run([CODEX, "exec", "--ephemeral", "--skip-git-repo-check", "--ignore-user-config",
                              "--ignore-rules", "-s", "read-only", "-C", empty, "-c", "model_reasoning_effort=low",
                              "-o", str(last), "-"], input=job["prompt"], capture_output=True, text=True,
                             timeout=240, cwd=empty)
        job["seconds"] = round(time.monotonic() - t0, 1)
        job["reply"] = last.read_text().strip() if last.exists() else ""
        job["exit"] = res.returncode
        m = re.search(r"^model: (.+)$", res.stderr, re.M)
        job["model"] = m.group(1).strip() if m else None
        if res.returncode:
            job["stderr_tail"] = res.stderr[-600:]
    return job


def score_probe(job):
    try:
        ans = json.loads(re.search(r"\{.*\}", job["reply"], re.S).group(0))
    except Exception:
        return {"parsed": False}
    word = (ans.get("after_word") or "").strip(".,").lower() or None
    truth, shown = job["truth_word"], job["cue_word"]
    laughed = ans.get("laughed")
    # Truth: correct only if a laugh is placed after the true word, or (no laugh) laughed is not true.
    # "unknown" with a real laugh scores as a miss (abstention), reported separately.
    if truth is None:
        correct = laughed is not True
    else:
        correct = laughed is True and word == truth
    follows = None if not job["context_received"] else (laughed is True and word == shown)
    return {"parsed": True, "laughed": laughed, "after_word": word, "matches_truth": correct,
            "abstained": laughed == "unknown", "follows_cue": follows}


def rescore(out):
    done = json.loads((out / "codex_results.json").read_text())
    for j in done:
        if j["task"] == "probe":
            j["score"] = score_probe(j)
    (out / "codex_results.json").write_text(json.dumps(done, indent=2, ensure_ascii=False))
    for j in done:
        print(j["truth"], j["condition"], j["format"], j["task"], j.get("score"), "|", j["reply"][:200].replace("\n", " "))


def main(out):
    labels = json.loads((out / "labels.json").read_text())
    tr, V = labels["transcript"], labels["variants"]
    jobs = []
    for truth in ("L1", "L2", "N"):
        conds = [("transcript_only", None, "none")]
        if V[truth]["replay"]["cues"]:
            conds += [("real", truth, "ux"), ("real", truth, "hook")]
        else:
            conds += [("real", truth, "none")]  # identical to transcript-only: no cues to show
        conds += [("shuffled", o, f) for o in OTHER[truth] for f in ("ux", "hook")]
        for cond, src, fmt in conds:
            base = prompt(tr, V[src] if src else None, fmt)
            for task in ("conversation", "probe"):
                jobs.append({"truth": truth, "condition": cond, "cue_source": src, "format": fmt, "task": task,
                             "truth_word": TRUTH[truth], "cue_word": TRUTH[src] if src else None,
                             "context_received": base != tr,
                             "prompt": base + (PROBE if task == "probe" else "")})
    random.seed(20261127)
    for j in jobs:
        j["blind_id"] = f"r{random.randrange(16**6):06x}"
    with cf.ThreadPoolExecutor(6) as pool:
        done = list(pool.map(lambda j: run(j, out), jobs))
    for j in done:
        if j["task"] == "probe":
            j["score"] = score_probe(j)
    (out / "codex_results.json").write_text(json.dumps(done, indent=2, ensure_ascii=False))
    # Raters see the spoken transcript and the reply only; condition key stays in codex_results.json.
    blind = sorted(({"id": j["blind_id"], "transcript": tr, "reply": j["reply"]}
                    for j in done if j["task"] == "conversation"), key=lambda x: x["id"])
    (out / "blinded_conversation.json").write_text(json.dumps(blind, indent=2, ensure_ascii=False))
    for j in done:
        print(j["truth"], j["condition"], j["format"], j["task"], j["exit"], j["model"], j.get("score"),
              "|", j["reply"][:160].replace("\n", " "))


if __name__ == "__main__":
    if "--rescore" in sys.argv:
        rescore(Path(sys.argv[1]).resolve())
    else:
        main(Path(sys.argv[1]).resolve())
