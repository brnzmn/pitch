"""Tests for pitch-meaning. Run: "~/Library/Application Support/Pitch/meaning/venv/bin/python" -m unittest meaning/test_reader.py"""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import reader  # noqa: E402

SR = reader.SR
BIN = Path.home() / 'Library/Application Support/Pitch/meaning/bin/pitch-meaning'


def voiced(secs, f0=150.0):
    t = np.arange(int(secs * SR)) / SR
    x = sum(np.sin(2 * np.pi * f0 * k * t) / k for k in range(1, 6))
    return (0.2 * x * (1 + 0.3 * np.sin(2 * np.pi * 4 * t))).astype(np.float32)


def gap(secs):
    return np.zeros(int(secs * SR), np.float32)


class Plan(unittest.TestCase):
    def test_silence_has_no_windows(self):
        self.assertEqual(reader.plan_windows(gap(3)), [])

    def test_pauses_split_and_windows_never_exceed_8s(self):
        x = np.concatenate([voiced(3), gap(1.0), voiced(20), gap(1.0), voiced(2)])
        w = reader.plan_windows(x)
        self.assertTrue(all(b - a <= reader.WINDOW_SECS + 0.11 for a, b in w))
        self.assertAlmostEqual(w[0][1], 3.05, delta=0.1)
        covered = sum(b - a for a, b in w)
        self.assertGreater(covered, 24.5)

    def test_short_fragment_joins_neighbour(self):
        x = np.concatenate([voiced(3), gap(0.7), voiced(0.4), gap(2)])
        w = reader.plan_windows(x)
        self.assertEqual(len(w), 1)

    def test_rising_contour(self):
        t = np.arange(int(1.5 * SR)) / SR
        f = 120 * 2 ** (t / 1.5)            # one octave up over 1.5 s
        x = (0.3 * np.sin(2 * np.pi * np.cumsum(f) / SR)).astype(np.float32)
        self.assertEqual(reader.intonation(x)[2], 'rise')


@unittest.skipUnless(BIN.exists(), 'pitch-meaning not installed')
class Contract(unittest.TestCase):
    FIELDS = {'start', 'end', 'read_secs', 'reliability', 'voiced_fraction', 'tone_positive', 'tone_neutral',
              'tone_sad', 'tone_frustrated', 'tone_top', 'sarcasm', 'sarcasm_flag', 'laughter', 'sad', 'upset',
              'arousal', 'speech_rate', 'speech_fraction', 'level_dbfs', 'f0_median_hz', 'pitch_spread_st',
              'final_contour'}

    def run_on(self, x):
        import soundfile as sf
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'a.wav')
            sf.write(p, x, 44100)
            return json.loads(subprocess.run([str(BIN), p], check=True, capture_output=True, text=True).stdout)

    def test_fields_and_model_pin(self):
        out = self.run_on(np.concatenate([voiced(2.5), gap(1), voiced(1.5)]))
        self.assertEqual(out['model']['revision'], '268fea4e14ce57410f033f75f8026060e5cc3419')
        self.assertEqual(out['input_sample_rate'], 44100)
        self.assertTrue(out['speech_found'])
        for w in out['windows']:
            self.assertEqual(set(w), self.FIELDS)
            self.assertIn(w['reliability'], {'ok', 'short', 'too_short', 'no_voicing'})
            self.assertIn(w['final_contour'], {'rise', 'fall', 'level', 'unknown'})
            self.assertAlmostEqual(w['tone_positive'] + w['tone_neutral'] + w['tone_sad'] + w['tone_frustrated'], 1, 2)

    def test_silence(self):
        out = self.run_on(gap(2))
        self.assertEqual(out['windows'], [])
        self.assertFalse(out['speech_found'])


if __name__ == '__main__':
    unittest.main()
