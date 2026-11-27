#!/usr/bin/env python3
"""Attach bounded local acoustic observations to the dictation that produced a prompt."""
import argparse
import contextlib
import datetime as dt
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
import unicodedata

from personal_reference import reference_for

APP = "com.openai.codex"
SUPPORT = Path.home() / "Library/Application Support"
DEFAULT_FLOW = SUPPORT / "Wispr Flow/flow.sqlite"
DEFAULT_ALIGNER = SUPPORT / "Pitch/align/bin/pitch-align"
FRESH_SECONDS = 90
MAX_CAPTURE = 1800
MAX_BYTES = 120 * 1024 * 1024
KINDS = {"shout", "laughter", "rising_pitch", "emphasis", "pause"}
HISTORY_FIELDS = "transcriptEntityId, timestamp, app, duration, status, pastedText, formattedText, isArchived"
WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)*", re.UNICODE)


def normalized(text):
    return " ".join(unicodedata.normalize("NFC", text).split())


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def recording_text(row):
    return normalized(row["pastedText"] or row["formattedText"] or "")


def times(row):
    start = dt.datetime.fromisoformat(row["timestamp"].replace(" +", "+").replace("Z", "+00:00"))
    if start.tzinfo is None:
        raise ValueError("Flow timestamp lacks an offset")
    duration = float(row["duration"])
    if not 0 < duration <= MAX_CAPTURE:
        raise ValueError("Unsupported recording length")
    return start.timestamp(), start.timestamp() + duration


def flow_connection():
    path = Path(os.environ.get("PITCH_FLOW_DB", DEFAULT_FLOW)).expanduser().resolve()
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0.15)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA query_only = ON")
    return db


def match_recent(db, prompt, now):
    # Flow writes the recording start in History.timestamp. A long dictation can
    # be fresh on release even if recording started several minutes ago.
    earliest = dt.datetime.fromtimestamp(now - 2 * MAX_CAPTURE, dt.timezone.utc)
    since = earliest.strftime("%Y-%m-%d %H:%M:%S")
    recent = db.execute(
        f"SELECT {HISTORY_FIELDS} FROM History WHERE timestamp >= ? ORDER BY timestamp DESC LIMIT 129",
        (since,),
    ).fetchall()
    if len(recent) == 129:
        return []
    # An unfinished/empty capture adds no words. A finalized dictation in another
    # app or an archived entry breaks the run. Never hop over an unrelated paste.
    records = [r for r in recent if recording_text(r)]
    matches = []
    for end, last in enumerate(records):
        if last["app"] != APP or last["isArchived"]:
            continue
        _, finished = times(last)
        if not -3 <= now - finished <= FRESH_SECONDS:
            continue
        text = ""
        next_start = None
        for idx in range(end, len(records)):
            row = records[idx]
            if row["app"] != APP or row["isArchived"] or row["status"] != "formatted":
                break
            start, stop = times(row)
            if next_start is not None and not -3 <= next_start - stop <= FRESH_SECONDS:
                break
            text = normalized(recording_text(row) + " " + text)
            if not prompt.endswith(text):
                break
            if text == prompt:
                matches.append((end, list(reversed(records[end:idx + 1]))))
                break
            next_start = start
    if len(matches) == 1 and matches[0][0] == 0:
        return matches[0][1]
    return []


def bounded_number(x):
    return type(x) in (int, float) and math.isfinite(x)


def clean_cues(analysis):
    duration = analysis["duration"]
    if not bounded_number(duration) or not 0 < duration <= MAX_CAPTURE:
        raise ValueError("Invalid analyzer duration")
    valid = []
    for cue in analysis["cues"]:
        kind = cue.get("kind")
        start, end, confidence = (cue.get(k) for k in ("start", "end", "confidence"))
        if kind not in KINDS or not all(bounded_number(x) for x in (start, end, confidence)):
            continue
        if 0 <= start < end <= duration + 0.01 and 0 <= confidence <= 1:
            valid.append({"kind": kind, "start": round(start, 2), "end": round(end, 2),
                          "confidence": round(confidence, 3)})
    return sorted(valid, key=lambda cue: cue["start"])


def tokens(text):
    return [s.casefold().replace("’", "'") for s in WORD.findall(text)]


def word_positions(words, submitted, cues, offset):
    # A context window must be unique in BOTH transcripts. Identical isolated
    # words have no anchor if distinct occurrences cannot be disambiguated.
    visible = tokens(submitted)
    audio_words, intervals = [], []
    previous_start = 0
    for entry in words:
        parts = tokens(entry.get("word", ""))
        start, end = entry.get("start"), entry.get("end")
        if len(parts) != 1 or not all(bounded_number(x) for x in (start, end)):
            return
        if not previous_start <= start < end:
            return
        previous_start = start
        audio_words.extend(parts)
        intervals.append((start, end))

    def positions(haystack, needle):
        size = len(needle)
        return [i for i in range(len(haystack) - size + 1) if haystack[i:i + size] == needle]

    for cue in cues:
        overlap = [i for i, (start, end) in enumerate(intervals)
                   if min(end, cue["end"]) > max(start, cue["start"])]
        if overlap:
            first, last = overlap[0], overlap[-1]
            for pad in range(4):
                left, right = max(0, first - pad), min(len(audio_words), last + pad + 1)
                window = audio_words[left:right]
                if len(window) < min(3, len(visible)) and audio_words != visible:
                    continue
                hits = positions(visible, window)
                if len(hits) == 1 and len(positions(audio_words, window)) == 1:
                    word = offset + hits[0] + first - left + 1
                    cue["words"] = [word, word + last - first]
                    break
        else:
            # A nonverbal sound can occur entirely between spoken words.
            first = next((i for i, (start, _) in enumerate(intervals) if start >= cue["end"]), len(intervals))
            last = first - 1
        if "words" in cue or first < 3 or last + 3 >= len(intervals):
            continue
        if not overlap and (cue["start"] - intervals[first - 1][1] > 1.5 or intervals[last + 1][0] - cue["end"] > 1.5):
            continue
        # If ASR disagrees on a word, only report the surrounding verified
        # bounds. This is useful for laughter, fillers and drawn-out sounds.
        anchors = [audio_words[first - 3:first], audio_words[last + 1:last + 4]]
        matches = [positions(visible, anchor) for anchor in anchors]
        if not all(len(m) == 1 and len(positions(audio_words, a)) == 1 for m, a in zip(matches, anchors)):
            continue
        before, after = matches[0][0] + 2, matches[1][0]
        if 0 < after - before <= 5:
            cue["betweenWords"] = [offset + before + 1, offset + after + 1]



def tool_json(exe, path, deadline, env=None):
    remaining = deadline - time.monotonic()
    if remaining < .05:
        raise TimeoutError()
    result = subprocess.run([str(exe), str(path)], check=True, timeout=remaining, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    return json.loads(result.stdout)


def model_stamp(exe):
    try:
        meta = Path(exe).stat()
        return [str(exe), meta.st_size, meta.st_mtime_ns]
    except OSError:
        return [str(exe), None]


def capture_key(row, analyzer, aligner):
    return digest(json.dumps([row["transcriptEntityId"], recording_text(row),
                              model_stamp(analyzer), model_stamp(aligner),
                              model_stamp(os.environ.get("PITCH_NEUTRAL_REFERENCE", SUPPORT / "Pitch/calibration/normal.wav")), 2]))


def analyze(db, rows, budget, state=None, warm=False):
    analyzer = os.environ.get("PITCH_ANALYZER", Path(__file__).parent / "bin/pitch-analyze")
    aligner = Path(os.environ.get("PITCH_ALIGNER", DEFAULT_ALIGNER))
    deadline = time.monotonic() + budget
    segments = []
    with tempfile.TemporaryDirectory(prefix="pitch-") as tmp:
        for idx, row in enumerate(rows, 1):
            reference = reference_for(db, row["transcriptEntityId"])
            key = digest(capture_key(row, analyzer, aligner) + "\n" + reference)
            text = recording_text(row)
            cached = state.execute("SELECT cues FROM prepared WHERE capture = ?", (key,)).fetchone() if state else None
            if cached:
                segments.append((None, text, json.loads(cached[0]), key))
                continue
            wav = db.execute("SELECT audio FROM History WHERE transcriptEntityId = ? AND length(audio) BETWEEN 44 AND ?",
                             (row["transcriptEntityId"], MAX_BYTES)).fetchone()
            if not wav or not isinstance(wav[0], bytes) or wav[0][:4] != b"RIFF" or wav[0][8:12] != b"WAVE":
                raise ValueError("Recording audio unavailable")
            path = Path(tmp) / f"capture-{idx}.wav"
            path.write_bytes(wav[0])
            info = tool_json(analyzer, path, deadline, {**os.environ, "PITCH_NEUTRAL_REFERENCE": reference})
            segments.append((path, text, clean_cues(info), key))
        # Preserve acoustics for all matched recordings before doing optional alignment.
        delivery = []
        offset = 0
        for idx, (path, text, cues, key) in enumerate(segments, 1):
            if path and cues and aligner.is_file():
                try:
                    words = tool_json(aligner, path, deadline).get("words", [])
                    word_positions(words, text, cues, 0)
                except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, TimeoutError):
                    pass
            if path and warm:
                with state:
                    state.execute("INSERT OR REPLACE INTO prepared VALUES (?, ?)", (key, json.dumps(cues)))
            for cue in cues:
                for field in ("words", "betweenWords"):
                    if field in cue:
                        cue[field] = [i + offset for i in cue[field]]
                cue["recording"] = idx
                delivery.append(cue)
            offset += len(tokens(text))
    return delivery


def warm_recent():
    # Run this as the same local user as the hook. It spends extra model time
    # while the user edits and leaves only numeric observations in the cache.
    with contextlib.closing(flow_connection()) as db, contextlib.closing(state_connection()) as state:
        now = time.time()
        earliest = dt.datetime.fromtimestamp(now - MAX_CAPTURE - FRESH_SECONDS, dt.timezone.utc)
        rows = db.execute(f"SELECT {HISTORY_FIELDS} FROM History WHERE timestamp >= ? AND app = ? "
                          "AND status = 'formatted' AND isArchived = 0 ORDER BY timestamp DESC LIMIT 16",
                          (earliest.strftime("%Y-%m-%d %H:%M:%S"), APP)).fetchall()
        count = 0
        for row in rows:
            if recording_text(row) and -3 <= now - times(row)[1] <= FRESH_SECONDS:
                analyze(db, [row], 90, state=state, warm=True)
                count += 1
        return count


def context(cues):
    if not cues:
        return ""
    strongest = sorted(cues, key=lambda item: -item["confidence"])[:16]
    strongest.sort(key=lambda item: (item["recording"], item["start"]))
    return ("Pitch observed the following acoustic events in this dictated message. "
            "Times are seconds within each recording in submission order. Optional words are "
            "one-based inclusive indices in the submitted message. betweenWords gives exclusive flanking indices when only nearby words agree. Use these observations in context. "
            "A louder voice or a laugh alone does not establish intent or who made the sound. "
            + json.dumps(strongest, ensure_ascii=True, allow_nan=False, separators=(",", ":")))


def state_connection():
    default_dir = SUPPORT / "Pitch"
    store = Path(os.environ.get("PITCH_STATE_DIR") or default_dir)
    store.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(store / "claims.sqlite3", timeout=.35)
    db.execute("CREATE TABLE IF NOT EXISTS claims (recording TEXT PRIMARY KEY, turn TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS turns (turn TEXT PRIMARY KEY, prompt TEXT NOT NULL, context TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS prepared (capture TEXT PRIMARY KEY, cues TEXT NOT NULL)")
    return db


def already_sent(state, turn, prompt_hash):
    row = state.execute("SELECT prompt, context FROM turns WHERE turn = ?", (turn,)).fetchone()
    if row is None:
        return None
    return row[1] if row[0] == prompt_hash else ""


def hook(event):
    if event.get("hook_event_name") != "UserPromptSubmit":
        return ""
    session, turn_id, prompt = (event.get(key) for key in ("session_id", "turn_id", "prompt"))
    if not all(isinstance(x, str) and x.strip() for x in (session, turn_id, prompt)):
        return ""
    prompt = normalized(prompt)
    turn = digest(json.dumps([session, turn_id]))
    prompt_hash = digest(prompt)
    with contextlib.closing(state_connection()) as state:
        cached = already_sent(state, turn, prompt_hash)
        if cached is not None:
            return cached
        with contextlib.closing(flow_connection()) as db:
            rows = match_recent(db, prompt, time.time())
            if not rows:
                return ""
            ids = [digest(row["transcriptEntityId"]) for row in rows]
            if any(state.execute("SELECT 1 FROM claims WHERE recording = ?", (i,)).fetchone() for i in ids):
                return already_sent(state, turn, prompt_hash) or ""
            observed = context(analyze(db, rows, 7.5, state=state))
        # Serialize claims only after inference. Failures can retry and another
        # chat cannot claim any portion of this group a second time.
        with state:
            state.execute("BEGIN IMMEDIATE")
            cached = already_sent(state, turn, prompt_hash)
            if cached is not None:
                return cached
            state.executemany("INSERT INTO claims VALUES (?, ?)", ((key, turn) for key in ids))
            state.execute("INSERT INTO turns VALUES (?, ?, ?)", (turn, prompt_hash, observed))
        return observed


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    commands.add_parser("hook", help="Read a Codex event from stdin and fail open on errors.")
    warm = commands.add_parser("warm", help="Precompute cues for recently finished Codex dictations.")
    warm.add_argument("--watch", action="store_true", help="Keep warming while the process runs.")
    replay = commands.add_parser("replay", help="Analyze explicitly selected Flow history without claiming it.")
    replay.add_argument("--id", dest="ids", action="append", required=True,
                        help="Flow transcriptEntityId; repeat in spoken order for a combined prompt.")
    args = cli.parse_args()
    if args.command == "hook":
        try:
            result = hook(json.load(sys.stdin))
            if result:
                print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                                        "additionalContext": result}}))
        except Exception:
            # Every failure must leave the user's prompt usable, including a
            # changed third-party schema, a locked DB, or an unavailable model.
            pass
        return 0
    if args.command == "warm":
        while True:
            try:
                count = warm_recent()
                if not args.watch:
                    print(json.dumps({"eligible": count}))
                    return 0
            except (OSError, sqlite3.Error, subprocess.SubprocessError, ValueError, TimeoutError) as exc:
                if not args.watch:
                    print(str(exc), file=sys.stderr)
                    return 1
            time.sleep(1)
    try:
        with contextlib.closing(flow_connection()) as db:
            rows = []
            for ident in args.ids:
                row = db.execute(f"SELECT {HISTORY_FIELDS} FROM History WHERE transcriptEntityId = ?", (ident,)).fetchone()
                if row is None:
                    raise ValueError("Selected recording does not exist")
                rows.append(row)
            delivery = analyze(db, rows, 180)
        print(json.dumps({"recordings": len(rows), "cues": delivery, "context": context(delivery)}, indent=2))
        return 0
    except (OSError, sqlite3.Error, subprocess.SubprocessError, ValueError, TypeError, TimeoutError) as exc:
        print("Pitch replay failed: " + str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
