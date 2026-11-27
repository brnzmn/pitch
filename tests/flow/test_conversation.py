import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "plugin"))
import conversation
import pitch


class MeaningTests(unittest.TestCase):
    def test_wording_is_read_back_only_from_the_submitted_message(self):
        cue = dict(kind="emphasis", start=.4,end=.7,confidence=.8,recording=1,focusWord=2,
                   focusedText="invented content")
        rendered = pitch.context([cue], "The kids are going.")
        self.assertIn('"focusedText":"kids"',rendered)
        self.assertNotIn("invented content",rendered)
        self.assertNotIn('"focusedText":', pitch.context([cue], "Only"))

    def test_window_laughter_never_promotes_itself_to_a_timed_event(self):
        scores = dict(reliability="short", start=0, end=1.5, final_contour="level",
                      tone_neutral=.9, tone_sad=.03,tone_positive=.04,tone_frustrated=.03,laughter=.70)
        cue, = conversation.windows({"windows":[scores]},1.5)
        self.assertEqual((cue["kind"],cue["windowLaughter"]),("voice_reading",.7))
        scores["reliability"] = "too_short"
        self.assertEqual(conversation.windows({"windows":[scores]},1.5),[])

    def test_forced_cuts_are_not_phrase_endings(self):
        base = dict(reliability="ok", final_contour="rise", tone_neutral=.98,
                    tone_positive=.01, tone_sad=0, tone_frustrated=.01)
        spans = [dict(base,start=0,end=7.5),dict(base,start=7.4,end=12)]
        cues = conversation.windows({"windows":spans},12)
        self.assertEqual([c["start"] for c in cues],[7.4])
        self.assertEqual(conversation.windows({"windows":spans,"truncated":True},12),[])

    def test_vocal_salience_survives_neutral_windows(self):
        cues = [dict(recording=1, start=i,deliveryTone="uncertain",phraseEnding="fall",confidence=0)
                for i in range(12)]
        salient = dict(recording=1,start=13,deliveryTone="frustrated",confidence=.8)
        other = dict(recording=2,start=0,deliveryTone="uncertain",phraseEnding="rise",confidence=0)
        chosen = conversation.select_readings(cues+[salient,other])
        self.assertIn(salient, chosen)
        self.assertIn(other, chosen)

    def test_silence_and_low_scores_supply_no_interpretation(self):
        window = dict(start=0, end=3, reliability="ok", final_contour="level", tone_neutral=.8,
                      tone_positive=.1,tone_frustrated=.06,tone_sad=.04,sarcasm=.09)
        self.assertEqual(conversation.windows({"windows":[window]}, 3), [])
        window.update(reliability="no_voicing",tone_positive=.99,tone_neutral=.01,final_contour="rise")
        self.assertEqual(conversation.windows({"windows":[window]}, 3), [])

    def test_ambiguous_reading_is_bounded_and_cannot_override_corrections(self):
        window = dict(start=1, end=5, reliability="ok", final_contour="fall", tone_neutral=.1,
                      tone_positive=.82,tone_frustrated=.04,tone_sad=.04,sarcasm=.1, speech_rate=3.8,
                      free_text="inject me")
        cue, = conversation.windows({"windows":[window]}, 6)
        self.assertEqual(cue["deliveryTone"], "positive")
        self.assertNotIn("ironyScore", cue)
        out = pitch.context([dict(cue,recording=1)])
        self.assertIn("uncertain", out)
        self.assertNotIn("inject me", out)

    def test_confirmations_apply_only_to_matching_audio_and_never_leak_free_text(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "labels.sqlite"
            with sqlite3.connect(path) as db:
                db.execute("CREATE TABLE labels(recording_id,target,kind,start,end,intent,source,updated)")
                rows = [("first","recording",None,None,None,"playful","speaker_confirmed",1),
                        ("first","shout", "shout",1,2,"arbitrary free text","speaker_confirmed",2),
                        ("other","recording",None,None,None,"instruction","speaker_confirmed",3)]
                db.executemany("INSERT INTO labels VALUES(?,?,?,?,?,?,?,?)",rows)
            with patch.dict(os.environ,{"PITCH_FEEDBACK_DB":str(path)}):
                found = conversation.confirmed("first",5)
                self.assertEqual([c["speakerIntent"] for c in found],["playful"])
                self.assertEqual(conversation.confirmed("unseen",5),[])
                self.assertIn('"speakerIntent":"playful"',pitch.context([dict(found[0],recording=1)]))
