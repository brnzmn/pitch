"""Build the two public stress fixtures, then package their actual local Codex receipts."""
import argparse
import base64
import html
import json
from pathlib import Path
import sqlite3
import wave

SENTENCE = "Shocking that the kids are going to France this summer."
PAIRS = ((22, "kids"), (23, "France"))


def build(cache, work, output):
    work.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(work / "public-takes.sqlite") as db:
        db.execute("CREATE TABLE IF NOT EXISTS History(transcriptEntityId PRIMARY KEY, duration, formattedText, audio)")
        panels = []
        for row, word in PAIRS:
            wav = cache / f"st-{row}.wav"
            with wave.open(str(wav)) as source:
                seconds = source.getnframes() / source.getframerate()
            audio = wav.read_bytes()
            db.execute("INSERT OR IGNORE INTO History VALUES (?,?,?,?)", (str(row), seconds, SENTENCE, audio))
            if output:
                receipt = json.loads((work / (word.lower() + ".json")).read_text())
                if not receipt["receiptPassed"] or receipt["modelAnswer"].casefold() != word.casefold():
                    raise ValueError("A verified Codex response is required for each recording")
                transcript = html.escape(SENTENCE).replace(word, "<mark>" + word + "</mark>")
                encoded = base64.b64encode(audio).decode("ascii")
                panels.append(f'<section><p>{transcript}</p><audio controls preload="metadata" '
                              f'aria-label="Listen to the take with stress on {word}" '
                              f'src="data:audio/wav;base64,{encoded}"></audio>'
                              f'<p class="reply">Codex picked <strong>{html.escape(receipt["modelAnswer"])}</strong>.</p></section>')
    if not output:
        return
    document = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Hear the difference · Pitch</title>
<style>body{margin:48px auto;padding:0 22px;max-width:42rem;font:17px/1.5 system-ui;color:#24232c;background:#faf9f6}
h1{font-size:2rem}section{padding:14px 20px;background:white;border:1px solid #d4d2cd;border-radius:12px;margin:16px 0}
section p:first-child{font-size:1.2rem}audio{width:100%}mark{background:#ffdd83;color:#302500;padding:0 3px}
.reply,footer{font-size:.95rem}footer{margin-top:24px}a{color:#443482}</style>
<main><h1>Hear the difference</h1><p>One actor recorded the same sentence twice. We asked Codex which word
stood out. It received the transcript and Pitch’s notes from each recording.</p>""" + "".join(panels) + """
<footer>In a separate ordinary conversation, Codex talked about France on both takes.
Identifying the accent proved easier than using it in a reply.
Recordings from <a href="https://huggingface.co/datasets/slprl/StressTest">StressTest</a>,
CC BY-NC 4.0.</footer></main></html>"""
    with output.open("x", encoding="utf-8") as f:
        f.write(document)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("cache", type=Path, help="Directory containing the frozen study WAVs")
    p.add_argument("work", type=Path, help="Fixture database and verified Codex receipts")
    p.add_argument("--output", type=Path, help="Create a standalone HTML with playable recordings")
    args = p.parse_args()
    build(args.cache, args.work, args.output)
