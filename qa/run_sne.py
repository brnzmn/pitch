#!/usr/bin/env python3
"""Held-out acoustic scorecard on SNE-Speech + controls, calibrated and uncalibrated.

Run: python3 -I qa/run_sne.py --bin BINARY --cohort A [--cache DIR]
Cohorts come from qa/reserved.md (committed before any run). Cohort B is sealed for one retest.
Each case runs twice: PITCH_NEUTRAL_REFERENCE=<speaker's normal reference> (calibrated) and
PITCH_NEUTRAL_REFERENCE="" (uncalibrated, out of box). Writes cache/runs/<UTC>-sne-<cohort>/.
"""
import argparse, array, datetime, hashlib, json, math, os, pathlib, subprocess, wave

SNE_SHA = "7e1f27c5cfa1a1ca175ec73ae2ce8e4b81a98dc7"
RAW = f"https://raw.githubusercontent.com/shikhabaghel/SNE-Speech-Corpus/{SNE_SHA}"
COHORTS = {  # copied from qa/reserved.md @ 5d01bc1; speaker: (reference sentence, test sentences)
    "A": {5: (3, [4, 5, 6]), 6: (3, [13, 14, 15]), 7: (3, [4, 5, 7]), 8: (3, [5, 6, 7]),
          9: (3, [4, 5, 6]), 10: (3, [4, 5, 6]), 11: (3, [4, 6, 8]), 12: (3, [4, 5, 7])},
    "B": {13: (3, [4, 5, 6]), 14: (3, [4, 5, 6]), 15: (3, [4, 5, 6]), 16: (3, [4, 5, 6]),
          17: (3, [4, 5, 6]), 18: (14, [15]), 19: (3, [4, 5, 6]), 20: (3, [4, 5, 6])},
}
PEAK_LIMIT = 0.98
UNSET = object()  # env var absent: product default (auto mic reference, if one exists)


def sh(*a):
    return subprocess.run(a, check=True, capture_output=True, text=True).stdout


def read(p):
    with wave.open(str(p)) as w:
        assert w.getnchannels() == 1 and w.getsampwidth() == 2
        return w.getframerate(), array.array("h", w.readframes(w.getnframes()))


def write(p, rate, samples):
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(samples.tobytes())


def scaled(s, g):
    return array.array("h", (max(-32768, min(32767, round(x * g))) for x in s))


def stats(s):
    peak = max(abs(x) for x in s) / 32768
    rms = math.sqrt(sum(x * x for x in s) / len(s)) / 32768
    return peak, rms


def db(x):
    return round(20 * math.log10(x), 2) if x > 0 else None


def mic(cache, cond, spk, i):
    """Download one SNE file at the pinned commit; keep the mic (right) channel, native rate, PCM16."""
    raw = cache / "raw" / "sne" / cond / f"Spk{spk}_s{i}.wav"
    raw.parent.mkdir(parents=True, exist_ok=True)
    if not raw.exists():
        sh("curl", "-sfL", "-m", "120", "-o", str(raw), f"{RAW}/{cond}/Spk{spk}/Spk{spk}_s{i}.wav")
    out = cache / "wav" / "sne" / f"{cond}_Spk{spk}_s{i}.wav"; out.parent.mkdir(parents=True, exist_ok=True)
    if not out.exists():
        sh("ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", str(raw), "-af", "pan=mono|c0=c1",
           "-c:a", "pcm_s16le", str(out))
    return out, hashlib.sha256(raw.read_bytes()).hexdigest()


def analyze(binary, path, ref):
    env = {k: v for k, v in os.environ.items() if k != "PITCH_NEUTRAL_REFERENCE"}
    if ref is not UNSET:
        env["PITCH_NEUTRAL_REFERENCE"] = ref
    p = subprocess.run([binary, str(path)], capture_output=True, text=True, timeout=120, env=env)
    if p.returncode:
        return {"error": f"exit {p.returncode}: {p.stderr.strip()[:200]}"}
    o = json.loads(p.stdout)
    return {"duration": o["duration"], "cues": o["cues"], "has_voiced": "voiced" in o}


def kinds(r):
    return sorted({c["kind"] for c in r.get("cues", [])})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", required=True); ap.add_argument("--cohort", required=True, choices=COHORTS)
    ap.add_argument("--cache", default=os.path.expanduser("~/Library/Caches/Pitch/qa"))
    ap.add_argument("--product-default", action="store_true", help="also run with PITCH_NEUTRAL_REFERENCE unset")
    ap.add_argument("--libri-same-speaker", action="store_true",
                    help="calibrate LibriSpeech controls with another utterance of the same speaker")
    a = ap.parse_args()
    cache = pathlib.Path(a.cache); gen = cache / "wav" / "gen"; gen.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = cache / "runs" / f"{stamp}-sne-{a.cohort}"; out.mkdir(parents=True)
    rows, provenance = [], {}

    def run_case(case, path, ref):
        modes = [("calibrated", str(ref) if ref else None), ("uncalibrated", "")]
        if a.product_default:
            modes.append(("product_default", UNSET))
        for mode, r in modes:
            if r is None:
                continue
            res = analyze(a.bin, path, r)
            res.pop("voiced", None)
            rows.append({**case, "mode": mode, "reference": "<unset>" if r is UNSET else r, "kinds": kinds(res), **res})

    first_ref = None
    for spk, (ref_i, tests) in COHORTS[a.cohort].items():
        ref, h = mic(cache, "NormalSpeech", spk, ref_i); provenance[ref.name] = h
        first_ref = first_ref or ref
        for i in tests:
            n, hn = mic(cache, "NormalSpeech", spk, i); s, hs = mic(cache, "ShoutedSpeech", spk, i)
            provenance[n.name] = hn; provenance[s.name] = hs
            rate, ns = read(n); rs, ss = read(s); assert rate == rs
            (pn, rn), (ps, r_s) = stats(ns), stats(ss)
            pair = f"Spk{spk}_s{i}"
            if pn >= 0.999 or ps >= 0.999:
                rows.append({"pair": pair, "skipped": f"source clips (peak normal {pn:.3f}, shouted {ps:.3f})"}); continue
            g = r_s / rn                      # gain that gives the normal take the shouted take's RMS
            att = min(1.0, PEAK_LIMIT / (pn * g))  # attenuate all three alike if the gained normal would clip
            variants = {"normal": (ns, att), "shouted": (ss, att), "gain_only": (ns, g * att)}
            meta = {"pair": pair, "speaker": f"Spk{spk}", "gain_db": db(g), "common_attenuation_db": db(att),
                    "rms_normal_dbfs": db(rn), "rms_shouted_dbfs": db(r_s), "peak_normal": round(pn, 3),
                    "peak_shouted": round(ps, 3)}
            for v, (src, k) in variants.items():
                p = gen / f"{pair}_{v}.wav"; write(p, rate, scaled(src, k))
                pk, rm = stats(read(p)[1])
                run_case({**meta, "set": f"sne_{v}", "out_peak": round(pk, 3), "out_rms_dbfs": db(rm)}, p, ref)

    # Controls: digital zero, near-silence, ordinary speech (+gain), laughter. Calibrated with the first cohort reference.
    zero = gen / "zero_5s.wav"; write(zero, 16000, array.array("h", [0] * 80000))
    import random; rnd = random.Random(7)
    quiet = gen / "noise_-60dBFS_5s.wav"; write(quiet, 16000, array.array("h", (round(rnd.gauss(0, 32.8)) for _ in range(80000))))
    run_case({"set": "zero_signal", "pair": "zero"}, zero, first_ref)
    run_case({"set": "silence_-60dBFS_noise", "pair": "noise"}, quiet, first_ref)
    manifest = json.load(open(cache / "manifest.json"))
    for c in manifest:
        run_case({"set": c["set"], "pair": c["id"]}, c["path"], first_ref)
    if a.libri_same_speaker:
        import tarfile
        with tarfile.open(cache / "raw" / "dev-clean-2.tar.gz") as t:
            by = {}
            for m in sorted((m for m in t.getmembers() if m.name.endswith(".flac")), key=lambda m: m.name):
                by.setdefault(m.name.split("/")[-3], []).append(m)
            for c in [c for c in manifest if c["set"] in ("speech_neg", "gain_peak", "gain_plus12_limited")]:
                m = by[c["speaker"]][-1]  # last utterance of that speaker: never the test utterance (first)
                ref = gen / f"libri_ref_{c['speaker']}.wav"
                if not ref.exists():
                    m.name = os.path.basename(m.name); t.extract(m, gen, filter="data")
                    sh("ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", str(gen / m.name), "-ac", "1",
                       "-ar", "16000", "-c:a", "pcm_s16le", str(ref))
                res = analyze(a.bin, c["path"], str(ref)); res.pop("voiced", None)
                rows.append({"set": c["set"] + "_samespk", "pair": c["id"], "mode": "calibrated", "reference": str(ref),
                             "kinds": kinds(res), **res})

    binary_sha = hashlib.sha256(open(a.bin, "rb").read()).hexdigest()
    json.dump({"utc": stamp, "binary": a.bin, "binary_sha256": binary_sha, "sne_revision": SNE_SHA,
               "cohort": a.cohort, "source_sha256": provenance, "rows": rows}, open(out / "results.json", "w"), indent=1)

    def rate(set_, mode, kind):
        rs = [r for r in rows if r.get("set") == set_ and r.get("mode") == mode]
        return sum(kind in r["kinds"] for r in rs), len(rs)
    lines = [f"# SNE-Speech cohort {a.cohort} scorecard {stamp}", "", f"binary sha256 `{binary_sha}`", "",
             "| set | mode | shout | laughter | emphasis | errors |", "|---|---|---|---|---|---|"]
    sets = sorted({r["set"] for r in rows if "set" in r}, key=lambda x: (not x.startswith("sne"), x))
    for st in sets:
        for m in ("calibrated", "uncalibrated", "product_default"):
            rs = [r for r in rows if r.get("set") == st and r.get("mode") == m]
            if not rs: continue
            f = lambda k: f"{sum(k in r['kinds'] for r in rs)}/{len(rs)}"
            lines.append(f"| {st} | {m} | {f('shout')} | {f('laughter')} | {f('emphasis')} | {sum('error' in r for r in rs)} |")
    for m in ("calibrated", "uncalibrated", "product_default"):
        by = {}
        for r in rows:
            if r.get("mode") == m and r.get("set", "").startswith("sne_"): by.setdefault(r["pair"], {})[r["set"]] = r
        if not by: continue
        ok = sum("shout" in p["sne_shouted"]["kinds"] and "shout" not in p["sne_normal"]["kinds"] for p in by.values())
        gfp = sum("shout" in p["sne_gain_only"]["kinds"] for p in by.values())
        lines.append(f"\n{m}: paired correct (shout on shouted, none on its normal twin) {ok}/{len(by)}; "
                     f"gain-only normal flagged as shout {gfp}/{len(by)}")
    skipped = [r for r in rows if "skipped" in r]
    lines.append(f"\nskipped pairs: {len(skipped)} {[r['pair'] for r in skipped]}")
    att = [r for r in rows if r.get("common_attenuation_db") and r.get("mode") == "uncalibrated" and r["set"] == "sne_normal"]
    lines.append(f"pairs attenuated to avoid clipping: {len(att)}; gain applied to normal (dB): "
                 f"{sorted(r['gain_db'] for r in rows if r.get('set') == 'sne_normal' and r.get('mode') == 'uncalibrated')}")
    open(out / "report.md", "w").write("\n".join(lines) + "\n")
    print("\n".join(lines)); print(f"\n-> {out}")


if __name__ == "__main__":
    main()
