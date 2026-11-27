"""Gain-normalized acoustic and frozen speech-encoder features. No network calls."""
import math
import os
from pathlib import Path
import shutil
import subprocess
import numpy as np

SR = 16000
FRAME = 640
HOP = 320
MODEL = Path.home() / "Library/Application Support/Pitch/align/model"
FREQ = np.fft.rfftfreq(1024, 1 / SR)
BANDS = np.geomspace(90, 7000, 17)


def load(path):
    import soundfile as sf
    x, sr = sf.read(path, always_2d=True, dtype="float32")
    # Training corpora are converted to their microphone channel before extraction.
    x = x.mean(1)
    if sr != SR:
        ffmpeg = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
        data = subprocess.check_output([ffmpeg, "-nostdin", "-v", "error", "-i", str(path),
                                        "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"])
        x = np.frombuffer(data, dtype="<f4").copy()
    return x


def acoustic_frames(x):
    if len(x) < FRAME or not np.isfinite(x).all():
        return None
    x = x - x.mean()
    scale = np.sqrt(np.mean(x.astype("float64") ** 2))
    if scale < 1e-7:
        return None
    x = np.asarray(x / scale, dtype="float32")
    frames = np.lib.stride_tricks.sliding_window_view(x, FRAME)[::HOP]
    means = frames.mean(1, keepdims=True)
    frames = frames - means
    energy = np.mean(frames ** 2, 1)
    level = 10 * np.log10(np.maximum(energy, 1e-12))
    spectral = np.fft.rfft(frames * np.hanning(FRAME), 1024)
    power = np.abs(spectral) ** 2
    norm = power.sum(1, keepdims=True) + 1e-9
    power = power / norm
    band = np.stack([power[:,(FREQ >= lo) & (FREQ < hi)].sum(1)
                     for lo, hi in zip(BANDS, BANDS[1:])],1)
    # Normalized autocorrelation, with a local-peak rule to avoid choosing a later
    # multiple of the actual period on harmonic speech.
    corr = np.fft.irfft(abs(np.fft.rfft(frames, 2048)) ** 2, 2048)[:, :270]
    prefix = np.pad(np.cumsum(frames ** 2,1), ((0,0),(1,0)))
    lags = np.arange(26, 268)
    overlap = np.sqrt(np.maximum(prefix[:,FRAME-lags] * (prefix[:,-1:] - prefix[:,lags]), 1e-12))
    coeff = corr[:,lags] / overlap
    peaks = (coeff[:,1:-1] >= coeff[:,:-2]) & (coeff[:,1:-1] >= coeff[:,2:])
    peaks &= coeff[:,1:-1] >= np.maximum(0.60, coeff.max(1,keepdims=True) * .91)
    valid = peaks.any(1) & (level >= np.quantile(level,.88)-26)
    lag = lags[peaks.argmax(1) + 1]
    f0 = SR / lag
    periodicity = np.take_along_axis(coeff,(lag-lags[0])[:,None],axis=1)[:,0]
    # Energy around individual harmonics, including both flanks of the local FFT peak.
    harmonics = []
    for h in range(1,7):
        center = np.rint(f0 * h / (SR/1024)).astype(int)
        around = center[:,None] + np.arange(-2,3)[None,:]
        harmonics.append(np.take_along_axis(power,around,axis=1).sum(1))
    harm = np.stack(harmonics,1)
    cepstrum = np.fft.irfft(np.log(np.maximum(power,1e-12)),1024)
    peak = cepstrum[np.arange(len(lag)),lag]
    values = np.column_stack([
        12 * np.log2(f0/100), periodicity, peak,
        np.log(np.maximum(band,1e-8)), np.log(np.maximum(harm,1e-8)),
        np.log(np.maximum(harm[:,[1,2,3,4,5]],1e-8)/np.maximum(harm[:,0:1],1e-8))
    ]).astype("float32")
    return x, values, valid, level


def regions(n):
    # At most two seconds, with overlap for a change within a long dictation.
    width = 100
    if n <= width:
        return [(0,n)]
    starts = list(range(0,n-width+1,50))
    if starts[-1] != n-width:
        starts.append(n-width)
    return [(s,s+width) for s in starts]


class Encoder:
    def __init__(self):
        import torch
        from transformers import Wav2Vec2ForCTC
        self.torch = torch
        self.device = os.environ.get("PITCH_EFFORT_DEVICE") or ("mps" if torch.backends.mps.is_available() else "cpu")
        self.dtype = torch.float16 if self.device == "mps" else torch.float32
        root = os.environ.get("PITCH_EFFORT_ENCODER",str(MODEL))
        model = Wav2Vec2ForCTC.from_pretrained(root, local_files_only=True, dtype=self.dtype).wav2vec2
        # Early acoustic layers retain delivery cues that final CTC text features suppress.
        # Run exactly these four frozen blocks and the convolution stack from the local model.
        model.encoder.layers = model.encoder.layers[:4]
        self.model = model.to(self.device).eval()

    def frames(self, x):
        torch = self.torch
        with torch.inference_mode():
            t = torch.from_numpy(np.asarray(x,dtype="float32")).to(device=self.device,dtype=self.dtype)[None]
            out = self.model(t)
            h = out.last_hidden_state[0].float().cpu().numpy()
            c = out.extract_features[0].float().cpu().numpy()
        return np.hstack([c,h])


def windows(x, encoder=None):
    result = acoustic_frames(x)
    if result is None:
        return []
    x, values, valid, level = result
    hidden = encoder.frames(x) if encoder is not None else None
    rows = []
    for first,last in regions(len(values)):
        inds = np.flatnonzero(valid[first:last]) + first
        if len(inds)<8 or (inds[-1]-inds[0]+1)*0.02<.20:
            continue
        acoustic = np.quantile(values[inds],[.2,.5,.8],axis=0).ravel()
        embedding = np.array([],dtype="float32")
        if hidden is not None:
            # Convolution frame centers and 40-ms analysis frames differ by <10 ms.
            h = hidden[np.minimum(inds,len(hidden)-1)]
            embedding = np.r_[h.mean(0),h.std(0)]
        rows.append((float(inds[0]*.02), min(len(x)/SR,float(inds[-1]*.02+.04)),
                     acoustic.astype("float32"), embedding.astype("float32")))
    return rows
