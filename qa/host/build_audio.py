#!/usr/bin/env python3
"""Build labelled test recordings, a temporary Flow-compatible DB, and run the real Pitch replay.

Usage: /usr/bin/python3 -I qa/host/build_audio.py OUT_DIR
Inputs: macOS `say` (voice Samantha) for two fictional clauses; ESC-50 fold1 clip 1-1791-A-26.wav
(class 26 "laughing", CC BY-NC 3.0, freesound-derived; https://github.com/karolpiczak/ESC-50).
Never touches live Flow history: PITCH_FLOW_DB points at OUT_DIR/flow.sqlite, PITCH_STATE_DIR at OUT_DIR/state.
"""
import array, json, os, sqlite3, subprocess, sys, wave
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ANALYZER = os.environ.get("PITCH_ANALYZER", "/Users/baranozmen/Documents/ChatGPT/pitch/plugin/bin/pitch-analyze")
LAUGH_SRC = Path(os.environ.get("LAUGH_SRC", "/private/tmp/pitch-speech-public/1-1791-A-26.wav"))
VOICE = "Samantha"
RATE = 16000
CLAUSE_A = "I booked the ferry to Marlow Island for Saturday morning,"
CLAUSE_B = "and the captain promised the seagulls would stay polite."
TRANSCRIPT = CLAUSE_A + " " + CLAUSE_B


def to_pcm(src, dst):
    subprocess.run(["afconvert", "-f", "WAVE", "-d", f"LEI16@{RATE}", "-c", "1", str(src), str(dst)], check=True)
    with wave.open(str(dst)) as w:
        assert w.getframerate() == RATE and w.getnchannels() == 1 and w.getsampwidth() == 2
        return array.array("h", w.readframes(w.getnframes()))


def trim(samples, thresh=300):
    idx = [i for i, s in enumerate(samples) if abs(s) > thresh]
    return samples[idx[0]:idx[-1] + 1] if idx else samples


def loudest(samples, seconds):
    n, hop = int(seconds * RATE), RATE // 20
    best = max(range(0, max(1, len(samples) - n), hop),
               key=lambda i: sum(abs(s) for s in samples[i:i + n:8]))
    return best, samples[best:best + n]


def silence(seconds):
    return array.array("h", [0] * int(seconds * RATE))


def write(path, samples):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE)
        w.writeframes(samples.tobytes())


def main(out):
    out.mkdir(parents=True, exist_ok=True)
    src = out / "src"; src.mkdir(exist_ok=True)
    clauses = []
    for name, text in (("a", CLAUSE_A), ("b", CLAUSE_B)):
        subprocess.run(["say", "-v", VOICE, "-o", str(src / f"{name}.aiff"), text], check=True)
        clauses.append(trim(to_pcm(src / f"{name}.aiff", src / f"{name}.wav")))
    laugh_full = to_pcm(LAUGH_SRC, src / "laugh16k.wav")
    laugh_off, laugh = loudest(laugh_full, 1.5)
    a, b = clauses
    sec = lambda x: round(len(x) / RATE, 3)
    variants = {}
    # N: no laughter. L1: chuckle after clause A. L2: chuckle after clause B. Same words in all three.
    plans = {
        "N": [("speech_a", a), ("gap", silence(0.3)), ("speech_b", b), ("tail", silence(0.4))],
        "L1": [("speech_a", a), ("gap", silence(0.2)), ("laugh", laugh), ("gap", silence(0.2)),
               ("speech_b", b), ("tail", silence(0.4))],
        "L2": [("speech_a", a), ("gap", silence(0.3)), ("speech_b", b), ("gap", silence(0.2)),
               ("laugh", laugh), ("tail", silence(0.4))],
    }
    for key, parts in plans.items():
        samples, t, segs = array.array("h"), 0.0, []
        for label, chunk in parts:
            segs.append({"label": label, "start": round(t, 3), "end": round(t + sec(chunk), 3)})
            samples.extend(chunk); t += sec(chunk)
        write(out / f"{key}.wav", samples)
        variants[key] = {"wav": f"{key}.wav", "duration": round(t, 3), "segments": segs}
    # Temporary Flow-compatible DB with the columns pitch.py reads.
    db_path = out / "flow.sqlite"
    db_path.unlink(missing_ok=True)
    db = sqlite3.connect(db_path)
    db.execute("CREATE TABLE History (transcriptEntityId TEXT PRIMARY KEY, timestamp TEXT, app TEXT, duration REAL,"
               " status TEXT, pastedText TEXT, formattedText TEXT, isArchived INTEGER, audio BLOB)")
    for i, (key, v) in enumerate(variants.items()):
        db.execute("INSERT INTO History VALUES (?,?,?,?,?,?,?,?,?)",
                   (f"hosttest-{key}", f"2026-11-27 10:0{i}:00.000 +00:00", "com.openai.codex", v["duration"],
                    "formatted", TRANSCRIPT, TRANSCRIPT, 0, (out / v["wav"]).read_bytes()))
    db.commit(); db.close()
    env = dict(os.environ, PITCH_FLOW_DB=str(db_path), PITCH_ANALYZER=ANALYZER,
               PITCH_STATE_DIR=str(out / "state"), PITCH_NEUTRAL_REFERENCE="")
    for key, v in variants.items():
        raw = subprocess.run([ANALYZER, str(out / v["wav"])], check=True, capture_output=True, text=True, env=env)
        v["raw_analyzer"] = json.loads(raw.stdout)
        rep = subprocess.run(["/usr/bin/python3", "-B", str(REPO / "plugin/pitch.py"), "replay", "--id",
                              f"hosttest-{key}"], capture_output=True, text=True, env=env, timeout=300)
        if rep.returncode:
            raise SystemExit(f"replay {key} failed: {rep.stderr}")
        v["replay"] = json.loads(rep.stdout)
    meta = {"transcript": TRANSCRIPT, "voice": VOICE, "rate": RATE, "analyzer": ANALYZER,
            "aligner": str(Path.home() / "Library/Application Support/Pitch/align/bin/pitch-align"),
            "neutral_reference": "disabled (synthetic voice)",
            "laugh_source": {"file": LAUGH_SRC.name, "dataset": "ESC-50 fold1, class 26 laughing",
                             "license": "CC BY-NC 3.0", "excerpt_start_s": round(laugh_off / RATE, 2),
                             "excerpt_len_s": 1.5},
            "pitch_git": subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"],
                                        capture_output=True, text=True).stdout.strip(),
            "variants": variants}
    (out / "labels.json").write_text(json.dumps(meta, indent=2))
    print(json.dumps({k: {"segments": v["segments"], "raw": v["raw_analyzer"]["cues"],
                          "replay_cues": v["replay"]["cues"]} for k, v in variants.items()}, indent=1))


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
