import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "plugin")]
import pitch
from visible_context import render


class ManualCopyTests(unittest.TestCase):
    def test_selected_measurements_survive_without_an_automatic_note(self):
        cues = [dict(kind="shout", start=.08, end=2.78, confidence=.88, recording=1),
                dict(kind="voice_reading", start=.03, end=2.89, confidence=1.0, recording=1,
                     deliveryTone="frustrated", phraseEnding="fall"),
                dict(kind="voice_reading", start=4.81, end=7.15, confidence=0, recording=1,
                     deliveryTone="uncertain", phraseEnding="fall"),
                dict(kind="voice_reading", start=8.39, end=11.05, confidence=.85, recording=1,
                     deliveryTone="frustrated", phraseEnding="rise")]
        text = "This is the selected take."
        self.assertEqual(pitch.context(cues, text), "")
        copied = render(text, cues)
        self.assertEqual(copied.count("\n- "), 4)
        self.assertIn("Possible raised vocal effort (0.08–2.78 s)", copied)
        self.assertIn("The model estimates a frustrated tone", copied)
        self.assertIn("Pitch fell at the end (4.81–7.15 s)", copied)
        self.assertIn("Pitch rose at the end (8.39–11.05 s)", copied)

    def test_confirmation_suppresses_overlapping_model_interpretation_only(self):
        cues = [dict(kind="speaker_confirmed", recording=1, start=0, end=2, confidence=1,
                     scope="event", speakerIntent="playful"),
                dict(kind="voice_reading", recording=1, start=.2, end=1.9, confidence=.9,
                     deliveryTone="frustrated", phraseEnding="fall", ironyScore=.75),
                dict(kind="voice_reading", recording=1, start=3.0, end=5.0, confidence=.9,
                     deliveryTone="sad")]
        copied = render("First. Then something else.", cues)
        self.assertIn("Speaker marked this passage as playful or teasing", copied)
        self.assertIn("Pitch fell", copied)
        self.assertIn("estimates a sad tone", copied)
        self.assertNotIn("frustrated", copied)
        self.assertNotIn("irony", copied)

    def test_keep_word_anchor_and_reject_other_recordings_or_empty_evidence(self):
        cue = dict(kind="emphasis", recording=1, start=1.0, end=1.2, confidence=.9, focusWord=2)
        self.assertIn('Stress on “chosen”', render("The chosen transcript", [cue]))
        self.assertEqual(render("The chosen transcript", [dict(cue, recording=2)]), "")
        self.assertEqual(render("No measurements", []), "")

    def test_phrase_window_uses_word_positions_for_long_valid_passages_only(self):
        text = "one two three four five six seven eight nine ten eleven twelve"
        cue = dict(kind="voice_reading", recording=1, start=1.0, end=3.0,
                   confidence=.9, deliveryTone="frustrated")
        self.assertIn("window overlaps words 2–11", render(text, [dict(cue, words=[2, 11])]))
        self.assertIn("window overlaps “two three”", render(text, [dict(cue, words=[2, 3])]))
        for bounds in ([11, 2], [2, 13], [0, 3], [True, 3], ["two", 3]):
            with self.subTest(bounds=bounds):
                self.assertNotIn("window overlaps", render(text, [dict(cue, words=bounds)]))


if __name__ == "__main__":
    unittest.main()
