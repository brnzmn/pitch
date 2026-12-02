"""Drive the normally trusted installed Codex hook with a single isolated Flow fixture."""
import argparse
from datetime import datetime, timezone, timedelta
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import tempfile

DESKTOP = "/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex"


def delivered(context):
    laughter = '"kind":"laughter"' in context or bool(re.search(
        r"^- Laughter (?:centered|detected|overlaps) ", context, re.MULTILINE))
    legacy = re.findall(r'"focusedText":("(?:[^"\\]|\\.)*")', context)
    focused = [json.loads(word).casefold() for word in legacy]
    focused.extend(word.casefold() for word in re.findall(r"^- Stress on “([^”]+)”", context, re.MULTILINE))
    return laughter, focused


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("fixture", type=Path, help="Flow-format speech fixture produced by build_audio.py")
    p.add_argument("--id", default="hosttest-L1")
    p.add_argument("--expect-focus", help="Verify exact stressed-word receipt on a public recorded take")
    args = p.parse_args()
    with sqlite3.connect(args.fixture.resolve().as_uri() + "?mode=ro", uri=True) as source:
        row = source.execute("SELECT duration,formattedText,audio FROM History WHERE transcriptEntityId=?", (args.id,)).fetchone()
    if row is None:
        p.exit(1, "Missing requested test recording.\n")
    with tempfile.TemporaryDirectory(prefix="pitch-host-turn-") as tmp:
        base = Path(tmp)
        dbpath = base / "history.sqlite"
        duration, text, audio = row
        with sqlite3.connect(dbpath) as db:
            db.execute("""CREATE TABLE History(transcriptEntityId, timestamp, app, duration, status,
                          pastedText, formattedText, isArchived, audio, micDevice)""")
            stamp = (datetime.now(timezone.utc)-timedelta(seconds=duration+1)).strftime("%Y-%m-%d %H:%M:%S.%f +00:00")
            db.execute("INSERT INTO History VALUES(?,?,?,?,?,?,?,?,?,?)",
                       (args.id, stamp, "com.openai.codex", duration, "formatted",text,text,0,audio,"test input"))
        state = base / "state"
        env = dict(os.environ, PITCH_FLOW_DB=str(dbpath), PITCH_STATE_DIR=str(state), PITCH_NEUTRAL_REFERENCE="")
        policy = ("Audio-context integration test. Answer from the delivery context attached to the next message. "
                  "Reply with just the type of sound, the approximate time, and the nearest preceding word if known. "
                  "If no audio context was attached, reply exactly NO-CUE. Do not call any tools.")
        if args.expect_focus:
            policy = ("I am testing my dictation. Tell me which exact word stands out acoustically "
                      "in my next message. Reply with that single word, or UNKNOWN if there is no such "
                      "evidence. Do not call any tools.")
        out = base / "answer.txt"
        run = subprocess.run([DESKTOP, "exec", "--ephemeral","--skip-git-repo-check", "--ignore-rules",
                              "-s","read-only","-c","developer_instructions="+json.dumps(policy),
                              "-c",'model_reasoning_effort="low"',"-o",str(out),"-"],
                             input=text, cwd=base, env=env, text=True, capture_output=True, timeout=120)
        if run.returncode:
            raise SystemExit("Codex failed: " + run.stderr[-1000:])
        answer = out.read_text().strip()
        if not (state/"claims.sqlite3").exists():
            raise SystemExit("No claim store from the installed hook; model replied: " + answer)
        with sqlite3.connect((state/"claims.sqlite3").as_uri()+"?mode=ro", uri=True) as db:
            rows = db.execute("SELECT context FROM turns").fetchall()
        has_laughter, focused = delivered(rows[0][0] if len(rows) == 1 else "")
        verified = has_laughter and ("laugh" in answer.lower() or "chuckl" in answer.lower())
        evidence = {"laughterDelivered":has_laughter}
        if args.expect_focus:
            expected = args.expect_focus.casefold()
            verified = expected in focused and answer.casefold().strip(" .!\"'\n") == expected
            evidence = {"focusDelivered": focused}
        print(json.dumps({"hookRan":bool(rows),**evidence,"modelAnswer":answer,"receiptPassed":verified}))
        if not verified:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
