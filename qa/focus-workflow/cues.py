"""Exercise the shipping path against isolated public-audio Flow history fixtures."""

from concurrent.futures import ThreadPoolExecutor
import hashlib, json, os, sqlite3, subprocess, sys, tempfile, wave
from pathlib import Path
import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
REV = "da389a4b156475b51f7945006c2e5d9fa4787fd4"
SUPPORT = Path.home() / "Library/Application Support/Pitch"
CACHE = Path.home() / "Library/Caches/Pitch/meaning-eval/dl-stress/test.parquet"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    cohort = json.loads((HERE / "cohort.json").read_text())
    assert sha(CACHE) == cohort["parquet_sha256"]
    table = pq.read_table(
        CACHE, columns=["transcription", "interpretation_id", "audio"]
    )
    runtime = SUPPORT / "runtime/plugin/bin/pitch-analyze"
    for file in ("pitch.py", "conversation.py", "personal_reference.py", "focus.py"):
        assert (ROOT / "plugin" / file).read_bytes() == subprocess.check_output(
            ["git", "-C", str(ROOT), "show", f"{REV}:plugin/{file}"]
        )
    with tempfile.TemporaryDirectory(prefix="pitch-focus-public-") as temp:
        root = Path(temp)
        os.environ.update(
            PITCH_ANALYZER=str(runtime),
            PITCH_NEUTRAL_REFERENCE="",
            PITCH_STATE_DIR=str(root / "state"),
            PITCH_FEEDBACK_DB=str(root / "missing.sqlite"),
        )
        sys.path.insert(0, str(ROOT / "plugin"))
        import pitch

        # Prepare the exact production cache schema without sharing claim history.
        s = pitch.state_connection()
        ddl = [
            r[0] for r in s.execute("select sql from sqlite_master where type='table'")
        ]
        s.close()

        def run(item):
            pair, take = item
            r = table.slice(take["row"], 1).to_pylist()[0]
            text = pair["text"]
            assert r["interpretation_id"] == take["key"] and r["transcription"] == text
            wav = root / (take["key"] + ".wav")
            subprocess.run(
                [
                    "ffmpeg",
                    "-nostdin",
                    "-v",
                    "error",
                    "-i",
                    "pipe:0",
                    "-ar",
                    "16000",
                    "-ac",
                    "1",
                    str(wav),
                ],
                input=r["audio"]["bytes"],
                check=True,
            )
            with wave.open(str(wav)) as w:
                duration = w.getnframes() / w.getframerate()
            d = sqlite3.connect(":memory:")
            state = sqlite3.connect(":memory:")
            try:
                for sql in ddl:
                    state.execute(sql)
                d.execute("CREATE TABLE History (transcriptEntityId TEXT, audio BLOB)")
                d.execute(
                    "INSERT INTO History VALUES (?,?)", (take["key"], wav.read_bytes())
                )
                row = {
                    "transcriptEntityId": take["key"],
                    "pastedText": text,
                    "formattedText": text,
                    "duration": duration,
                }
                cues = pitch.analyze(d, [row], 120, state=state, warm=True)
                assert not any(c["kind"] == "speaker_confirmed" for c in cues)
                complete = (
                    state.execute("select count(*) from prepared").fetchone()[0] == 1
                )
                return take["key"], dict(
                    events=cues,
                    context=pitch.context(cues, text) if cues else "",
                    complete=complete,
                    wav_sha256=sha(wav),
                )
            finally:
                d.close()
                state.close()

        items = [(p, t) for p in cohort["pairs"] for t in p["takes"]]
        with ThreadPoolExecutor(2) as executor:
            out = dict(executor.map(run, items))
    assert len(out) == 20
    (HERE / "voice-contexts.json").write_text(
        json.dumps({"revision": REV, "contexts": out}, indent=2) + "\n"
    )
    print(
        "analyzed",
        len(out),
        "complete",
        sum(v["complete"] for v in out.values()),
        flush=True,
    )


if __name__ == "__main__":
    main()
