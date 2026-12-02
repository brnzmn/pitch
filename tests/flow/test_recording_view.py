import io
import json
import os
from pathlib import Path
import sqlite3
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import library
import recording_view
from visible_context import render


def wav_bytes():
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setparams((2, 2, 10, 0, "NONE", "not compressed"))
        wav.writeframes(struct.pack("<8h", 0, 0, 0, -8192, 16384, 0, 0, -32768))
    return buf.getvalue()


class RecordingViewTests(unittest.TestCase):
    def test_waveform_uses_the_loudest_channel_in_each_time_bin(self):
        self.assertEqual(recording_view.envelope(wav_bytes(), 2), {"duration": .4, "peaks": [.25, 1]})
        self.assertIsNone(recording_view.envelope(wav_bytes()[:-3]))
        self.assertIsNone(recording_view.envelope(b"garbled"))
        bad_chunk = b"RIFF" + struct.pack("<I", 36) + b"WAVEJUNK" + struct.pack("<I", 100) + b"0" * 24
        self.assertIsNone(recording_view.envelope(bad_chunk))

    def test_same_wav_and_transcript_reuse_the_measured_words(self):
        with sqlite3.connect(":memory:") as state, tempfile.TemporaryDirectory() as work:
            exe = Path(work) / "aligner"
            exe.touch()
            data = {"words": [{"word": "glad", "start": .1, "end": .2}]}
            with patch.dict(os.environ, {"PITCH_ALIGNER": str(exe)}), \
                 patch.object(recording_view.subprocess, "run") as align:
                align.return_value.stdout = json.dumps(data).encode()
                times = recording_view.word_timings(state, wav_bytes(), "Glad!", .4)
                self.assertEqual(times, [{"index": 1, "start": .1, "end": .2}])
                self.assertEqual(recording_view.word_timings(state, wav_bytes(), "Glad!", .4), times)
                self.assertEqual(recording_view.word_timings(state, wav_bytes(), "Changed.", .4), [])
                self.assertEqual(align.call_count, 2)
                self.assertEqual(recording_view.word_timings(state, wav_bytes(), "GLAD", .4, data["words"]), times)
                self.assertEqual(align.call_count, 2)

    def test_manual_prompt_keeps_meaning_and_a_measurement(self):
        passage = {"quote": "I was happy", "title": "Remembered happiness", "source": "words",
                   "start": 2, "end": 3}
        cues = [dict(kind="voice_reading", recording=1, start=1.9, end=3.1,
                     confidence=.9, deliveryTone="frustrated")]
        note = render(passage["quote"], cues, [passage])
        self.assertIn("Remembered happiness", note)
        self.assertIn("2.00–3.00 s", note)
        self.assertIn("model estimates a frustrated tone", note)


    def test_phrase_readings_preserve_located_laughter_when_the_note_is_full(self):
        text = "I am happy. I am excited. I am sad."
        cues = [dict(kind="laughter", recording=1, start=.3, end=.5, confidence=.99, words=[2,2]),
                dict(kind="voice_reading", recording=1, start=0, end=1, confidence=.8, deliveryTone="frustrated")]
        note = render(text, cues, library.interpret(text, cues))
        self.assertIn("Laughter overlaps", note)
        self.assertIn("frustrated tone", note)
        self.assertLessEqual(note.count("\n- "), 4)
