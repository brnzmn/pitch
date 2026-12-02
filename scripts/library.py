"""Read recent Codex dictations and their delivery observations for the local Mac app."""
import argparse
import contextlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugin"))
import pitch
from visible_context import render
from passages import interpret
from recording_view import envelope, word_timings


def history():
    with contextlib.closing(pitch.flow_connection()) as db:
        rows = db.execute("""SELECT transcriptEntityId AS id, timestamp AS date,
                 substr(coalesce(nullif(pastedText,''), formattedText,''),1,100) AS title
                 FROM History WHERE app=? AND status='formatted' AND isArchived=0
                 AND length(audio) BETWEEN 44 AND ? ORDER BY timestamp DESC LIMIT 30""",
                          (pitch.APP, pitch.MAX_BYTES))
        return [dict(row) for row in rows]


def selected(db, key):
    row = db.execute(f"""SELECT {pitch.HISTORY_FIELDS} FROM History WHERE
                       transcriptEntityId=? AND app=? AND isArchived=0 AND status='formatted'""",
                     (key, pitch.APP)).fetchone()
    if not row:
        raise ValueError("This dictation is no longer available in local Flow history.")
    return row


def recording_view(key):
    with contextlib.closing(pitch.state_connection()) as state:
        with contextlib.closing(pitch.flow_connection()) as db:
            # The measurement engine reads this same snapshot if it needs the
            # audio again. Release Flow before constructing the view.
            db.execute("BEGIN")
            row = selected(db, key)
            audio_row = db.execute("SELECT audio FROM History WHERE transcriptEntityId=? AND length(audio) BETWEEN 44 AND ?",
                                   (key, pitch.MAX_BYTES)).fetchone()
            text = pitch.recording_text(row)
            aligned_takes = {}
            cues = pitch.analyze(db, [row], 120, state=state, warm=True, aligned_takes=aligned_takes)
        audio = audio_row[0] if audio_row else None
        waveform = envelope(audio)
        timings = word_timings(state, audio, text, waveform["duration"], aligned_takes.get(key)) if waveform else []
        receipt = state.execute("""SELECT length(t.context) FROM claims c JOIN turns t ON t.turn=c.turn
                                   WHERE c.recording=?""", (pitch.digest(key),)).fetchone()
    passages = interpret(text, cues, timings)
    status = "unmatched" if receipt is None else ("with_notes" if receipt[0] else "without_notes")
    return {"id": key, "text": text, "context": render(text, cues, passages), "receipt": status,
            "waveform": waveform, "passages": passages,
            "cues": [c for c in cues if c["kind"] != "speaker_confirmed"]}, audio


def detail(key):
    view, _ = recording_view(key)
    return view


def main():
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest="action", required=True)
    commands.add_parser("list")
    for command in ("detail", "review"):
        sub = commands.add_parser(command)
        sub.add_argument("id")
        if command == "review":
            sub.add_argument("passage", nargs="?", type=int)
    a = p.parse_args()
    try:
        if a.action == "review":
            import review
            print(review.make_review(a.id, initial_passage=a.passage))
        else:
            print(json.dumps(history() if a.action == "list" else detail(a.id), ensure_ascii=False))
    except (OSError, ValueError, RuntimeError) as exc:
        p.exit(1, str(exc) + "\n")


if __name__ == "__main__":
    main()
