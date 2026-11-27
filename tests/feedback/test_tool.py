"""Synthetic tests for feedback/tool.py. Uses a temp database only; the user's DB is never opened."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "feedback"))
import tool  # noqa: E402

REAL_DB = Path.home() / "Library/Application Support/Pitch/feedback.sqlite"


class FeedbackTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "feedback.sqlite"
        self.real_before = REAL_DB.stat().st_mtime_ns if REAL_DB.exists() else None

    def tearDown(self):
        real_after = REAL_DB.stat().st_mtime_ns if REAL_DB.exists() else None
        self.assertEqual(self.real_before, real_after, "user feedback DB was touched")
        self.tmp.cleanup()

    def cli(self, *args, ok=True):
        env = dict(os.environ, PITCH_FEEDBACK_DB=str(self.db), PYTHONDONTWRITEBYTECODE="1")
        run = subprocess.run([sys.executable, str(ROOT / "feedback/tool.py"), *args],
                             capture_output=True, text=True, env=env)
        self.assertEqual(run.returncode == 0, ok, run.stderr)
        return json.loads(run.stdout) if ok else run.stderr

    def test_empty_recording_has_no_labels(self):
        self.assertEqual(self.cli("get", "rec-1"), {"recording_id": "rec-1", "labels": []})

    def test_set_is_idempotent_and_edit_replaces(self):
        self.cli("set", "rec-1", "playful")
        self.cli("set", "rec-1", "playful")
        out = self.cli("set", "rec-1", "correction")
        self.assertEqual(out["labels"], [{"recording_id": "rec-1", "scope": "recording",
                                          "intent": "correction", "source": "speaker_confirmed"}])

    def test_event_span_is_bounded_and_rounded(self):
        out = self.cli("set", "rec-1", "instruction", "--kind", "emphasis", "--start", "1.204", "--end", "1.8")
        self.assertEqual(out["labels"][0]["start"], 1.2)
        self.cli("set", "rec-1", "question", "--kind", "emphasis", "--start", "1.2", "--end", "1.80")
        self.assertEqual(len(self.cli("get", "rec-1")["labels"]), 1)
        self.cli("set", "rec-1", "x", "--kind", "emphasis", ok=False)
        self.cli("set", "rec-1", "playful", "--kind", "emphasis", "--start", "2", "--end", "1", ok=False)
        self.cli("set", "rec-1", "playful", "--kind", "made_up", "--start", "0", "--end", "1", ok=False)
        self.cli("set", "rec-1", "playful", "--kind", "pause", "--start", "0", "--end", "9999", ok=False)

    def test_rejects_free_text_and_bad_ids(self):
        self.cli("set", "rec-1", "I was joking about the deploy", ok=False)
        self.cli("get", "../../etc/passwd", ok=False)
        self.cli("get", "x" * 129, ok=False)

    def test_clear_removes_only_that_target(self):
        self.cli("set", "rec-1", "playful")
        self.cli("set", "rec-1", "instruction", "--kind", "shout", "--start", "0.5", "--end", "0.9")
        out = self.cli("clear", "rec-1")
        self.assertEqual([l["scope"] for l in out["labels"]], ["event"])
        self.cli("clear", "rec-1")  # clearing twice is safe

    def test_labels_never_cross_recordings(self):
        self.cli("set", "rec-1", "playful", "--kind", "laughter", "--start", "2", "--end", "3")
        cue = {"kind": "laughter", "start": 2.0, "end": 3.0, "confidence": 0.9}
        self.assertEqual(tool.annotate("rec-1", [cue], self.db)["cues"][0]["confirmed"], "playful")
        other = tool.annotate("rec-2", [cue], self.db)
        self.assertIsNone(other["cues"][0]["confirmed"])
        self.assertIsNone(other["recording"])
        self.assertEqual(tool.context_line("rec-2", path=self.db), "")
        shifted = dict(cue, start=2.5)
        self.assertIsNone(tool.annotate("rec-1", [shifted], self.db)["cues"][0]["confirmed"])

    def test_context_line_is_fixed_vocabulary(self):
        self.cli("set", "rec-1", "playful")
        self.cli("set", "rec-1", "instruction", "--kind", "emphasis", "--start", "1.2", "--end", "1.8")
        self.assertEqual(tool.context_line("rec-1", 2, self.db),
                         "speaker_confirmed take=2 recording=playful; emphasis 1.20-1.80=instruction")

    def test_eval_export_excludes_unsure_by_default(self):
        self.cli("set", "rec-1", "appreciation")
        self.cli("set", "rec-2", "unsure")
        self.assertEqual([l["recording_id"] for l in self.cli("eval")], ["rec-1"])
        self.assertEqual(len(self.cli("eval", "--include-unsure")), 2)

    def test_db_is_private(self):
        self.cli("get", "rec-1")
        self.assertEqual(self.db.stat().st_mode & 0o777, 0o600)


if __name__ == "__main__":
    unittest.main()
