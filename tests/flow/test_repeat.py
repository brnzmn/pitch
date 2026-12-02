"""Repeat-word delivery: unit checks plus the real native analyzer on generated audio."""
import array
import datetime as dt
import importlib.util
import json
import math
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import wave

REPO = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("pitch", REPO / "plugin/pitch.py")
pitch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pitch)

THIS = [("between", .5, .8), ("this", 1.0, 1.3), ("and", 1.5, 1.6), ("this", 1.9, 2.2),
        ("and", 2.4, 2.5), ("this", 2.8, 3.1)]
TEXT = "Between this and this and this"


def words(spec_):
    return [{"word": w, "start": s, "end": e} for w, s, e in spec_]


def frames(spans):
    """spans: (start, end, hz_start, hz_end, db) -> 20 ms voiced frames."""
    out = []
    for start, end, a, b, db in spans:
        n = int(round((end - start) / .02))
        out += [[round(start + .02 * k, 2), a + (b - a) * k / max(1, n - 1), db] for k in range(n)]
    return out


class RepeatUnit(unittest.TestCase):
    def test_three_distinct_takes_are_measured_relative_to_siblings(self):
        f = frames([(1.0, 1.3, 110, 110, -30), (1.9, 2.2, 110, 170, -30), (2.8, 3.1, 200, 200, -20)])
        cues = pitch.repeat_cues(words(THIS), f, TEXT)
        self.assertEqual([c["take"] for c in cues], [1, 2, 3])
        self.assertTrue(all(c["kind"] == "measured_delivery" and c["textTakes"] == 3 for c in cues))
        self.assertGreater(cues[1]["moveSemitones"], 4)
        self.assertGreater(cues[2]["semitones"], 6)
        self.assertGreater(cues[2]["levelDb"], 8)
        self.assertEqual([c["start"] for c in cues], [1.0, 1.9, 2.8])

    def test_asr_disagreement_keeps_fewer_takes_and_never_interpolates(self):
        heard = list(THIS)
        heard[3] = ("thisfend", 1.9, 2.2)
        f = frames([(1.0, 1.3, 110, 110, -30), (1.9, 2.2, 150, 150, -30), (2.8, 3.1, 200, 200, -20)])
        cues = pitch.repeat_cues(words(heard), f, TEXT)
        self.assertEqual([(c["take"], c["takes"], c["textTakes"]) for c in cues], [(1, 2, 3), (2, 2, 3)])
        self.assertEqual([c["start"] for c in cues], [1.0, 2.8])

    def test_identical_takes_and_unvoiced_takes_give_nothing(self):
        same = frames([(1.0, 1.3, 120, 120, -30), (1.9, 2.2, 120, 120, -30), (2.8, 3.1, 120, 120, -30)])
        self.assertEqual(pitch.repeat_cues(words(THIS), same, TEXT), [])
        self.assertEqual(pitch.repeat_cues(words(THIS), [], TEXT), [])

    def test_routine_function_words_and_repeated_phrases_are_filtered(self):
        spec_ = [("how", 0, .1), ("can", .1, .2), ("you", .2, .3), ("know", .3, .5), ("the", .6, .7), ("cat", .7, .9),
                 ("how", 1, 1.1), ("can", 1.1, 1.2), ("you", 1.2, 1.3), ("know", 1.3, 1.5), ("the", 1.6, 1.7)]
        f = frames([(0, 1, 100, 100, -40), (1, 1.8, 200, 200, -10)])
        text = "how can you know the cat how can you know the"
        self.assertEqual(pitch.repeat_cues(words(spec_), f, text), [])

    def test_emitter_keeps_only_fixed_numeric_keys(self):
        cue = {"kind": "measured_delivery", "start": 1, "end": 2, "confidence": .7, "recording": 1,
               "semitones": 3.2, "note": "angry", "words": [3, "x"]}
        self.assertEqual(pitch.emitted(cue), {"kind": "measured_delivery", "start": 1, "end": 2,
                                              "confidence": .7, "recording": 1, "semitones": 3.2})
        self.assertIsNone(pitch.emitted({**cue, "semitones": "high"}))
        self.assertIsNone(pitch.emitted({**cue, "kind": "emotion"}))

    def test_voiced_frames_are_validated(self):
        self.assertEqual(pitch.voiced_frames({"duration": 1, "voiced": [[.5, 120, -30]]}), [[.5, 120, -30]])
        self.assertEqual(pitch.voiced_frames({"duration": 1, "voiced": [[.5, 120, -30], [9, 120, -30]]}), [])
        self.assertEqual(pitch.voiced_frames({"duration": 1, "voiced": [[.5, "x", -30]]}), [])


@unittest.skipUnless(shutil.which("swiftc"), "needs swiftc to build the native analyzer")
class RepeatNative(unittest.TestCase):
    """Generated audio through the real Swift analyzer and the real hook command."""

    @classmethod
    def setUpClass(cls):
        cls.build = tempfile.TemporaryDirectory()
        cls.analyzer = Path(cls.build.name) / "pitch-analyze"
        subprocess.run(["swiftc", "-O", str(REPO / "Sources/PitchAnalyze.swift"), "-o", str(cls.analyzer)],
                       check=True, capture_output=True)

    @classmethod
    def tearDownClass(cls):
        cls.build.cleanup()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.flow = self.base / "flow.sqlite"
        with sqlite3.connect(self.flow) as db:
            db.execute("CREATE TABLE History(transcriptEntityId TEXT PRIMARY KEY,timestamp TEXT,app TEXT,"
                       "duration REAL,status TEXT,pastedText TEXT,formattedText TEXT,isArchived INTEGER,audio BLOB)")
        aligner = self.base / "aligner"
        aligner.write_text("#!/usr/bin/python3\nprint(" + repr(json.dumps({"words": words(THIS)})) + ")\n")
        aligner.chmod(0o700)
        self.env = {**os.environ, "PLUGIN_ROOT": str(REPO / "plugin"), "PITCH_FLOW_DB": str(self.flow),
                    "PITCH_STATE_DIR": str(self.base / "state"), "PITCH_ANALYZER": str(self.analyzer),
                    "PITCH_ALIGNER": str(aligner), "PITCH_NEUTRAL_REFERENCE": "", "PITCH_LAUGHER": "",
                    "PITCH_MEANING_READER": "", "PITCH_EFFORT": "", "PITCH_FEEDBACK_DB": str(self.base / "feedback.sqlite")}

    def audio(self, tones):
        rate, data = 16000, array.array("h", [0] * 16000 * 4)
        for start, end, a, b, amp in tones:
            phase = 0.0
            for i in range(int(start * rate), int(end * rate)):
                hz = a + (b - a) * (i / rate - start) / (end - start)
                phase += 2 * math.pi * hz / rate
                data[i] = int(amp * 9000 * sum(math.sin(k * phase) / k for k in range(1, 6)))
        path = self.base / "clip.wav"
        with wave.open(str(path), "wb") as clip:
            clip.setparams((1, 2, rate, 0, "NONE", "not compressed"))
            clip.writeframes(data.tobytes())
        return path.read_bytes()

    def hook(self, tones):
        start = dt.datetime.fromtimestamp(time.time() - 7, dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f +00:00")
        with sqlite3.connect(self.flow) as db:
            db.execute("INSERT INTO History VALUES (?,?,?,?,?,?,?,?,?)",
                       ("rec", start, "com.openai.codex", 4, "formatted", TEXT, TEXT, 0, self.audio(tones)))
        event = {"hook_event_name": "UserPromptSubmit", "session_id": "s", "turn_id": "t", "prompt": TEXT}
        began = time.monotonic()
        run = subprocess.run([sys.executable, str(REPO / "plugin/pitch.py"), "hook"], input=json.dumps(event),
                             capture_output=True, env=self.env, text=True, check=True)
        self.assertLess(time.monotonic() - began, 7.5)
        return json.loads(run.stdout)["hookSpecificOutput"]["additionalContext"] if run.stdout else ""

    def test_changing_delivery_on_fixed_words_is_reported(self):
        context = self.hook([(1.0, 1.3, 110, 110, 1), (1.9, 2.2, 110, 175, 1), (2.8, 3.1, 210, 210, 1)])
        self.assertIn("Pitch rose on “this” (occurrence 2 of 3).", context)
        self.assertIn("Higher pitch on “this” (occurrence 3 of 3) compared with the other repetitions.", context)

    def test_same_delivery_gives_no_repeat_cue(self):
        context = self.hook([(1.0, 1.3, 130, 130, 1), (1.9, 2.2, 130, 130, 1), (2.8, 3.1, 130, 130, 1)])
        self.assertNotIn("occurrence", context)

    def test_flat_silence_gives_no_cue(self):
        self.assertEqual(self.hook([]), "")


if __name__ == "__main__":
    unittest.main()
