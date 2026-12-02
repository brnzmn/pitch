"""Speaker-confirmed "What I meant" labels for Pitch recordings, stored locally.

Labels are fixed enum values bound to one Flow recording ID and either the whole
recording or one bounded cue span. There is no free-text field, so nothing the
speaker types can reach developer context. Flow history is never opened here.

CLI (all output is JSON):
  tool.py get ID
  tool.py set ID INTENT [--kind KIND --start S --end E]
  tool.py clear ID [--kind KIND --start S --end E]
  tool.py eval            # export every confirmed reference label
  tool.py intents         # the fixed vocabulary
"""
import argparse
import contextlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import time

INTENTS = {
    "playful": "Playful or teasing",
    "appreciation": "Sincere appreciation",
    "correction": "Correcting something",
    "question": "Asking a question",
    "instruction": "Emphatic instruction",
    "unsure": "Not sure",
}
# Cue kinds the analyzer emits; anything else is rejected so labels stay joinable.
KINDS = ("shout", "laughter", "rising_pitch", "emphasis", "pause", "measured_delivery", "isolated_word", "voice_reading")
SOURCE = "speaker_confirmed"
ID_PATTERN = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")
MAX_SECONDS = 3600.0
SCHEMA = """CREATE TABLE IF NOT EXISTS labels (
    recording_id TEXT NOT NULL,
    target TEXT NOT NULL,
    kind TEXT,
    start REAL,
    end REAL,
    intent TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'speaker_confirmed',
    updated REAL NOT NULL,
    PRIMARY KEY (recording_id, target))"""


def db_path():
    override = os.environ.get("PITCH_FEEDBACK_DB")
    if override:
        return Path(override)
    return Path.home() / "Library/Application Support/Pitch/feedback.sqlite"


def connect(path=None):
    path = Path(path) if path else db_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(str(path), timeout=5)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute(SCHEMA)
    with contextlib.suppress(OSError):
        os.chmod(path, 0o600)
    return db


def _check_id(recording_id):
    if not isinstance(recording_id, str) or not ID_PATTERN.match(recording_id):
        raise ValueError("Recording ID must be 1-128 characters of letters, digits, '_', '.', ':' or '-'.")
    return recording_id


def target_for(kind=None, start=None, end=None):
    """Return the stable key for a whole recording or one cue span (times rounded to 10 ms)."""
    if kind is None and start is None and end is None:
        return "recording", None, None, None
    if kind not in KINDS:
        raise ValueError("Cue kind must be one of: " + ", ".join(KINDS))
    try:
        start, end = round(float(start), 2), round(float(end), 2)
    except (TypeError, ValueError):
        raise ValueError("An event label needs numeric --start and --end seconds.") from None
    if not (0 <= start <= end <= MAX_SECONDS):
        raise ValueError("Event span must satisfy 0 <= start <= end <= 3600 seconds.")
    return f"event:{kind}:{start:.2f}-{end:.2f}", kind, start, end


def _row(row):
    item = {"recording_id": row["recording_id"], "scope": "recording" if row["target"] == "recording" else "event",
            "intent": row["intent"], "source": row["source"]}
    if row["kind"] is not None:
        item.update(kind=row["kind"], start=row["start"], end=row["end"])
    return item


def get(recording_id, path=None):
    _check_id(recording_id)
    with contextlib.closing(connect(path)) as conn:
        rows = conn.execute("SELECT * FROM labels WHERE recording_id=? ORDER BY target", (recording_id,)).fetchall()
        return {"recording_id": recording_id, "labels": [_row(r) for r in rows]}


def set_label(recording_id, intent, kind=None, start=None, end=None, path=None):
    """Idempotent upsert: repeating the same call leaves one identical row."""
    _check_id(recording_id)
    if intent not in INTENTS:
        raise ValueError("Intent must be one of: " + ", ".join(INTENTS))
    target, kind, start, end = target_for(kind, start, end)
    with contextlib.closing(connect(path)) as conn:
        with conn:
            conn.execute("""INSERT INTO labels (recording_id,target,kind,start,end,intent,source,updated)
                VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(recording_id,target) DO UPDATE SET
                intent=excluded.intent, updated=excluded.updated""",
                         (recording_id, target, kind, start, end, intent, SOURCE, time.time()))
    return get(recording_id, path)


def clear(recording_id, kind=None, start=None, end=None, path=None):
    _check_id(recording_id)
    target = target_for(kind, start, end)[0]
    with contextlib.closing(connect(path)) as conn:
        with conn:
            conn.execute("DELETE FROM labels WHERE recording_id=? AND target=?", (recording_id, target))
    return get(recording_id, path)


def eval_labels(path=None, include_unsure=False):
    """Every speaker-confirmed reference label, for voice evals. Unsure answers are excluded by default."""
    with contextlib.closing(connect(path)) as conn:
        rows = conn.execute("SELECT * FROM labels WHERE source=? ORDER BY recording_id, target", (SOURCE,)).fetchall()
    return [_row(r) for r in rows if include_unsure or r["intent"] != "unsure"]


def annotate(recording_id, cues, path=None):
    """Return copies of cues with `confirmed` set where the speaker labeled that exact cue span.

    Unlabeled cues get `confirmed: None` and stay inferred. Also returns the whole-recording label.
    Matching is exact on kind and 10 ms-rounded start/end, so a label never spreads to another take.
    """
    labels = get(recording_id, path=path)["labels"]
    spans = {(l["kind"], l["start"], l["end"]): l["intent"] for l in labels if l["scope"] == "event"}
    whole = next((l["intent"] for l in labels if l["scope"] == "recording"), None)
    out = []
    for cue in cues:
        copy = dict(cue)
        key = (cue.get("kind"), round(float(cue.get("start", -1)), 2), round(float(cue.get("end", -1)), 2))
        copy["confirmed"] = spans.get(key)
        out.append(copy)
    return {"recording": whole, "cues": out}


def context_line(recording_id, ordinal=1, path=None):
    """Fixed-vocabulary line the lead may append to context for this same take only, or '' if none.

    Example: 'speaker_confirmed take=1 recording=playful; emphasis 1.20-1.80=instruction'
    """
    labels = [l for l in get(recording_id, path=path)["labels"] if l["intent"] != "unsure"]
    if not labels:
        return ""
    parts = []
    for l in labels:
        if l["scope"] == "recording":
            parts.insert(0, f"recording={l['intent']}")
        else:
            parts.append(f"{l['kind']} {l['start']:.2f}-{l['end']:.2f}={l['intent']}")
    return f"{SOURCE} take={int(ordinal)} " + "; ".join(parts)


def main(argv=None):
    p = argparse.ArgumentParser(description="Pitch speaker feedback labels")
    sub = p.add_subparsers(dest="action", required=True)
    sub.add_parser("get").add_argument("id")
    s = sub.add_parser("set")
    s.add_argument("id")
    s.add_argument("intent", choices=list(INTENTS))
    c = sub.add_parser("clear")
    c.add_argument("id")
    for cmd in (s, c):
        cmd.add_argument("--kind")
        cmd.add_argument("--start")
        cmd.add_argument("--end")
    e = sub.add_parser("eval")
    e.add_argument("--include-unsure", action="store_true")
    sub.add_parser("intents")
    a = p.parse_args(argv)
    try:
        if a.action == "get":
            result = get(a.id)
        elif a.action == "set":
            result = set_label(a.id, a.intent, a.kind, a.start, a.end)
        elif a.action == "clear":
            result = clear(a.id, a.kind, a.start, a.end)
        elif a.action == "eval":
            result = eval_labels(include_unsure=a.include_unsure)
        else:
            result = [{"intent": k, "title": v} for k, v in INTENTS.items()]
    except (ValueError, sqlite3.Error, OSError) as exc:
        p.exit(1, str(exc) + "\n")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
