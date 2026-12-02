import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import library


class ReceiptTests(unittest.TestCase):
    def test_inspection_does_not_claim_a_take_and_shows_the_actual_submit_result(self):
        with tempfile.TemporaryDirectory() as work:
            flow = Path(work) / "flow.db"
            with sqlite3.connect(flow) as db:
                db.execute("CREATE TABLE History (transcriptEntityId, timestamp, app, duration, status,"
                           "pastedText, formattedText, isArchived, audio BLOB)")
                db.execute("INSERT INTO History VALUES ('take','',?,1,'formatted','Hello','Hello',0,NULL)",
                           (library.pitch.APP,))
            with patch.dict(os.environ, {"PITCH_FLOW_DB":str(flow), "PITCH_STATE_DIR":work}), \
                 patch.object(library.pitch, "analyze", return_value=[]):
                self.assertEqual(library.detail("take")["receipt"], "unmatched")
                with library.pitch.state_connection() as state:
                    state.execute("INSERT INTO claims VALUES (?, 'turn')", (library.pitch.digest("take"),))
                    state.execute("INSERT INTO turns VALUES ('turn','hash','')")
                self.assertEqual(library.detail("take")["receipt"], "without_notes")
                with library.pitch.state_connection() as state:
                    state.execute("UPDATE turns SET context='delivered notes' WHERE turn='turn'")
                self.assertEqual(library.detail("take")["receipt"], "with_notes")
