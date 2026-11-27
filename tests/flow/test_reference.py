from pathlib import Path
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "plugin"))
import personal_reference as reference


class CalibrationBinding(unittest.TestCase):
    def test_only_uses_automatic_reference_on_the_corresponding_microphone(self):
        with tempfile.TemporaryDirectory() as work, sqlite3.connect(":memory:") as db:
            root = Path(work)
            db.execute("CREATE TABLE History (transcriptEntityId, micDevice)")
            db.executemany("INSERT INTO History VALUES (?,?)", [("a","Built-in"), ("b","USB"), ("c",None)])
            (root / "normal.wav").touch()
            (root / "normal.json").write_text(json.dumps({"microphoneHash": reference.microphone_hash("Built-in")}))
            with patch.object(reference, "CALIBRATION", root), patch.dict(os.environ, {}, clear=True):
                self.assertEqual(reference.reference_for(db, "a"), str(root / "normal.wav"))
                self.assertEqual(reference.reference_for(db, "b"), "")
                self.assertEqual(reference.reference_for(db, "c"), "")
                self.assertEqual(reference.reference_for(db, "absent"), "")
