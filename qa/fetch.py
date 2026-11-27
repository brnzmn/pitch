#!/usr/bin/env python3
"""Fetch and pin the held-out QA audio into ~/Library/Caches/Pitch/qa (never into git).

Run: python3 -I qa/fetch.py [--cache DIR] [--shout-manifest FILE]
Writes DIR/manifest.json (cases) and DIR/lock.json (source revisions, sha256, licences).
Needs: curl, ffmpeg, ffprobe on PATH.
"""
import argparse, csv, hashlib, json, os, pathlib, subprocess, sys, tarfile

ESC_SHA = "33c8ce9eb2cf0b1c2f8bcf322eb349b6be34dbb6"  # karolpiczak/ESC-50 master, 2023-10-13
ESC_RAW = f"https://raw.githubusercontent.com/karolpiczak/ESC-50/{ESC_SHA}"
LIBRI_URL = "https://www.openslr.org/resources/31/dev-clean-2.tar.gz"  # Mini LibriSpeech, SLR31
LIBRI_BYTES = 126046265  # Content-Length observed 2026-11-27, Last-Modified 2017-10-03
N_NEG = 16


def sh(*a):
    return subprocess.run(a, check=True, capture_output=True, text=True).stdout


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def to_wav(src, dst, extra=()):
    """16 kHz mono PCM16 WAV, the format the analyzer is exercised with."""
    sh("ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", str(src), *extra,
       "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(dst))


def peak_db(p):
    out = subprocess.run(["ffmpeg", "-nostdin", "-i", str(p), "-af", "volumedetect", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    return float(out.split("max_volume:")[1].split("dB")[0])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default=os.path.expanduser("~/Library/Caches/Pitch/qa"))
    ap.add_argument("--shout-manifest", help="CSV: pair_id,speaker,condition(shout|normal),path,source,licence,label_evidence")
    a = ap.parse_args()
    cache = pathlib.Path(a.cache); raw = cache / "raw"; wav = cache / "wav"
    raw.mkdir(parents=True, exist_ok=True); wav.mkdir(parents=True, exist_ok=True)
    cases, lock = [], {"sources": []}

    # Laughter positives: ESC-50 class "laughing", folds 4 and 5 only (16 clips).
    meta = raw / "esc50.csv"
    sh("curl", "-sfL", "-m", "60", "-o", str(meta), f"{ESC_RAW}/meta/esc50.csv")
    rows = [r for r in csv.DictReader(open(meta)) if r["category"] == "laughing" and r["fold"] in ("4", "5")]
    assert len(rows) == 16, f"expected 16 laughing clips in folds 4-5, got {len(rows)}"
    for r in rows:
        src = raw / r["filename"]
        if not src.exists():
            sh("curl", "-sfL", "-m", "60", "-o", str(src), f"{ESC_RAW}/audio/{r['filename']}")
        dst = wav / f"laugh_{r['filename']}"
        to_wav(src, dst)
        cases.append({"id": f"L+{r['filename']}", "set": "laugh_pos", "path": str(dst),
                      "src_sha256": sha256(src), "speaker": r["src_file"]})
    lock["sources"].append({"name": "ESC-50", "repo": "github.com/karolpiczak/ESC-50", "revision": ESC_SHA,
                            "licence": "CC BY-NC 3.0 (dataset); per-clip Freesound licences in meta/esc50.csv",
                            "use": "laughing, folds 4-5, positives", "meta_sha256": sha256(meta)})

    # Speech negatives: Mini LibriSpeech dev-clean-2, first utterance of the first 16 speakers (sorted).
    tgz = raw / "dev-clean-2.tar.gz"
    if not tgz.exists() or tgz.stat().st_size != LIBRI_BYTES:
        sh("curl", "-sfL", "-m", "1200", "-o", str(tgz), LIBRI_URL)
    assert tgz.stat().st_size == LIBRI_BYTES, "Mini LibriSpeech size changed: re-pin before trusting"
    with tarfile.open(tgz) as t:
        members = sorted((m for m in t.getmembers() if m.name.endswith(".flac")), key=lambda m: m.name)
        first = {}
        for m in members:
            spk = m.name.split("/")[-3]
            first.setdefault(spk, m)
        chosen = [first[s] for s in sorted(first)][:N_NEG]
        for m in chosen:
            m.name = os.path.basename(m.name)  # flatten; refuses traversal
            t.extract(m, raw / "libri", filter="data")
    for m in chosen:
        src = raw / "libri" / m.name; stem = m.name[:-5]
        base = wav / f"speech_{stem}.wav"; to_wav(src, base)
        cases.append({"id": f"N-{stem}", "set": "speech_neg", "path": str(base), "speaker": stem.split("-")[0]})
        # False-positive gain variants: same ordinary speech, only louder.
        pk = peak_db(base)
        g1 = wav / f"gain0_{stem}.wav"; to_wav(base, g1, ("-af", f"volume={-0.5 - pk:.2f}dB"))
        g2 = wav / f"gain12_{stem}.wav"
        to_wav(base, g2, ("-af", f"volume={12 - 0.5 - pk:.2f}dB,alimiter=limit=0.94:level=disabled"))
        cases.append({"id": f"G0-{stem}", "set": "gain_peak", "path": str(g1), "speaker": stem.split("-")[0]})
        cases.append({"id": f"G12-{stem}", "set": "gain_plus12_limited", "path": str(g2), "speaker": stem.split("-")[0]})
    lock["sources"].append({"name": "Mini LibriSpeech dev-clean-2", "url": LIBRI_URL, "bytes": LIBRI_BYTES,
                            "sha256": sha256(tgz), "licence": "CC BY 4.0 (OpenSLR SLR31)",
                            "use": "ordinary read speech negatives and gain variants"})

    # Shout pairs: only from a manifest whose labels were checked against the corpus's primary source.
    if a.shout_manifest:
        for r in csv.DictReader(open(a.shout_manifest)):
            if r["condition"] not in ("shout", "normal") or not r.get("label_evidence"):
                sys.exit(f"shout manifest row {r} lacks condition or label_evidence")
            dst = wav / f"shout_{r['pair_id']}_{r['condition']}.wav"; to_wav(r["path"], dst)
            cases.append({"id": f"S{'+' if r['condition'] == 'shout' else '-'}{r['pair_id']}",
                          "set": f"shout_{r['condition']}", "pair": r["pair_id"], "path": str(dst),
                          "speaker": r["speaker"], "src_sha256": sha256(r["path"])})
        lock["sources"].append({"name": "shout corpus (manifest)", "manifest": a.shout_manifest,
                                "manifest_sha256": sha256(a.shout_manifest)})

    for c in cases:
        c["duration"] = float(sh("ffprobe", "-v", "error", "-show_entries", "format=duration",
                                 "-of", "default=nw=1:nk=1", c["path"]))
    json.dump(cases, open(cache / "manifest.json", "w"), indent=1)
    json.dump(lock, open(cache / "lock.json", "w"), indent=1)
    print(f"{len(cases)} cases -> {cache/'manifest.json'}")


if __name__ == "__main__":
    main()
