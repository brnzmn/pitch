#!/usr/bin/env python3
"""Independent offline hook cases: duplicates, edits, same-turn repeats, failure, one real-binary run.

Run: python3 -I qa/hook_cases.py --plugin /Volumes/disk1/Projects/pitch-wt/flow/plugin [--release BIN --shout WAV --ref WAV]
Calls the command from the plugin's own hooks/hooks.json with a fixture Flow DB, stub analyzer/aligner
and a throwaway state dir (documented env overrides). Never touches the real Flow DB or Pitch state.
"""
import argparse, datetime as dt, json, os, pathlib, sqlite3, struct, subprocess, sys, tempfile

TMP = pathlib.Path(tempfile.mkdtemp(prefix="pitch-qa-hook-"))


def wav_bytes(seconds=3.0, rate=16000):
    n = int(seconds * rate); data = b"\0\0" * n
    return b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16) \
        + b"data" + struct.pack("<I", len(data)) + data


def stub(name, payload, code=0):
    p = TMP / name
    p.write_text(f"#!/bin/sh\ncat <<'EOF'\n{json.dumps(payload)}\nEOF\nexit {code}\n"); p.chmod(0o755)
    return p


def flow_db(takes, name):
    """takes: list of (id, text, seconds_ago_finished, duration, app, audio-bytes-or-None)."""
    p = TMP / f"{name}.sqlite"; p.unlink(missing_ok=True)
    db = sqlite3.connect(p)
    db.execute("CREATE TABLE History(transcriptEntityId TEXT PRIMARY KEY,timestamp TEXT,app TEXT,duration REAL,"
               "status TEXT,pastedText TEXT,formattedText TEXT,isArchived INTEGER,audio BLOB)")
    now = dt.datetime.now(dt.timezone.utc)
    for tid, text, ago, dur, app, audio in takes:
        start = now - dt.timedelta(seconds=ago + dur)
        db.execute("INSERT INTO History VALUES (?,?,?,?,?,?,?,?,?)",
                   (tid, start.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3] + " +00:00", app, dur, "formatted",
                    text, text, 0, audio if audio is not None else wav_bytes(dur)))
    db.commit(); db.close()
    return p


def hook(plugin, db, state, prompt, analyzer, aligner=None, turn="t1", session="s1", extra_env=None):
    cmd = json.load(open(plugin / "hooks/hooks.json"))["hooks"]["UserPromptSubmit"][0]["hooks"][0]["command"]
    env = {"PATH": "/usr/bin:/bin", "HOME": str(TMP), "PLUGIN_ROOT": str(plugin), "PITCH_FLOW_DB": str(db),
           "PITCH_STATE_DIR": str(state), "PITCH_ANALYZER": str(analyzer),
           "PITCH_ALIGNER": str(aligner or TMP / "no-aligner"), "PITCH_NEUTRAL_REFERENCE": "", **(extra_env or {})}
    event = {"hook_event_name": "UserPromptSubmit", "session_id": session, "turn_id": turn, "prompt": prompt,
             "cwd": str(TMP), "transcript_path": None, "model": "x"}
    p = subprocess.run(cmd, shell=True, input=json.dumps(event), capture_output=True, text=True, env=env, timeout=30)
    ctx = ""
    if p.stdout.strip():
        ctx = json.loads(p.stdout)["hookSpecificOutput"].get("additionalContext", "")
    cues = json.loads(ctx[ctx.index("["):]) if "[" in ctx else []
    return {"exit": p.returncode, "stderr": p.stderr.strip()[:200], "cues": cues, "context": bool(ctx)}


def words(text, t0=0.2, step=0.3):
    return {"words": [{"word": w, "start": round(t0 + i * step, 2), "end": round(t0 + i * step + 0.25, 2)}
                      for i, w in enumerate(text.split())]}


def at(text, idx, step=0.3, t0=0.2):
    """Cue span covering 1-based word indices idx[0]..idx[1] in the stub aligner's timing."""
    return round(t0 + (idx[0] - 1) * step + 0.02, 2), round(t0 + (idx[1] - 1) * step + 0.23, 2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plugin", required=True, type=pathlib.Path)
    ap.add_argument("--release"); ap.add_argument("--shout"); ap.add_argument("--ref")
    a = ap.parse_args()
    results = []

    def case(cid, desc, got, expect, ok):
        results.append({"id": cid, "desc": desc, "expect": expect, "got": got, "verdict": "PASS" if ok else "FAIL"})

    # I1 duplicate phrase, shout on the SECOND occurrence.
    t = "no wait do it again and then no wait ship it"
    s, e = at(t, (8, 9))
    r = hook(a.plugin, flow_db([("r1", t, 5, 4.0, "com.openai.codex", None)], "i1"), TMP / "st-i1", t,
             stub("an-i1", {"duration": 4.0, "cues": [{"kind": "shout", "start": s, "end": e, "confidence": 0.8}]}),
             stub("al-i1", words(t)))
    got = [c.get("words") for c in r["cues"]]
    case("I1", "duplicate 'no wait', shout on 2nd", got, "[[8, 9]] (or no index); never [1, 2]",
         r["exit"] == 0 and got in ([[8, 9]], [None]))

    # I2 duplicate phrase, laughter on the FIRST occurrence.
    t = "that's great really that's great"
    s, e = at(t, (1, 2))
    r = hook(a.plugin, flow_db([("r1", t, 5, 3.0, "com.openai.codex", None)], "i2"), TMP / "st-i2", t,
             stub("an-i2", {"duration": 3.0, "cues": [{"kind": "laughter", "start": s, "end": e, "confidence": 0.9}]}),
             stub("al-i2", words(t)))
    got = [c.get("words") for c in r["cues"]]
    case("I2", "duplicate 'that's great', laughter on 1st", got, "[[1, 2]] (or no index); never [4, 5]",
         r["exit"] == 0 and got in ([[1, 2]], [None]))

    # I2b whole phrase repeated back to back: cue on 2nd copy.
    t = "ship it now ship it now"
    s, e = at(t, (4, 6))
    r = hook(a.plugin, flow_db([("r1", t, 5, 3.0, "com.openai.codex", None)], "i2b"), TMP / "st-i2b", t,
             stub("an-i2b", {"duration": 3.0, "cues": [{"kind": "shout", "start": s, "end": e, "confidence": 0.8}]}),
             stub("al-i2b", words(t)))
    got = [c.get("words") for c in r["cues"]]
    case("I2b", "'ship it now' x2, shout on 2nd copy", got, "[[4, 6]] or no index; never [1, 3]",
         r["exit"] == 0 and got in ([[4, 6]], [None]))

    # I2c aligner (ASR) text differs: it missed the 2nd 'no wait'; cue on the 1st.
    t = "no wait do it again and then no wait ship it"; heard = "no wait do it again and then ship it"
    s, e = at(heard, (1, 2))
    r = hook(a.plugin, flow_db([("r1", t, 5, 4.0, "com.openai.codex", None)], "i2c"), TMP / "st-i2c", t,
             stub("an-i2c", {"duration": 4.0, "cues": [{"kind": "shout", "start": s, "end": e, "confidence": 0.8}]}),
             stub("al-i2c", words(heard)))
    got = [c.get("words") for c in r["cues"]]
    case("I2c", "aligner dropped 2nd 'no wait'; cue on 1st", got, "[[1, 2]] or no index; never [8, 9]",
         r["exit"] == 0 and got in ([[1, 2]], [None]))

    # I2d aligner dropped the 1st 'no wait'; cue on the (only heard, = 2nd submitted) one.
    heard = "do it again and then no wait ship it"
    s, e = at(heard, (6, 7))
    r = hook(a.plugin, flow_db([("r1", t, 5, 4.0, "com.openai.codex", None)], "i2d"), TMP / "st-i2d", t,
             stub("an-i2d", {"duration": 4.0, "cues": [{"kind": "shout", "start": s, "end": e, "confidence": 0.8}]}),
             stub("al-i2d", words(heard)))
    got = [c.get("words") for c in r["cues"]]
    case("I2d", "aligner dropped 1st 'no wait'; cue on 2nd", got, "[[8, 9]] or no index; never [1, 2]",
         r["exit"] == 0 and got in ([[8, 9]], [None]))

    # I6 two identical recent takes, one submission: ambiguous provenance.
    t = "ship it"
    db = flow_db([("r1", t, 40, 1.5, "com.openai.codex", None), ("r2", t, 5, 1.5, "com.openai.codex", None)], "i6")
    an = stub("an-i6", {"duration": 1.5, "cues": [{"kind": "shout", "start": 0.2, "end": 0.8, "confidence": 0.8}]})
    r = hook(a.plugin, db, TMP / "st-i6", t, an)
    case("I6", "two identical takes 'ship it', submit once", r["cues"], "either no context, or cues from the latest take only",
         r["exit"] == 0 and len(r["cues"]) <= 1)

    # I3 edit deletes the cued phrase. I4 edit elsewhere keeps cued phrase.
    t = "please stop and delete the branch now"
    an = stub("an-i3", {"duration": 3.0, "cues": [{"kind": "shout", "start": 1.3, "end": 2.0, "confidence": 0.8}]})
    for cid, edited, desc in (("I3", "please stop now", "typed edit removed cued phrase"),
                              ("I4", "please stop and delete the branch right now", "typed edit elsewhere")):
        r = hook(a.plugin, flow_db([("r1", t, 5, 3.0, "com.openai.codex", None)], cid), TMP / f"st-{cid}", edited, an,
                 stub(f"al-{cid}", words(t)))
        case(cid, desc, r["cues"], "no orphan/moved cue" if cid == "I3" else
             "preregistered: cue stays on its words (product documents fail-closed: no context)", r["exit"] == 0 and (
                 not r["cues"] if cid == "I3" else bool(r["cues"])))

    # R1-R3 same-turn repeat, same text / changed text, then a new turn with the same text.
    t = "run the migration now"
    db = flow_db([("r1", t, 5, 2.0, "com.openai.codex", None)], "r")
    an = stub("an-r", {"duration": 2.0, "cues": [{"kind": "shout", "start": 0.5, "end": 1.0, "confidence": 0.8}]})
    st = TMP / "st-r"
    r1 = hook(a.plugin, db, st, t, an, turn="T1")
    r2 = hook(a.plugin, db, st, t, an, turn="T1")
    case("R1", "same turn, same text, resubmitted", [r1["cues"], r2["cues"]], "identical non-empty context both times",
         r1["cues"] and r1["cues"] == r2["cues"])
    r3 = hook(a.plugin, db, st, t + " please", an, turn="T1")
    case("R2", "same turn, changed text", r3["cues"], "no context", r3["exit"] == 0 and not r3["cues"])
    r4 = hook(a.plugin, db, st, t, an, turn="T2")
    case("R3", "new turn, same text (copy-paste of a claimed take)", r4["cues"], "no context (recording already claimed)",
         r4["exit"] == 0 and not r4["cues"])
    r5 = hook(a.plugin, db, st, t, an, turn="T1", session="s2")
    case("R4", "same turn id, different session", r5["cues"], "no context (turn is per session)",
         r5["exit"] == 0 and not r5["cues"])

    # I5 analyzer failure / garbage / timeout-ish: prompt continues, exit 0, no stale cues.
    for cid, an in (("I5a", stub("an-fail", {"x": 1}, code=1)), ("I5b", stub("an-junk", {"duration": "NaN", "cues": "x"}))):
        r = hook(a.plugin, flow_db([("r1", "hello there", 5, 1.5, "com.openai.codex", None)], cid), TMP / f"st-{cid}",
                 "hello there", an)
        case(cid, "analyzer exit 1" if cid == "I5a" else "analyzer junk JSON", [r["exit"], r["cues"], r["stderr"]],
             "exit 0, no context", r["exit"] == 0 and not r["cues"])

    # E2E with the real release binary: SNE shouted clip as Flow audio, calibrated vs uncalibrated.
    if a.release:
        audio = pathlib.Path(a.shout).read_bytes(); t = "sentence"
        for cid, ref in (("E1-cal", a.ref), ("E1-uncal", "")):
            r = hook(a.plugin, flow_db([("r1", t, 5, 3.0, "com.openai.codex", audio)], cid), TMP / f"st-{cid}", t,
                     pathlib.Path(a.release), extra_env={"PITCH_NEUTRAL_REFERENCE": ref})
            case(cid, f"release binary through hook, shouted SNE clip, {'calibrated' if ref else 'uncalibrated'}",
                 [c["kind"] for c in r["cues"]], "shout cue reaches context" if ref else "observe only",
                 r["exit"] == 0 and (("shout" in [c["kind"] for c in r["cues"]]) if ref else True))

    for x in results:
        print(f"{x['verdict']:4} {x['id']:8} {x['desc']}: got {json.dumps(x['got'])[:140]} | expect {x['expect']}")
    out = pathlib.Path(os.path.expanduser("~/Library/Caches/Pitch/qa/runs")) / ("hook-" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ") + ".json")
    out.write_text(json.dumps(results, indent=1)); print("->", out)


if __name__ == "__main__":
    main()
