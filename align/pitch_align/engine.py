"""wav2vec2 CTC engine: WAV -> independently decoded words with emission-derived times.

Every word and every timestamp comes from the model's own frame-level CTC output
(greedy decode). Nothing is interpolated from a reference transcript.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import time

import numpy as np

MODEL_ID = "facebook/wav2vec2-large-960h-lv60-self"
MODEL_REVISION = "54074b1c16f4de6a5ad59affb4caa8f2ea03a119"
SR = 16000
# Chunking for long audio: each window sees CONTEXT seconds of audio on each
# side of the CHUNK seconds whose frames it keeps, so chunk seams are invisible
# to the decoder.
CHUNK_S = 20.0
CONTEXT_S = 2.0


def home() -> str:
    return os.environ.get(
        "PITCH_ALIGN_HOME",
        os.path.expanduser("~/Library/Application Support/Pitch/align"),
    )


def model_dir() -> str:
    return os.path.join(home(), "model")


def load_audio(path: str) -> np.ndarray:
    """Return mono float32 16 kHz samples."""
    import soundfile as sf

    try:
        data, sr = sf.read(path, dtype="float32", always_2d=True)
        data = data.mean(axis=1)
        if sr == SR:
            return np.ascontiguousarray(data, dtype=np.float32)
    except Exception:
        data, sr = None, None
    ffmpeg = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
    if os.path.exists(ffmpeg):
        out = subprocess.run(
            [ffmpeg, "-nostdin", "-v", "error", "-i", path, "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
            check=True,
            capture_output=True,
        ).stdout
        return np.frombuffer(out, dtype=np.float32).copy()
    if data is None:
        raise RuntimeError(f"cannot decode {path} (no ffmpeg for non-WAV input)")
    # Last resort linear resample.
    n = int(round(len(data) * SR / sr))
    return np.interp(np.linspace(0, len(data) - 1, n), np.arange(len(data)), data).astype(np.float32)


class Engine:
    def __init__(self, device: str | None = None):
        import torch
        from transformers import Wav2Vec2ForCTC

        self.torch = torch
        torch.set_grad_enabled(False)
        if device is None:
            device = os.environ.get("PITCH_ALIGN_DEVICE") or ("mps" if torch.backends.mps.is_available() else "cpu")
        self.device = device
        t0 = time.perf_counter()
        mdir = model_dir()
        dtype = torch.float16 if device == "mps" else torch.float32
        self.model = Wav2Vec2ForCTC.from_pretrained(mdir, dtype=dtype).to(device).eval()
        self.dtype = dtype
        import json

        with open(os.path.join(mdir, "vocab.json")) as f:
            vocab = json.load(f)
        self.id2tok = {v: k for k, v in vocab.items()}
        self.blank = vocab["<pad>"]
        self.delim = vocab["|"]
        self.ratio = self.model.config.inputs_to_logits_ratio  # 320 samples = 20 ms
        self.load_s = time.perf_counter() - t0
        self.n_params = sum(p.numel() for p in self.model.parameters())

    def _logits(self, x: np.ndarray) -> np.ndarray:
        torch = self.torch
        x = (x - x.mean()) / np.sqrt(x.var() + 1e-7)  # processor do_normalize=True
        t = torch.from_numpy(x).to(self.device, self.dtype)[None]
        return self.model(t).logits[0].float().cpu().numpy()

    def frame_ids(self, audio: np.ndarray) -> np.ndarray:
        """Argmax token id per 20 ms frame over the whole file, chunked with context."""
        r = self.ratio
        n_frames = len(audio) // r
        if n_frames == 0:
            return np.zeros(0, dtype=np.int64)
        chunk = int(CHUNK_S * SR) // r * r
        ctx = int(CONTEXT_S * SR) // r * r
        if len(audio) <= chunk + 2 * ctx:
            return self._logits(audio).argmax(-1)[:n_frames]
        out = np.full(n_frames, self.blank, dtype=np.int64)
        for start in range(0, len(audio), chunk):
            lo = max(0, start - ctx)
            hi = min(len(audio), start + chunk + ctx)
            ids = self._logits(audio[lo:hi]).argmax(-1)
            f0 = (start - lo) // r
            keep = min(chunk // r, n_frames - start // r)
            seg = ids[f0 : f0 + keep]
            out[start // r : start // r + len(seg)] = seg
        return out

    def words(self, audio: np.ndarray) -> list[dict]:
        ids = self.frame_ids(audio)
        fs = self.ratio / SR
        words: list[dict] = []
        cur: list[str] = []
        w_start = w_end = None
        prev = None

        def flush():
            nonlocal cur, w_start, w_end
            if cur:
                words.append({"word": "".join(cur).lower(), "start": round(w_start * fs, 3), "end": round((w_end + 1) * fs, 3)})
            cur, w_start, w_end = [], None, None

        for i, tid in enumerate(ids.tolist()):
            if tid == self.blank:
                prev = tid
                continue
            if tid == self.delim:
                flush()
                prev = tid
                continue
            if tid == prev:  # CTC repeat collapse: extend current char
                w_end = i
                continue
            tok = self.id2tok.get(tid, "")
            if tok.startswith("<"):
                prev = tid
                continue
            if w_start is None:
                w_start = i
            cur.append(tok)
            w_end = i
            prev = tid
        flush()
        return words

    def align_file(self, path: str) -> dict:
        audio = load_audio(path)
        words = self.words(audio)
        if len(audio) < SR // 10:
            return {"words": words, "voiced": []}
        # Praat tracks a sequence of pitch candidates across time. An independent
        # frame-by-frame estimate can halve F0 at the onset of a rising vowel.
        import parselmouth
        frame_pitch = parselmouth.Sound(audio, sampling_frequency=SR).to_pitch_ac(
            time_step=.02, pitch_floor=70, pitch_ceiling=450)
        voiced = []
        for t, hz in zip(frame_pitch.xs(), frame_pitch.selected_array["frequency"]):
            if hz > 0:
                mid = int(t * SR)
                window = audio[max(0, mid - SR // 50):mid + SR // 50]
                level = 10 * np.log10(max(1e-12, float(np.mean(window ** 2))))
                voiced.append([round(float(t), 3), round(float(hz), 1), round(float(level), 1)])
        return {"words": words, "voiced": voiced}
