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
        self.assertIn("Stress on “kids”.", rendered)
        self.assertNotIn("invented content",rendered)
        self.assertEqual(pitch.context([cue], "Only"), "")

    def test_inferred_focus_reports_verified_flanks_instead_of_the_mismatched_word(self):
        cue = dict(kind="emphasis", start=.4, end=.7, confidence=.8, recording=1,
                   focusWord=2, words=[2, 2], betweenWords=[1, 3])
        rendered = pitch.context([cue], "Go faster now.")
        self.assertIn("Emphasis heard between “Go” and “now” (0.40–0.70 s).", rendered)
        self.assertNotIn("faster", rendered)

    def test_isolated_sound_names_verified_bounds_without_claiming_laughter(self):
        cue = dict(kind="isolated_word", start=21.12, end=21.84, confidence=.8, recording=1,
                   betweenWords=[3, 5])
        text = "Laughing in a sheesh type of manner."
        rendered = pitch.context([cue], text)
        self.assertIn("Drawn-out sound in the passage “a sheesh type” (21.12–21.84 s).", rendered)
        self.assertNotIn("on “sheesh”", rendered)
        self.assertNotIn("Laughter", rendered)
        self.assertEqual(pitch.context([dict(cue, betweenWords=None)], text), "")

    def test_window_laughter_never_promotes_itself_to_a_timed_event(self):
        scores = dict(reliability="short", start=0, end=1.5, final_contour="level",
                      tone_neutral=.9, tone_sad=.03,tone_positive=.04,tone_frustrated=.03,laughter=.70)
        cue, = conversation.windows({"windows":[scores]},1.5)
        self.assertEqual((cue["kind"],cue["windowLaughter"]),("voice_reading",.7))
        cue.update(recording=1, words=[2, 3])
        text = "I said sheesh and kept going."
        rendered = pitch.context([cue], text)
        self.assertIn("Possible laughter somewhere in this window (0.00–1.50 s).", rendered)
        self.assertNotIn("sheesh", rendered)
        event = dict(kind="laughter", start=.2, end=.4, confidence=.8, recording=1, words=[3, 3])
        rendered = pitch.context([cue, event], text)
        self.assertIn("Laughter overlaps “sheesh” (0.20–0.40 s).", rendered)
        self.assertNotIn("somewhere in this window", rendered)
        scores["reliability"] = "too_short"
        self.assertEqual(conversation.windows({"windows":[scores]},1.5),[])

    def test_forced_cuts_are_not_phrase_endings(self):
        base = dict(reliability="ok", final_contour="rise", tone_neutral=.98,
                    tone_positive=.01, tone_sad=0, tone_frustrated=.01)
        spans = [dict(base,start=0,end=7.5),dict(base,start=7.4,end=12)]
        cues = conversation.windows({"windows":spans},12)
        self.assertEqual([c["start"] for c in cues],[7.4])
        self.assertEqual(conversation.windows({"windows":spans,"truncated":True},12),[])

    def test_notes_are_bounded_and_prefer_speaker_confirmation_on_its_take(self):
        cues = [dict(kind="laughter", recording=1, start=i, end=i + .5, words=[1, 1], confidence=.99)
                for i in range(12)]
        cues.append(dict(kind="speaker_confirmed", recording=2, start=0, end=3,
                         scope="recording", speakerIntent="correction", takeWords=[4, 6], confidence=1))
        rendered = pitch.context(cues, "That sounds hilarious. This must ship.", recordings=2)
        self.assertEqual(rendered.count("\n- "), 4)
        self.assertIn("Speaker marked recording 2 as a correction.", rendered)
        self.assertIn("Laughter overlaps “That” (recording 1,", rendered)
        self.assertNotIn("ship", rendered)

    def test_strong_cues_in_one_take_leave_room_for_later_passages(self):
        cues = [dict(kind="emphasis", recording=1, start=i, end=i + .2,
                     focusWord=i + 1, confidence=.95) for i in range(4)]
        cues.append(dict(kind="isolated_word", recording=2, start=.8, end=1.6,
                         words=[5, 5], confidence=.8))
        note = pitch.context(cues, "We really do agree. Sheesh.", recordings=2)
        self.assertEqual(note.count("\n- "), 4)
        self.assertIn("Drawn-out delivery on “Sheesh” (recording 2", note)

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
        self.assertEqual(out, "")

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
                self.assertIn("Speaker marked recording 1 as playful or teasing.",
                              pitch.context([dict(found[0], recording=1)]))
