import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from passages import interpret, matched_timings


TEXT = "What the fuck are you doing man? I'm so fucking sad because you did this. I was so fucking happy"


class PassageTests(unittest.TestCase):
    def test_explicit_sadness_and_remembered_happiness_survive_frustrated_delivery(self):
        text = "I'm so fucking sad because you did this. I was so fucking happy"
        cues = [dict(kind="voice_reading", words=[1, 8], deliveryTone="frustrated", recording=1),
                dict(kind="voice_reading", words=[9, 13], deliveryTone="frustrated", recording=1)]
        sadness, happiness = interpret(text, cues)
        self.assertEqual(sadness["style"], "sadness")
        self.assertIn("what the other person did", sadness["reading"])
        self.assertIn("model estimates frustrated", sadness["basis"])
        self.assertEqual(happiness["title"], "Remembered happiness")
        self.assertIn("before this", happiness["reading"])
        self.assertIn("how happy you were", happiness["reading"])

    def test_no_interpolated_time_without_measured_boundaries(self):
        passages = interpret(TEXT, [dict(kind="voice_reading", start=.13, end=2.35,
                                        words=[1, 7], deliveryTone="frustrated")])
        self.assertEqual(len(passages), 3)
        self.assertTrue(all("start" not in p and "end" not in p for p in passages))
        self.assertTrue(all(p["quote"] in TEXT for p in passages))

    def test_exact_recording_with_recognizer_spelling_disagreements(self):
        # Actual CTC recognizer word spellings and times from the reported take.
        words = ["what", "a", "fock", "are", "you", "doing", "man", "i'm", "so", "focking",
                 "sad", "because", "you", "did", "this", "i", "was", "so", "focking", "happy"]
        intervals = [(.82,.94),(1.04,1.06),(1.14,1.32),(1.36,1.44),(1.48,1.54),(1.6,1.82),
                     (1.9,2.12),(5.26,5.42),(5.5,5.56),(5.86,6.26),(6.42,6.66),(7.24,7.54),
                     (7.64,7.74),(7.82,7.96),(8.06,8.3),(10,10.02),(10.1,10.2),(10.28,10.34),
                     (10.54,10.94),(11.04,11.32)]
        raw = [dict(word=w, start=s, end=e) for w, (s,e) in zip(words, intervals)]
        timings = matched_timings(TEXT, raw)
        self.assertFalse(any(t["index"] in [2,3,10,19] for t in timings))
        passages = interpret(TEXT, [], timings)
        self.assertEqual([(p["start"],p["end"]) for p in passages],
                         [(.82,2.12),(5.26,8.3),(10,11.32)])

    def test_explicit_index_contract_and_bad_or_missing_boundaries(self):
        text = "I am happy."
        timings = [dict(index=1,start=1,end=1.1), dict(index=3,start=1.6,end=1.8)]
        self.assertEqual(interpret(text, [], timings)[0]["start"], 1)
        for bad in (float("nan"),float("inf"),-1,True):
            with self.subTest(bad=bad):
                timings[0]["start"] = bad
                self.assertNotIn("start", interpret(text, [], timings)[0])

    def test_negation_quotation_hypothetical_and_tense(self):
        for text in ["I'm not happy.", "I don't feel happy.", "I was never happy."]:
            with self.subTest(text=text):
                p = interpret(text, [])[0]
                self.assertEqual(p["style"], "neutral")
                self.assertIn("Denied", p["title"])
        for text in ['She said "I am happy".', "I wish I was happy.", "If I am happy, will you leave?"]:
            with self.subTest(text=text):
                p = interpret(text, [])[0]
                self.assertEqual(p["style"], "neutral")
                self.assertIn("context", p["title"])
        p = interpret("I'm happy but now I'm sad.", [])
        self.assertEqual([x["style"] for x in p], ["joy", "sadness"])

    def test_profanity_has_different_interpretations_and_can_abstain(self):
        examples = [("Fuck bro, that's great.", "joy"), ("You fucking shit, are you retarded?", "frustration"),
                    ("I want to fuck that person.", "desire"), ("Fuck.", "neutral")]
        for text, expected in examples:
            with self.subTest(text=text):
                self.assertEqual(interpret(text, [])[0]["style"], expected)

    def test_personal_confirmation_overrides_model_reading_for_its_passage(self):
        cues = [dict(kind="speaker_confirmed", scope="event", speakerIntent="playful", words=[1,7]),
                dict(kind="voice_reading", deliveryTone="frustrated", words=[1,7])]
        first, second, third = interpret(TEXT, cues)
        self.assertEqual(first["style"], "playful")
        self.assertIn("You marked part of this passage", first["reading"])
        self.assertNotIn("model estimates frustrated", first["basis"])
        self.assertEqual(second["style"], "sadness")
        self.assertEqual(third["title"], "Remembered happiness")

    def test_unrelated_take_and_unanchored_voice_tones_do_not_spread(self):
        for cue in [dict(kind="voice_reading",deliveryTone="sad"),
                    dict(kind="voice_reading",deliveryTone="sad",words=[1,3],recording=2)]:
            self.assertNotIn("Audio", interpret("It is Tuesday.", [cue])[0]["basis"])

    def test_audio_reading_requires_a_broad_reliable_span(self):
        cue = dict(kind="voice_reading", deliveryTone="sad", confidence=.8, words=[1,4])
        p = interpret("The release is ready.", [cue])[0]
        self.assertEqual(p["source"], "audio")
        self.assertEqual(p["title"], "Possible sadness in the voice")
        for update in (dict(words=[2,2]),dict(confidence=.2)):
            with self.subTest(update=update):
                self.assertEqual(interpret("The release is ready.", [dict(cue,**update)])[0]["source"], "open")
        laugh = dict(kind="laughter", confidence=.9, words=[2,2],start=.5,end=.7)
        p = interpret("The release is ready.", [laugh])[0]
        self.assertEqual(p["source"], "open")
        self.assertIn("0.50–0.70 s", p["basis"])
        self.assertEqual(len(interpret("The release is ready.",[laugh])), 1)

    def test_quoted_and_conditional_desire_and_positive_question(self):
        for text in ['He said "I want to fuck that person."',
                     "If I want to fuck that person, I will say so.",
                     "How the fuck did you do that so well?"]:
            with self.subTest(text=text):
                self.assertEqual(interpret(text, [])[0]["source"], "open")
        first, second = interpret('She said "I am happy." I am sad.', [])
        self.assertEqual(first["style"], "neutral")
        self.assertEqual(second["style"], "sadness")
        self.assertEqual(second["source"], "words")

    def test_phrasal_profanity_does_not_assert_sexual_desire(self):
        for text in ["I want to fuck up that process.", "I want to fuck around.",
                     "I want to fuck off.", "I want to fuck them over.",
                     "I want to fuck with that process.", "I want to fuck that process up."]:
            with self.subTest(text=text):
                item = interpret(text, [])[0]
                self.assertEqual(item["source"], "open")
                self.assertNotEqual(item["style"], "desire")
        self.assertEqual(interpret("I want to fuck that person.", [])[0]["style"], "desire")

    def test_questions_and_subordinate_mentions_do_not_assert_a_current_feeling(self):
        for text in ["Do you think I’m happy?", "You think I'm happy.",
                     "I wonder whether I'm happy.", "When I am happy, I sing.",
                     "If I am happy but I am sad and I am angry, what happens?"]:
            with self.subTest(text=text):
                items = interpret(text, [])
                self.assertTrue(all(item["style"] == "neutral" for item in items))
                self.assertTrue(all(item["title"] == "Feeling mentioned in context" for item in items))
        self.assertEqual(interpret("I'm happy.", [])[0]["style"], "joy")

    def test_reported_context_survives_clause_and_sentence_boundaries(self):
        for text in ['He said "I am happy but I am sad and I am angry."',
                     'He said “I am happy but I am sad and I am angry.”',
                     'He said "I am happy. I am sad. I am angry."',
                     'He said I am happy but I am sad and I am angry.']:
            with self.subTest(text=text):
                items = interpret(text, [])
                self.assertTrue(all(item["style"] == "neutral" for item in items))
                self.assertTrue(all(item["title"] == "Feeling mentioned in context" for item in items))
                self.assertTrue(all(item["quote"] in text for item in items))
        items = interpret('He said "I am happy but I am sad." I am angry.', [])
        self.assertEqual(items[-1]["style"], "frustration")
        self.assertEqual(items[-1]["source"], "words")

    def test_speaker_confirmed_unsure_overrides_model_tone(self):
        text = "The release is ready."
        cue = dict(kind="voice_reading", deliveryTone="sad", confidence=.8, words=[1,4])
        for scope in ("event", "recording"):
            with self.subTest(scope=scope):
                confirmation = dict(kind="speaker_confirmed", scope=scope,
                                    speakerIntent="unsure", words=[1,4])
                item = interpret(text, [cue, confirmation])[0]
                self.assertEqual(item["source"], "confirmed")
                self.assertEqual(item["style"], "uncertainty")
                self.assertIn("uncertain", item["reading"])
                self.assertNotIn("model estimates", item["basis"])

    def test_flanking_anchors_honor_corrections_with_missing_boundary_timing(self):
        text = "You are a fucking idiot. I am sad."
        base = dict(kind="speaker_confirmed",scope="event",speakerIntent="playful")
        for anchors in (dict(betweenWords=[3,5]), dict(afterWord=3,beforeWord=5),
                        dict(afterWord=3), dict(beforeWord=4)):
            with self.subTest(anchors=anchors):
                items = interpret(text, [dict(base, **anchors)])
                self.assertEqual(items[0]["source"], "confirmed")
                self.assertEqual(items[0]["style"], "playful")
                self.assertNotIn("hostile",items[0]["reading"])
                self.assertEqual(items[1]["style"], "sadness")
        for anchors in (dict(betweenWords=[4,7]),dict(afterWord=4,beforeWord=7),
                        dict(afterWord=5),dict(beforeWord=6),dict(words=[4,7])):
            with self.subTest(anchors=anchors):
                items = interpret(text, [dict(base, **anchors)])
                self.assertTrue(all(item["source"] != "confirmed" for item in items))

    def test_desire_questions_and_hypotheticals_abstain_from_explicit_intention(self):
        for text in ("Do I want to fuck him? No.", "Do you think I want to fuck him?",
                     "If I want to fuck him, I will say so.", "I wonder whether I want to fuck him.",
                     "When I want to fuck him, I'll ask."):
            with self.subTest(text=text):
                items = interpret(text, [])
                self.assertTrue(all(item["style"] != "desire" for item in items))
        for text in ("I want to fuck that person.", "I would like to fuck that person.",
                     "I want to fuck that person because she said yes."):
            with self.subTest(text=text):
                self.assertEqual(interpret(text, [])[0]["style"], "desire")

    def test_comma_and_semicolon_preserve_independent_contrasting_feelings(self):
        for text in ("I was happy, now I am sad", "I was happy; I am sad", "I was happy,I am sad"):
            with self.subTest(text=text):
                items = interpret(text, [])
                self.assertEqual([item["style"] for item in items],["joy","sadness"])
                self.assertTrue(all(item["quote"] in text for item in items))
        for text in ('He said "I was happy, now I am sad."',
                     "If I was happy, now I am sad."):
            with self.subTest(text=text):
                self.assertTrue(all(item["style"] == "neutral" for item in interpret(text, [])))

    def test_reporting_after_a_self_report_does_not_change_its_attribution(self):
        for text in ("I am glad you said yes.", 'I am glad you said "yes".',
                     "I am happy you told me."):
            with self.subTest(text=text):
                item = interpret(text, [])[0]
                self.assertEqual(item["style"], "joy")
                self.assertEqual(item["source"], "words")
        self.assertEqual(interpret("You said I am happy.", [])[0]["style"],"neutral")

    def test_timed_brief_laugh_does_not_cover_a_whole_drawn_out_word(self):
        timings = [dict(index=1,word="Sheesh",start=0,end=2)]
        cue = dict(kind="laughter",words=[1,1],start=.5,end=.7,confidence=.9)
        item = interpret("Sheesh",[cue],timings)[0]
        self.assertEqual(item["source"],"open")
        self.assertEqual(item["style"],"neutral")
        self.assertIn("0.50–0.70 s",item["basis"])
        cue.update(start=.1,end=1.8)
        self.assertEqual(interpret("Sheesh",[cue],timings)[0]["style"],"playful")

    def test_recognizer_abstains_on_lone_unrelated_shared_word(self):
        raw = [dict(word="unrelated",start=1,end=1.1),dict(word="happy",start=2,end=2.2)]
        self.assertEqual(matched_timings("I was happy yesterday", raw), [])

    def test_invalid_or_reordered_recognizer_times_abstain(self):
        self.assertEqual(matched_timings("first second", [dict(word="first",start=2,end=1)]), [])
        self.assertEqual(matched_timings("second first", [dict(word="first",start=1,end=2),
                                                          dict(word="second",start=3,end=4)]), [])
        for value in (None,7,{},[]):
            with self.subTest(value=value):
                self.assertEqual(matched_timings("first", [dict(word=value,start=1,end=2)]), [])
        self.assertEqual(interpret("", []), [])


if __name__ == "__main__":
    unittest.main()
