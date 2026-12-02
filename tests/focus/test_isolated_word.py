import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "plugin"))
from isolated_word import located


class IsolatedWordTests(unittest.TestCase):
    def setUp(self):
        self.text = "We were saying wow over the phone"
        self.words = [{"word": word, "start": start, "end": end}
                      for word, start, end in zip(self.text.split(),
                          (0, .3, .6, 2, 4, 4.3, 4.6), (.2, .5, .8, 2.8, 4.2, 4.5, 4.8))]
        self.frames = [[2 + i * .02, 140, -16] for i in range(40)]

    def test_exact_or_flanked_without_identifying_emotion(self):
        cue, = located(self.words, self.frames, self.text)
        self.assertEqual((cue["kind"], cue["words"]), ("isolated_word", [4, 4]))
        self.words[3]["word"] = "ow"
        cue, = located(self.words, self.frames, self.text)
        self.assertNotIn("words", cue)
        self.assertEqual(cue["betweenWords"], [3, 5])

    def test_silence_ongoing_voicing_and_ambiguous_transcript_abstain(self):
        self.assertFalse(located(self.words, [], self.text))
        self.assertFalse(located(self.words, self.frames[:18], self.text))
        self.assertFalse(located(self.words, self.frames[-18:], self.text))
        self.assertFalse(located(self.words, self.frames[:11] + self.frames[-11:], self.text))
        continuing = [[1.50 + i * .02, 140, -16] for i in range(25)] + self.frames
        self.assertFalse(located(self.words, continuing, self.text))
        self.assertFalse(located(self.words, self.frames, self.text + " " + self.text))
        self.words[3]["start"] = 1.0
        self.assertFalse(located(self.words, self.frames, self.text))
