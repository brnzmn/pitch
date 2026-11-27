"""pitch-meaning: offline voice cues per speech window, from Pipecat Voice Reader rc6 tiny.

Usage: pitch-meaning WAV            -> JSON on stdout (contract in docs/meaning.md)
       pitch-meaning --policy        -> the interpretation policy text for the receiving model
"""
import json
import math
import os
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from whisper_features import compute_whisper_log_mel_features  # noqa: E402  (vendored, BSD-2, pipecat 1.17.0)

SCHEMA = 'pitch-meaning/1'
SR = 16000
HOP = 160
WINDOW_SECS = 8.0
MIN_READ_SECS = 0.8          # Pipecat's own min_audio_secs for this classifier
SHORT_SECS = 2.0             # below this a window is marked "short"
MAX_AUDIO_SECS = 900.0       # compute bound: ~110 windows at most, ~10 s CPU
PAUSE_SECS = 0.25            # a pause this long may end a window
SILENT_SECS = 0.6            # silence this long is never read as part of a window
OUTPUTS = ('tone', 'sarcasm', 'laughter', 'sad', 'upset', 'arousal', 'speech_rate')
TONES = ('positive', 'neutral', 'sad', 'frustrated')


def model_dir():
    env = os.environ.get('PITCH_MEANING_MODEL')
    return Path(env) if env else HERE.parent / 'model'


def load_wav(path):
    import soundfile as sf
    data, rate = sf.read(str(path), dtype='float32', always_2d=True)
    mono = data.mean(axis=1)
    if rate != SR:
        import soxr
        mono = soxr.resample(mono, rate, SR, quality='HQ').astype(np.float32)
    return mono, rate


def frame_rms_db(x, frame=320):
    n = len(x) // frame
    if n == 0:
        return np.full(1, -120.0)
    f = x[: n * frame].reshape(n, frame)
    return 20 * np.log10(np.sqrt((f * f).mean(axis=1)) + 1e-9)


def speech_mask(x):
    """Energy speech mask in 20 ms frames, relative to the clip's own loud floor."""
    db = frame_rms_db(x)
    ref = np.percentile(db, 95)
    return (db > max(ref - 35.0, -60.0)) & (db > -65.0)


def runs(mask, value):
    out, start = [], None
    for i, m in enumerate(np.append(mask, not value)):
        if m == value and start is None:
            start = i
        elif m != value and start is not None:
            out.append((start, i))
            start = None
    return out


def plan_windows(x):
    """Spans of speech, cut at pauses, never longer than the model's 8 s window.

    The model was trained on whole turns up to 8 s followed by silence, so a window is
    a stretch of speech bounded by pauses; it is never a sliding fixed grid.
    """
    fs = 0.02
    mask = speech_mask(x)
    # close gaps shorter than PAUSE_SECS
    for a, b in runs(mask, False):
        if 0 < a and b < len(mask) and (b - a) * fs < PAUSE_SECS:
            mask[a:b] = True
    spans = [(a * fs, b * fs) for a, b in runs(mask, True)]
    dur = len(x) / SR
    if not spans or frame_rms_db(x).max() < -65.0:
        return []                     # nothing audible: the model reads silence as anything
    # merge speech separated by pauses shorter than SILENT_SECS when the result fits 8 s
    merged = [list(spans[0])]
    for a, b in spans[1:]:
        if a - merged[-1][1] < SILENT_SECS and b - merged[-1][0] <= WINDOW_SECS:
            merged[-1][1] = b
        else:
            merged.append([a, b])
    # split anything longer than 8 s at its quietest 20 ms frames, else evenly
    out = []
    for a, b in merged:
        while b - a > WINDOW_SECS:
            lo, hi = int((a + WINDOW_SECS * 0.5) / fs), int((a + WINDOW_SECS) / fs)
            db = frame_rms_db(x)[lo:hi]
            cut = (lo + int(np.argmin(db))) * fs if len(db) else a + WINDOW_SECS
            out.append([a, cut])
            a = cut
        out.append([a, b])
    # absorb fragments under MIN_READ_SECS into a neighbour when that still fits 8 s
    i = 0
    while i < len(out) and len(out) > 1:
        a, b = out[i]
        if b - a < MIN_READ_SECS:
            prev_ok = i > 0 and b - out[i - 1][0] <= WINDOW_SECS
            next_ok = i + 1 < len(out) and out[i + 1][1] - a <= WINDOW_SECS
            if prev_ok and (not next_ok or a - out[i - 1][1] <= out[i + 1][0] - b):
                out[i - 1][1] = b
                del out[i]
                continue
            if next_ok:
                out[i + 1][0] = a
                del out[i]
                continue
        i += 1
    pad = 0.05
    return [(max(0.0, a - pad), min(dur, b + pad)) for a, b in out]


def pitch_track(x):
    """F0 in Hz per 10 ms hop (0 = unvoiced), normalized-autocorrelation, 70-400 Hz."""
    win, hop = 640, 160
    n = 1 + (len(x) - win) // hop if len(x) >= win else 0
    if n <= 0:
        return np.zeros(0)
    frames = np.lib.stride_tricks.sliding_window_view(x, win)[::hop][:n] * np.hanning(win)
    spec = np.fft.rfft(frames, 2 * win)
    ac = np.fft.irfft(np.abs(spec) ** 2)[:, :win]
    lo, hi = SR // 400, SR // 70
    energy = ac[:, 0] + 1e-12
    seg = ac[:, lo:hi] / energy[:, None]
    lag = seg.argmax(axis=1) + lo
    peak = seg.max(axis=1)
    rms_db = 10 * np.log10(energy / win + 1e-12)
    voiced = (peak > 0.45) & (rms_db > rms_db.max() - 30)
    f0 = np.where(voiced, SR / lag, 0.0)
    # drop octave jumps: a voiced frame more than 5 semitones from its 7-frame voiced median
    out = f0.copy()
    for i in np.nonzero(f0)[0]:
        near = f0[max(0, i - 3): i + 4]
        near = near[near > 0]
        if len(near) < 3 or abs(12 * np.log2(f0[i] / np.median(near))) > 5:
            out[i] = 0.0
    return out


def intonation(x):
    """(median F0 Hz, 10-90 % pitch spread in semitones, final contour) — 0/0/unknown when unvoiced."""
    f0 = pitch_track(x)
    v = f0[f0 > 0]
    if len(v) < 10:
        return 0.0, 0.0, 'unknown'
    st = 12 * np.log2(v / np.median(v))
    spread = float(np.percentile(st, 90) - np.percentile(st, 10))
    idx = np.nonzero(f0 > 0)[0]
    tail = idx[idx >= idx[-1] - 40]            # voiced frames in the last 400 ms of voicing
    contour = 'unknown'
    if len(tail) >= 8:
        t = tail * 0.01
        y = 12 * np.log2(f0[tail] / np.median(v))
        slope = np.polyfit(t - t.mean(), y, 1)[0]          # semitones per second
        rise = slope * (t[-1] - t[0])
        contour = 'rise' if rise > 2.0 else 'fall' if rise < -2.0 else 'level'
    return float(np.median(v)), spread, contour


class Reader:
    def __init__(self, directory):
        import onnxruntime as ort
        self.dir = Path(directory)
        self.config = json.loads((self.dir / 'config.json').read_text())
        self.manifest = json.loads((self.dir / 'MANIFEST.json').read_text())
        self.pin = json.loads((self.dir / 'PIN.json').read_text())
        if float(self.config['window_secs']) != WINDOW_SECS or int(self.config['sample_rate']) != SR:
            raise SystemExit('model config does not match the reference processor')
        if tuple(self.config['tones']) != TONES:
            raise SystemExit('unexpected tone order in config')
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = int(os.environ.get('PITCH_MEANING_THREADS', '2'))
        opts.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(self.dir / 'model.int8.onnx'), opts,
                                            providers=['CPUExecutionProvider'])
        names = tuple(o.name for o in self.session.get_outputs())
        if set(names) != set(OUTPUTS):
            raise SystemExit(f'unexpected model outputs {names}')
        self.names = names
        self.read_frames = sorted(round(float(s) * SR / HOP) for s in self.config['read_secs'])

    def read(self, samples):
        """Exactly PipecatVoiceReaderModel.read (pipecat 1.17.0) on float samples."""
        window = np.zeros(int(WINDOW_SECS * SR), dtype=np.float32)
        samples = samples[-len(window):]
        if len(samples):
            window[: len(samples)] = samples - samples.mean()
        feats = compute_whisper_log_mel_features(window, do_normalize=True)
        clip_frames = max(-(-len(samples) // HOP), 1)
        frames = next((n for n in self.read_frames if clip_frames <= n), self.read_frames[-1])
        res = self.session.run(None, {'input_features': np.ascontiguousarray(feats[:, :frames])[None]})
        vals = {n: np.asarray(r)[0] for n, r in zip(self.names, res)}
        return vals, frames * HOP / SR

    def analyze(self, x, in_rate):
        total = len(x) / SR
        truncated = total > MAX_AUDIO_SECS
        if truncated:
            x = x[: int(MAX_AUDIO_SECS * SR)]
        # quantize to int16 like the reference path receives 16-bit PCM
        x = np.clip(np.round(x * 32768.0), -32768, 32767).astype(np.int16).astype(np.float32) / 32768.0
        windows = []
        for a, b in plan_windows(x):
            seg = x[int(a * SR): int(b * SR)]
            vals, read_secs = self.read(seg)
            tone = [float(v) for v in vals['tone']]
            mask = speech_mask(seg)
            f0, spread, contour = intonation(seg)
            voiced = float((pitch_track(seg) > 0).mean()) if len(seg) >= 640 else 0.0
            length = b - a
            windows.append({
                'start': round(a, 3), 'end': round(b, 3),
                'read_secs': read_secs,
                'reliability': ('no_voicing' if voiced < 0.08 else 'too_short' if length < MIN_READ_SECS
                                else 'short' if length < SHORT_SECS else 'ok'),
                'voiced_fraction': round(voiced, 3),
                'tone_positive': round(tone[0], 4), 'tone_neutral': round(tone[1], 4),
                'tone_sad': round(tone[2], 4), 'tone_frustrated': round(tone[3], 4),
                'tone_top': TONES[int(np.argmax(tone))],
                'sarcasm': round(float(vals['sarcasm']), 4),
                'sarcasm_flag': 'above_threshold' if float(vals['sarcasm']) >= self.config['outputs']['sarcasm']['threshold'] else 'below_threshold',
                'laughter': round(float(vals['laughter']), 4),
                'sad': round(float(vals['sad']), 4),
                'upset': round(float(vals['upset']), 4),
                'arousal': round(float(vals['arousal']), 4),
                'speech_rate': round(float(vals['speech_rate']), 3),
                'speech_fraction': round(float(mask.mean()) if len(mask) else 0.0, 3),
                'level_dbfs': round(float(np.percentile(frame_rms_db(seg), 90)), 1),
                'f0_median_hz': round(f0, 1),
                'pitch_spread_st': round(spread, 2),
                'final_contour': contour,
            })
        return {
            'schema': SCHEMA,
            'model': {
                'repo': self.pin['repo'], 'revision': self.pin['revision'], 'release': self.manifest['release'],
                'run': self.manifest['run'], 'variant': 'tiny', 'precision': 'int8',
                'sha256': self.manifest['files']['model.int8.onnx']['sha256'],
            },
            'duration': round(total, 3), 'input_sample_rate': int(in_rate), 'analyzed_seconds': round(len(x) / SR, 3),
            'truncated': truncated,
            'speech_found': bool(windows),
            'sarcasm_threshold': self.config['outputs']['sarcasm']['threshold'],
            'windows': windows,
        }


def main(argv):
    if argv[1:] == ['--policy']:
        sys.stdout.write((HERE / 'policy.md').read_text())
        return 0
    if len(argv) != 2:
        sys.stderr.write(__doc__)
        return 2
    x, rate = load_wav(argv[1])
    out = Reader(model_dir()).analyze(x, rate)
    json.dump(out, sys.stdout, separators=(',', ':'))
    sys.stdout.write('\n')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
