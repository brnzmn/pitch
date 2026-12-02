"""Contrastive word focus: synthetic unit checks (run: python3 -m unittest tests/focus/test_focus.py)."""
import importlib.util
from pathlib import Path
import sys
import unittest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "plugin"))
spec = importlib.util.spec_from_file_location("focus", REPO / "plugin/focus.py")
focus = importlib.util.module_from_spec(spec)
spec.loader.exec_module(focus)


def utterance(spec_, gap=.08):
    """spec_: [(word, duration, hz, db, pause_before or None)] -> (words, 20 ms frames)."""
    words, frames, t = [], [], .3
    for word, dur, hz, db, pause in spec_:
        t += gap if pause is None else pause
        words.append({"word": word, "start": round(t, 2), "end": round(t + dur, 2)})
        k = t + .01
        while k < t + dur - .005:
            frames.append([round(k, 2), hz, db])
            k += .02
        t += dur
    return words, frames


def flat(text, hz=120, db=-28):
    """Neutral read: gentle declination, even level, ordinary durations."""
    toks = text.rstrip(".").split()
    return [(w, .07 + .05 * focus.syllables(w), hz - 2 * i, db, None) for i, w in enumerate(toks)]


def stress(row, k, semis=6, db=6, stretch=1.6, pause=.28):
    w, dur, hz, level, _ = row[k]
    row[k] = (w, dur * stretch, hz * 2 ** (semis / 12), level + db, pause)
    return row


BLUE = "I wanted the blue one and not the other one."


class FocusTest(unittest.TestCase):
    def cues(self, row, text):
        words, frames = utterance(row)
        return focus.focus_cues(words, frames, text)

    def test_contrastive_pair_same_sentence(self):
        blue = self.cues(stress(flat(BLUE), 3), BLUE)
        one = self.cues(stress(flat(BLUE), 4), BLUE)
        self.assertEqual([c["focusWord"] for c in blue], [4])
        self.assertEqual([c["focusWord"] for c in one], [5])
        cue = blue[0]
        self.assertEqual(cue["kind"], "emphasis")
        self.assertEqual(cue["words"], [4, 4])
        self.assertTrue(0.6 <= cue["confidence"] <= .85)
        self.assertGreater(cue["semitones"], 3)
        self.assertLess(cue["start"], cue["end"])

    def test_neutral_read_is_silent(self):
        self.assertEqual(self.cues(flat(BLUE), BLUE), [])

    def test_weak_prominence_is_silent(self):
        self.assertEqual(self.cues(stress(flat(BLUE), 3, semis=1.5, db=1.5, stretch=1.15, pause=.12), BLUE), [])

    def test_hesitation_without_pitch_or_level_is_silent(self):
        # Lengthening plus a pause before the word reads as hesitation, not focus.
        self.assertEqual(self.cues(stress(flat(BLUE), 3, semis=0, db=0, stretch=2.2, pause=.5), BLUE), [])

    def test_two_equal_rivals_are_silent(self):
        row = stress(stress(flat(BLUE), 3), 8)
        self.assertEqual(self.cues(row, BLUE), [])

    RESET = "So we looked at the numbers from last week today. Signups went up a little after the launch."

    def reset_row(self):
        # A new sentence restarts high and loud with no pause, then declines again.
        row = flat(self.RESET.replace(".", ""), hz=130)
        start = 10
        for k in range(start, len(row)):
            w, dur, _, db, _ = row[k]
            first = k == start
            row[k] = (w, dur * (2.3 if first else 1), 150 * (2 ** (5 / 12) if first else 1) - 3 * (k - start),
                      db + (5 if first else 0), None)
        return row

    def test_sentence_reset_is_not_focus(self):
        self.assertEqual(self.cues(self.reset_row(), self.RESET), [])

    def test_sentence_reset_needs_the_clause_break(self):
        # Guard against a vacuous pass: without the period the same audio does fire.
        unpunctuated = self.RESET.replace(".", "")
        self.assertEqual([c["focusWord"] for c in self.cues(self.reset_row(), unpunctuated)], [11])

    def test_asr_word_not_in_text_is_dropped(self):
        row = stress(flat(BLUE), 3)
        words, frames = utterance(row)
        words.insert(0, {"word": "extra", "start": .0, "end": .05})
        words[4]["word"] = "glue"  # recognizer word nowhere in the submitted text, at a non-anchored spot
        text = "Blue one and not the other one."
        self.assertEqual(focus.focus_cues(words, frames, text), [])

    def test_one_word_asr_slip_with_both_anchors_maps(self):
        text = "I never said you could skip this entire lesson today."
        row = stress(flat(text), 5)
        words, frames = utterance(row)
        words[5]["word"] = "skap"
        cue, = focus.focus_cues(words, frames, text)
        self.assertEqual(cue["focusWord"], 6)
        self.assertEqual(cue["betweenWords"], [5, 7])

    def test_long_dictation_is_capped(self):
        # Every phrase has a clear local winner; only the cap may limit output.
        colours = ["blue", "red", "green", "black", "white", "grey"]
        objects = ["one", "cup", "chair", "shirt", "box", "pen"]
        sentences = [f"I wanted the {c} {o} and not the other {o}" for c, o in zip(colours, objects)]
        text = ", ".join(sentences) + "."
        row = []
        for sentence in sentences:
            part = stress(flat(sentence), 3)
            part[0] = part[0][:4] + (.7,)  # a breath between phrases
            row += part
        words, frames = utterance(row)
        cues = focus.focus_cues(words, frames, text)
        visible = text.replace(",", "").replace(".", "").split()
        self.assertEqual(len(cues), min(focus.MAX_CUES, len(words) // focus.WORDS_PER_CUE))
        self.assertTrue(all(visible[c["focusWord"] - 1] in colours for c in cues))
        # Uncapped, each phrase would have produced its own cue.
        single = [focus.focus_cues(*utterance(stress(flat(s), 3)), s) for s in sentences]
        self.assertTrue(all(len(c) == 1 for c in single))

    def test_bad_inputs(self):
        words, frames = utterance(stress(flat(BLUE), 3))
        self.assertEqual(focus.focus_cues(words[:2], frames, BLUE), [])
        self.assertEqual(focus.focus_cues(words, [], BLUE), [])
        self.assertEqual(focus.focus_cues(words, frames, ""), [])
        broken = [dict(w) for w in words]
        broken[2]["start"] = broken[2]["end"]
        self.assertEqual(focus.focus_cues(broken, frames, BLUE), [])
        two = [dict(w) for w in words]
        two[1]["word"] = "wanted it"
        self.assertEqual(focus.focus_cues(two, frames, BLUE), [])

    def test_octave_jump_alone_cannot_emit(self):
        row = flat(BLUE)
        w, dur, hz, db, _ = row[3]
        row[3] = (w, dur, hz * 2, db, None)  # tracker doubling only
        self.assertEqual(self.cues(row, BLUE), [])

    def test_passes_pitch_emitted_filter(self):
        import pitch
        cue = dict(self.cues(stress(flat(BLUE), 3), BLUE)[0], recording=1)
        out = pitch.emitted(cue)
        self.assertIsNotNone(out)
        self.assertEqual(out["words"], [4, 4])


if __name__ == "__main__":
    unittest.main()
