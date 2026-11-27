"""Run the pinned Zencastr conversational laughter model entirely offline."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import warnings

import numpy as np
import onnxruntime as ort
import soundfile as sf

SR = 16_000
MODEL_DIR = Path(__file__).resolve().parent.parent / 'model'
# Installed by setup.py from the same pinned revision as the ONNX graph.
sys.path.insert(0, str(MODEL_DIR))
from laughter_core import decode, stitch, window_audio


def read_mono(path):
    # Flow stores PCM WAV. Read through libsndfile to work with float and integer WAVs.
    with sf.SoundFile(path) as source:
        if source.samplerate == SR:
            return source.read(dtype='float32', always_2d=True).mean(axis=1)
    ffmpeg = shutil.which('ffmpeg') or '/opt/homebrew/bin/ffmpeg'
    result = subprocess.run([ffmpeg, '-v', 'error', '-nostdin', '-i', str(path), '-ac', '1',
                             '-ar', str(SR), '-f', 'f32le', 'pipe:1'], capture_output=True, check=True)
    return np.frombuffer(result.stdout, dtype='<f4')


def analyze(path):
    wave = read_mono(path)
    duration = len(wave) / SR
    result = {'duration': duration, 'cues': []}
    if duration < .20 or not np.any(wave):
        return result
    config = json.loads((MODEL_DIR / 'config.json').read_text())
    options = ort.SessionOptions()
    options.intra_op_num_threads = 3
    options.inter_op_num_threads = 1
    options.log_severity_level = 3
    ort.disable_telemetry_events()
    session = ort.InferenceSession(str(MODEL_DIR / 'model.onnx'), options, providers=['CPUExecutionProvider'])
    windows, valid, starts = window_audio(wave, SR, config['window_s'], config['window_hop_s'])
    probabilities = []
    for i in range(0, len(windows), 4):
        _, scores, mask = session.run(None, {'waveform': windows[i:i + 4], 'n_valid': valid[i:i + 4]})
        scores[~mask] = np.nan
        probabilities.append(scores)
    frame_s = config['patch_size'] * config['mel_frame_shift_s']
    # Padding at the final partial frame leaves a pair of NaNs in the publisher's stitcher.
    with warnings.catch_warnings():
        warnings.filterwarnings('ignore', message='All-NaN axis encountered', category=RuntimeWarning)
        grid = stitch(np.concatenate(probabilities), starts, duration, frame_s)
    point = config['operating_points']['high_precision']
    for event in decode(grid, point, frame_s, duration):
        if event['start'] < min(duration, event['end']):
            result['cues'].append({'kind': 'laughter', 'start': event['start'],
                                   'end': min(event['end'], duration), 'confidence': event['score']})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('wav', type=Path, help='local recording')
    args = parser.parse_args()
    try:
        print(json.dumps(analyze(args.wav.resolve()), allow_nan=False))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f'pitch-laugh: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
