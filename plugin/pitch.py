#!/usr/bin/env python3
"""Attach bounded local acoustic observations to the dictation that produced a prompt."""
import argparse
import contextlib
from dataclasses import dataclass
import datetime as dt
import errno
import fcntl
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
import conversation
import focus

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
# Repeat-word delivery: measured, never inferred. Only these keys reach the model.
REPEAT_KIND = "measured_delivery"
CONVERSATIONAL = {"speaker_confirmed", "voice_reading"}
CUE_KEYS = {"kind", "start", "end", "confidence", "recording", "words", "betweenWords", "afterWord", "beforeWord", "windowLaughter", "take", "takes",
            "textTakes", "semitones", "rangeSemitones", "moveSemitones", "levelDb", "durationS", "durationRatio", "speakerIntent", "scope", "onCue", "takeWords", "focusWord", "deliveryTone", "phraseEnding", "ironyScore", "syllablesPerSecond"}
DEMONSTRATIVES = {"this", "that", "these", "those"}
FUNCTION_WORDS = set("""a an the and or but if so of to in on at by for from with as is are was were be been am
do does did have has had i you he she it we they me him her us them my your his its our their what which who how
why when where not no yes can could will would shall should may might must just than then there here also very
between over under about into out really like um uh oh okay ok well right""".split())
REPEAT_GAP = 4.0
MAX_VOICED = 100000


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


def voiced_frames(analysis):
    frames = analysis.get("voiced", [])
    if not isinstance(frames, list) or len(frames) > MAX_VOICED:
        return []
    valid = [f for f in frames if isinstance(f, list) and len(f) == 3 and all(bounded_number(x) for x in f)
             and 0 <= f[0] <= analysis["duration"] + .01 and 40 <= f[1] <= 1000 and -120 <= f[2] <= 10]
    return valid if len(valid) == len(frames) else []


def median(values):
    ordered = sorted(values)
    mid = len(ordered) // 2
    return ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2


def semitones(a, b):
    return 12 * math.log2(a / b)


def repeatable(token):
    return token in DEMONSTRATIVES or (token not in FUNCTION_WORDS and len(token) >= 3)


def repeat_candidate(text):
    seen = set()
    for token in tokens(text):
        if repeatable(token) and token in seen:
            return True
        seen.add(token)
    return False


def measure(frames, start, end):
    inside = [f for f in frames if start <= f[0] <= end]
    if len(inside) < 3:
        return None
    pitch = [f[1] for f in inside]
    third = max(1, len(pitch) // 3)
    ordered = sorted(pitch)
    return {"hz": median(pitch), "db": median(f[2] for f in inside), "durationS": end - start,
            "rangeSemitones": semitones(ordered[-1 - len(ordered) // 10], ordered[len(ordered) // 10]),
            "moveSemitones": semitones(median(pitch[-third:]), median(pitch[:third]))}


def repeat_cues(words, frames, submitted):
    """Compare closely repeated words using their own ASR times and pitched frames.

    Occurrences the recognizer did not hear as the same word are not added, so a
    disagreement leaves fewer takes, never interpolated ones."""
    audio = []
    for entry in words:
        parts = tokens(entry.get("word", "")) if isinstance(entry.get("word"), str) else []
        start, end = entry.get("start"), entry.get("end")
        if len(parts) != 1 or not all(bounded_number(x) for x in (start, end)) or not 0 <= start < end:
            return []
        audio.append((parts[0], start, end))
    text_counts = {}
    for token in tokens(submitted):
        text_counts[token] = text_counts.get(token, 0) + 1
    trigrams = [{tuple(t for t, _, _ in audio[i + k - 2:i + k + 1]) for k in range(3)
                 if i + k - 2 >= 0 and i + k < len(audio)} for i in range(len(audio))]
    cues = []
    for token in sorted({t for t, _, _ in audio if repeatable(t) and text_counts.get(t, 0) >= 2}):
        runs, run = [], []
        for i, (t, start, _) in enumerate(audio):
            if t != token:
                continue
            if run and start - audio[run[-1]][2] > REPEAT_GAP:
                runs.append(run)
                run = []
            run.append(i)
        runs.append(run)
        for run in runs:
            # A repeated phrase ("how can you know" x3) is routine, not a deliberate take.
            # Shared context must be other words: "this and this" is not a phrase repeat.
            phrase = {i: {g for g in trigrams[i] if sum(t != token for t in g) >= 2} for i in run}
            if len(run) < 2 or all(any(phrase[i] & phrase[j] for j in run if j != i) for i in run):
                continue
            takes = [(i, measure(frames, audio[i][1], audio[i][2])) for i in run]
            takes = [(i, m) for i, m in takes if m]
            if len(takes) < 2:
                continue
            spread = lambda key: max(m[key] for _, m in takes) - min(m[key] for _, m in takes)
            pitch_spread = max(semitones(a["hz"], b["hz"]) for _, a in takes for _, b in takes)
            durations = [m["durationS"] for _, m in takes]
            if not (pitch_spread >= 2 or spread("rangeSemitones") >= 3 or spread("moveSemitones") >= 3
                    or spread("db") >= 6 or max(durations) >= 1.5 * min(durations)):
                continue
            for n, (i, m) in enumerate(takes, 1):
                others = [o for j, o in takes if j != i]
                bound = lambda x, limit: round(max(-limit, min(limit, x)), 2)
                cues.append({"kind": REPEAT_KIND, "start": round(audio[i][1], 2), "end": round(audio[i][2], 2),
                             "confidence": .7, "take": n, "takes": len(takes), "textTakes": text_counts[token],
                             "semitones": bound(semitones(m["hz"], median(o["hz"] for o in others)), 24),
                             "rangeSemitones": bound(m["rangeSemitones"], 24),
                             "moveSemitones": bound(m["moveSemitones"], 24),
                             "levelDb": bound(m["db"] - median(o["db"] for o in others), 60),
                             "durationS": bound(m["durationS"], 60),
                             "durationRatio": bound(m["durationS"] / median(o["durationS"] for o in others), 20)})
    return cues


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
        if cue["kind"] == "laughter":
            midpoint = (cue["start"] + cue["end"]) / 2
            before = [i for i, (_, end) in enumerate(intervals) if end <= midpoint - .08]
            after = [i for i, (start, _) in enumerate(intervals) if start >= midpoint + .08]
            if not any(start <= midpoint <= end for start, end in intervals):
                for side, candidates in (("afterWord", before), ("beforeWord", after)):
                    if not candidates:
                        continue
                    i = candidates[-1] if side == "afterWord" else candidates[0]
                    delta = midpoint - intervals[i][1] if side == "afterWord" else intervals[i][0] - midpoint
                    if delta > 1.5:
                        continue
                    left = max(0, i - 2) if side == "afterWord" else i
                    right = i + 1 if side == "afterWord" else min(len(audio_words), i + 3)
                    anchor = audio_words[left:right]
                    hits = positions(visible, anchor)
                    if len(anchor) >= 2 and len(hits) == 1 and len(positions(audio_words, anchor)) == 1:
                        cue[side] = offset + hits[0] + i - left + 1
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
                              model_stamp(os.environ.get("PITCH_NEUTRAL_REFERENCE", SUPPORT / "Pitch/calibration/normal.wav")), 3]))


@dataclass
class Preparation:
    status: str
    cues: list
    stages: dict
    retry_after: float = 0


def read_preparation(state, key):
    row = state.execute("SELECT status,cues,stages,retry_after FROM preparation WHERE capture=?", (key,)).fetchone()
    if row is None:
        return None
    status, cues, stages, retry_after = row
    try:
        cues, stages = json.loads(cues), json.loads(stages)
    except ValueError:
        return None
    if isinstance(cues, list) and all(isinstance(cue, dict) for cue in cues) and isinstance(stages, dict):
        return Preparation(status, cues, stages, retry_after)
    return None


def save_preparation(state, key, result):
    with state:
        state.execute("INSERT OR REPLACE INTO preparation VALUES (?,?,?,?,?)",
                      (key, result.status, json.dumps(result.cues), json.dumps(result.stages), result.retry_after))


def anchor_count(cues):
    fields = {"focusWord", "words", "betweenWords", "afterWord", "beforeWord"}
    return sum(bool(cue.keys() & fields) for cue in cues)


def checkpoint_anchor(cues, text):
    # A rise or a whole-window reading can have indices without supporting the
    # short word or event that Send is waiting for.
    words = WORD.findall(text)
    for cue in cues:
        if cue.get("kind") not in {"emphasis", "laughter", "isolated_word"}:
            continue
        if cue.keys() & {"focusWord", "betweenWords", "afterWord", "beforeWord"}:
            return True
        span = cue.get("words")
        if isinstance(span, list) and len(span) == 2 and all(type(index) is int for index in span):
            first, last = span
            if (1 <= first <= last <= len(words) and last - first < 8
                    and len(" ".join(words[first - 1:last])) <= 72):
                return True
    return False


def ready_preparation(result, warm, text):
    if result is None:
        return False
    if result.status == "complete":
        return True
    if warm:
        return result.retry_after > time.time()
    return checkpoint_anchor(result.cues, text)


@contextlib.contextmanager
def preparation_lock(state, key):
    # One lock file shared by the hook and worker. A capture gets its own byte
    # range without creating a file per take. The OS releases it on process exit.
    store = Path(state.execute("PRAGMA database_list").fetchone()[2]).parent
    byte = int(key[:12], 16)
    with (store / "preparation.lock").open("a+b") as lock:
        try:
            fcntl.lockf(lock, fcntl.LOCK_EX | fcntl.LOCK_NB, 1, byte, os.SEEK_SET)
        except OSError as exc:
            if exc.errno not in (errno.EACCES, errno.EAGAIN):
                raise
            yield False
        else:
            yield True


def run_stage(name, stages, stage):
    start = time.monotonic()
    status = "ok"
    try:
        return stage()
    except (TimeoutError, subprocess.TimeoutExpired):
        status = "timeout"
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, AttributeError):
        status = "error"
    finally:
        stages[name] = {"status": status, "ms": round((time.monotonic() - start) * 1000)}
    return None


def core_analysis(db, row, path, analyzer, deadline, env):
    if deadline - time.monotonic() < .05:
        raise TimeoutError()
    wav = db.execute("SELECT audio FROM History WHERE transcriptEntityId=? AND length(audio) BETWEEN 44 AND ?",
                     (row["transcriptEntityId"], MAX_BYTES)).fetchone()
    if not wav or not isinstance(wav[0], bytes) or wav[0][:4] != b"RIFF" or wav[0][8:12] != b"WAVE":
        raise ValueError("Recording audio unavailable")
    path.write_bytes(wav[0])
    info = tool_json(analyzer, path, deadline, env)
    return info["duration"], clean_cues(info), voiced_frames(info)


def align_cues(aligner, path, text, base_cues, voiced, deadline):
    aligned = tool_json(aligner, path, deadline)
    words = aligned["words"]
    cues = [cue.copy() for cue in base_cues]
    if "voiced" in aligned:
        measured = voiced_frames({"voiced": aligned["voiced"], "duration": MAX_CAPTURE})
    else:
        measured = voiced
    if voiced and repeat_candidate(text):
        cues.extend(repeat_cues(words, measured, text))
    word_positions(words, text, cues, 0)
    focused = focus.focus_cues(words, measured, text)
    # Keep the more specific word measurement for the same accent.
    cues = [cue for cue in cues if cue["kind"] != "emphasis" or not any(
        cue["start"] < item["end"] and item["start"] < cue["end"] for item in focused)]
    return words, cues + focused


def extra_effort(effort, path, duration, deadline, env):
    result = tool_json(effort, path, deadline, env)
    if result.get("status") != "ok":
        return None
    if abs(result["duration"] - duration) >= .15:
        raise ValueError("Effort duration mismatch")
    return [cue for cue in clean_cues(result) if cue["kind"] == "shout"]


def extra_laughter(laugher, path, duration, deadline, cues):
    result = tool_json(laugher, path, deadline)
    if abs(result["duration"] - duration) >= .15:
        raise ValueError("Laughter duration mismatch")
    events = []
    for event in clean_cues(result):
        if event["kind"] == "laughter" and not any(
                cue["kind"] == "laughter" and cue["start"] <= event["end"] + .12
                and event["start"] <= cue["end"] + .12 for cue in cues + events):
            events.append(event)
    return events


def prepare(db, row, path, tools, reference, deadline, full, single, publish):
    analyzer, aligner, laugher, reader, effort = tools
    env = {**os.environ, "PITCH_NEUTRAL_REFERENCE": reference}
    stages = {}
    core = run_stage("core", stages, lambda: core_analysis(db, row, path, analyzer, deadline, env))
    if core is None:
        return Preparation("failed", [], stages)
    duration, cues, voiced = core
    publish(Preparation("core", cues, stages))
    words = []
    text = recording_text(row)
    if (cues or voiced) and aligner.is_file():
        aligned = run_stage("alignment", stages, lambda: align_cues(aligner, path, text, cues, voiced, deadline))
        if aligned is not None:
            words, cues = aligned
            stages["alignment"]["anchors"] = anchor_count(cues)
            if checkpoint_anchor(cues, text):
                publish(Preparation("aligned", cues, stages))
    else:
        stages["alignment"] = {"status": "unavailable" if cues or voiced else "no_signal"}

    additions = []
    if effort and effort.is_file() and reference:
        limit = min(deadline, time.monotonic() + (30 if full else .9))
        learned = run_stage("effort", stages, lambda: extra_effort(effort, path, duration, limit, env))
        if learned is not None:
            cues = [cue for cue in cues if cue["kind"] != "shout"]
            additions.extend(learned)
        elif stages["effort"]["status"] == "ok":
            stages["effort"]["status"] = "abstain"
    elif effort and effort.is_file():
        stages["effort"] = {"status": "uncalibrated"}
    if laugher and laugher.is_file():
        if full or (single and duration <= 8):
            limit = min(deadline, time.monotonic() + (45 if full else 1.0))
            events = run_stage("laughter", stages, lambda: extra_laughter(laugher, path, duration, limit, cues))
            if events is not None:
                additions.extend(events)
        else:
            stages["laughter"] = {"status": "deferred"}
    if reader and reader.is_file():
        limit = min(deadline, time.monotonic() + (35 if full else 1.1))
        readings = run_stage("phrase", stages, lambda: conversation.windows(tool_json(reader, path, limit), duration))
        if readings is not None:
            additions.extend(readings)
    if words and additions:
        word_positions(words, text, additions, 0)
    elif additions and stages["alignment"]["status"] == "no_signal" and aligner.is_file():
        aligned = run_stage("alignment", stages,
                            lambda: align_cues(aligner, path, text, additions, voiced, deadline))
        if aligned is not None:
            _, additions = aligned
            stages["alignment"]["anchors"] = anchor_count(additions)
    complete = not any(stage["status"] in {"timeout", "error", "deferred"} for stage in stages.values())
    return Preparation("complete" if complete else "partial", cues + additions, stages)


def get_preparation(state, key, text, deadline, warm, wait_for_cache, compute):
    while True:
        cached = read_preparation(state, key)
        if ready_preparation(cached, warm, text):
            return cached, "cache" if cached.status == "complete" else "checkpoint"
        with preparation_lock(state, key) as acquired:
            # The prior owner may have completed between the read and the lock.
            if acquired:
                cached = read_preparation(state, key)
                if ready_preparation(cached, warm, text):
                    return cached, "cache" if cached.status == "complete" else "checkpoint"
                if deadline - time.monotonic() < .05:
                    return cached, "deadline"

                def publish(result):
                    if warm and (cached is None or not checkpoint_anchor(cached.cues, text)):
                        save_preparation(state, key, result)

                result = compute(publish)
                # A warm retry may fail after an earlier run verified the anchor.
                if cached and cached.cues and (result.status == "failed" or (
                        checkpoint_anchor(cached.cues, text) and not checkpoint_anchor(result.cues, text))):
                    result = Preparation("partial", cached.cues, result.stages)
                if warm:
                    if result.status != "complete":
                        result.retry_after = time.time() + 20
                    save_preparation(state, key, result)
                return result, "warm" if warm else "cold"
        remaining = deadline - time.monotonic()
        if not wait_for_cache or remaining < .05:
            return read_preparation(state, key), "in_flight"
        time.sleep(min(.05, remaining))


def analyze(db, rows, budget, state=None, warm=False, diagnostics=None, wait_for_cache=True):
    analyzer = os.environ.get("PITCH_ANALYZER", Path(__file__).parent / "bin/pitch-analyze")
    aligner = Path(os.environ.get("PITCH_ALIGNER", DEFAULT_ALIGNER))
    laugh_path = os.environ.get("PITCH_LAUGHER", str(SUPPORT / "Pitch/laugh/bin/pitch-laugh"))
    laugher = Path(laugh_path) if laugh_path else None
    reader_path = os.environ.get("PITCH_MEANING_READER", str(conversation.READER))
    reader = Path(reader_path) if reader_path else None
    effort_path = os.environ.get("PITCH_EFFORT", str(SUPPORT / "Pitch/effort/bin/pitch-effort"))
    effort = Path(effort_path) if effort_path else None
    tools = analyzer, aligner, laugher, reader, effort
    deadline = time.monotonic() + budget
    model_files = [model_stamp(tool) if tool else None for tool in (laugher, reader, effort)]
    captures = []
    for row in rows:
        reference = reference_for(db, row["transcriptEntityId"])
        key = digest(json.dumps([capture_key(row, analyzer, aligner), reference, model_files, 13]))
        cached = read_preparation(state, key) if state is not None else None
        captures.append((row, recording_text(row), reference, key, cached))
    pending = sum(not ready_preparation(cached, warm, text) for _, text, _, _, cached in captures)
    delivery = []
    offset = 0
    with tempfile.TemporaryDirectory(prefix="pitch-") as tmp:
        for idx, (row, text, reference, key, cached) in enumerate(captures, 1):
            started = time.monotonic()
            if ready_preparation(cached, warm, text):
                result = cached
                source = "cache" if cached.status == "complete" else "checkpoint"
            else:
                # A single slow take cannot spend another one’s remaining budget.
                take_deadline = started + (deadline - started) / pending if pending > 1 and not warm and state else deadline
                pending -= 1
                path = Path(tmp) / f"capture-{idx}.wav"

                def compute(publish):
                    result = prepare(db, row, path, tools, reference, take_deadline, warm or budget > 10,
                                     len(rows) == 1, publish)
                    if result.status == "failed" and state is None:
                        raise ValueError("Recording analysis unavailable")
                    return result

                if state is None:
                    result, source = compute(lambda _: None), "replay"
                else:
                    result, source = get_preparation(state, key, text, take_deadline, warm, wait_for_cache, compute)
            cues = [cue.copy() for cue in result.cues] if result else []
            if diagnostics is not None:
                diagnostics.append({"recording": idx, "source": source, "status": result.status if result else "unavailable",
                                    "stages": result.stages if result else {}, "anchors": anchor_count(cues),
                                    "ms": round((time.monotonic() - started) * 1000)})
            # Personal confirmation can change after inference; never cache it as a model reading.
            word_count = len(tokens(text))
            labels = conversation.confirmed(row["transcriptEntityId"], float(row["duration"]))
            for label in labels:
                if word_count:
                    label["takeWords"] = [1, word_count]
                if label["scope"] == "event":
                    match = next((c for c in cues if c["kind"] == label["onCue"]
                                  and round(c["start"], 2) == round(label["start"], 2)
                                  and round(c["end"], 2) == round(label["end"], 2)), None)
                    if match:
                        label.update({k: match[k] for k in ("words", "betweenWords", "afterWord", "beforeWord") if k in match})
            cues.extend(labels)
            for cue in cues:
                for field in ("words", "betweenWords", "takeWords"):
                    if field in cue:
                        cue[field] = [i + offset for i in cue[field]]
                for field in ("afterWord", "beforeWord", "focusWord"):
                    if field in cue:
                        cue[field] += offset
                cue["recording"] = idx
                delivery.append(cue)
            offset += word_count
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
                analyze(db, [row], 90, state=state, warm=True, wait_for_cache=False)
                count += 1
        return count


def emitted(cue):
    out = {}
    for key in CUE_KEYS & cue.keys():
        value = cue[key]
        if key == "kind":
            if value not in KINDS | {REPEAT_KIND} | CONVERSATIONAL:
                return None
        elif key in ("scope","speakerIntent","deliveryTone","phraseEnding","onCue"):
            if not conversation.fixed_value(key, value):
                return None
        elif key in ("words", "betweenWords", "takeWords"):
            if not (isinstance(value, list) and len(value) == 2 and all(type(i) is int and i > 0 for i in value)):
                continue
        elif not bounded_number(value) or abs(value) > 10000:
            return None
        out[key] = value
    return out if {"kind", "start", "end", "confidence", "recording"} <= out.keys() else None


def context(cues, submitted=""):
    cues = [c for c in map(emitted, cues) if c]
    if not cues:
        return ""
    confirmed = [c for c in cues if c["kind"] == "speaker_confirmed"]
    readings = [c for c in cues if c["kind"] == "voice_reading"]
    events = [c for c in cues if c["kind"] in KINDS]
    repeats = [c for c in cues if c["kind"] == REPEAT_KIND]
    strongest = (sorted(events, key=lambda item: -item["confidence"])[:16] + repeats[:12]
                 + confirmed[:10] + conversation.select_readings(readings))
    strongest.sort(key=lambda item: (item["recording"], item["start"]))
    # Supply the word the speaker already submitted. Inferring it by counting
    # indices in prose made a receiver answer about the wrong part of a sentence.
    submitted_words = WORD.findall(submitted)
    for cue in strongest:
        for index_key, text_key in (("focusWord","focusedText"), ("afterWord","afterText"), ("beforeWord","beforeText")):
            pos = cue.get(index_key)
            if type(pos) is int and 1 <= pos <= len(submitted_words):
                word = submitted_words[pos - 1]
                if len(word) <= 48:
                    cue[text_key] = word
    guide = ("Pitch delivery observations for the current user message. Respond to the user's actual request. "
             "Use delivery silently in ordinary conversation. If the user asks what was heard, report the "
             "observed sound and the words around it, and distinguish uncertain locations. "
             "Times are seconds within the numbered recording. Word indices refer to the submitted message, "
             "starting at one. takeWords is the entire recording's inclusive text range. "
             "windowLaughter means possible laughter somewhere in the entire window. Its word span only "
             "identifies the window; do not assign that laugh to a word or to a particular speaker. "
             "shout estimates raised vocal effort relative to a baseline. It can trigger on ordinary speech; "
             "never treat it as a statement of anger or an instruction. "
             "afterWord and beforeWord locate the middle of a sound in a speech gap; "
             "words gives the inclusive span that touches a detection window; betweenWords gives "
             "exclusive flanking anchors. A laugh can accompany teasing or genuine delight. ")
    if repeats:
        guide += ("measured_delivery compares acoustic takes of a repeated word. Count only verified times. "
                  "semitones and levelDb are relative to siblings, moveSemitones describes pitch change, "
                  "durationRatio is relative length, and textTakes can include unmatched words. ")
    if any("focusWord" in cue for cue in strongest):
        guide += ("focusedText quotes the user's own stressed word. Consider what alternative that word "
                  "contrasts with. If that distinction changes the answer, address it directly without "
                  "inventing the alternative or commenting on the speaker's voice. ")
    return guide + conversation.POLICY + json.dumps(strongest, sort_keys=True, ensure_ascii=True,
                                                     allow_nan=False, separators=(",", ":"))


def state_connection():
    default_dir = SUPPORT / "Pitch"
    store = Path(os.environ.get("PITCH_STATE_DIR") or default_dir)
    store.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(store / "claims.sqlite3", timeout=.35)
    db.execute("CREATE TABLE IF NOT EXISTS claims (recording TEXT PRIMARY KEY, turn TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS turns (turn TEXT PRIMARY KEY, prompt TEXT NOT NULL, context TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS prepared (capture TEXT PRIMARY KEY, cues TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS partial_prepared (capture TEXT PRIMARY KEY, cues TEXT NOT NULL, retry_after REAL NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS preparation (capture TEXT PRIMARY KEY, status TEXT NOT NULL,"
               " cues TEXT NOT NULL, stages TEXT NOT NULL, retry_after REAL NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS turn_diagnostics (turn TEXT PRIMARY KEY, details TEXT NOT NULL)")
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
    prompt_hash = digest(prompt)
    with contextlib.closing(state_connection()) as state:
        with contextlib.closing(flow_connection()) as db:
            rows = match_recent(db, prompt, time.time())
            if not rows:
                return ""
            ids = [digest(row["transcriptEntityId"]) for row in rows]
            # Steering messages share the active Codex turn ID. A retry must
            # match the same submitted words AND the same physical recording.
            turn = digest(json.dumps([session, turn_id, prompt_hash, ids]))
            owners = [state.execute("SELECT turn FROM claims WHERE recording=?", (key,)).fetchone() for key in ids]
            if any(owners):
                legacy = digest(json.dumps([session, turn_id]))
                if owners[0] and all(owner == owners[0] for owner in owners) and owners[0][0] in (turn, legacy):
                    return already_sent(state, owners[0][0], prompt_hash) or ""
                return ""
            recordings = []
            observed = context(analyze(db, rows, 7.5, state=state, diagnostics=recordings), prompt)
        failed_without_context = not observed and any(
            recording["status"] in {"failed", "unavailable"} for recording in recordings)
        diagnostics = json.dumps({"match": "exact", "recordings": recordings,
                                  "context": "ready" if observed else "unavailable" if failed_without_context else "empty"})
        # Serialize claims only after inference. Failures can retry and another
        # chat cannot claim any portion of this group a second time.
        with state:
            state.execute("BEGIN IMMEDIATE")
            cached = already_sent(state, turn, prompt_hash)
            if cached is not None:
                return cached
            state.execute("INSERT OR REPLACE INTO turn_diagnostics VALUES (?, ?)", (turn, diagnostics))
            if not failed_without_context:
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
        submitted = " ".join(recording_text(row) for row in rows)
        print(json.dumps({"recordings": len(rows), "cues": delivery, "context": context(delivery, submitted)}, indent=2))
        return 0
    except (OSError, sqlite3.Error, subprocess.SubprocessError, ValueError, TypeError, TimeoutError) as exc:
        print("Pitch replay failed: " + str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
