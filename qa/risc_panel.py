#!/usr/bin/env python3
"""QA RISC panel: fetch (HTTP range reads, zip CRC-checked), then score through the frozen effort head.

Fetch: python3 -I qa/risc_panel.py fetch --out DIR
Score: python3 -I qa/risc_panel.py score --out DIR --python VENV_PY --scorer .../speech/effort/score.py --model-sha SHA
Panel (pre-reserved, do not change): speakers f2 f3 f10 f12 m2 m3 m10 m12; test sentences 16 22 32 42 in
normal and shout; same-speaker normal 13 as reference. Gain-only = the normal take scaled to the shouted twin's
RMS; if that would exceed 0.98 peak, all three variants are attenuated by the same factor.
Modes: with reference, and no reference ("" -> scorer reports missing_normal_reference).
Gate (frozen): sensitivity >= 80% on shouted, false positives <= 10% on normal and on gain-only.
"""
import argparse, array, hashlib, io, json, math, os, pathlib, subprocess, sys, time, urllib.request, wave, zipfile

URL = "https://t-fukumori.net/t-fukumori-web/corpus/RISC/RISC.zip"
SIZE = 310717776
SPEAKERS = ("f2", "f3", "f10", "f12", "m2", "m3", "m10", "m12")
TESTS = (16, 22, 32, 42)
REF = 13
PEAK = 0.98


class Ranged(io.RawIOBase):
    def __init__(self): self.pos = 0
    def seekable(self): return True
    def readable(self): return True
    def tell(self): return self.pos
    def seek(self, off, whence=0):
        self.pos = [0, self.pos, SIZE][whence] + off; return self.pos
    def readinto(self, b):
        n = min(len(b), SIZE - self.pos)
        if n <= 0: return 0
        req = urllib.request.Request(URL, headers={"Range": f"bytes={self.pos}-{self.pos + n - 1}"})
        for i in range(5):
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    assert r.status == 206, "server ignored Range"
                    data = r.read()
                if len(data) == n: break
            except (OSError, AssertionError):
                if i == 4: raise
            time.sleep(1 + i)
        b[:n] = data; self.pos += n; return n


def name(spk, mode, i):
    return f"RISC/speech/{mode}/{spk}/{spk}_{mode[0]}_{i:02}.wav"


def fetch(out):
    raw = out / "raw"; raw.mkdir(parents=True, exist_ok=True)
    z = zipfile.ZipFile(io.BufferedReader(Ranged(), 1 << 20))
    lock = {"url": URL, "archive_bytes": SIZE, "members": {}}
    for s in SPEAKERS:
        for mode, i in [("normal", REF)] + [(m, t) for t in TESTS for m in ("normal", "shout")]:
            m = name(s, mode, i); dst = raw / pathlib.Path(m).name
            if not dst.exists():
                dst.write_bytes(z.read(m))  # zipfile raises BadZipFile on CRC mismatch
            lock["members"][m] = {"crc32": f"{z.getinfo(m).CRC:08x}", "sha256": hashlib.sha256(dst.read_bytes()).hexdigest()}
    (out / "lock.json").write_text(json.dumps(lock, indent=1))
    print(f"{len(lock['members'])} panel files -> {raw}")


def read(p):
    with wave.open(str(p)) as w:
        ch, sw, rate = w.getnchannels(), w.getsampwidth(), w.getframerate()
        assert sw == 2, f"{p}: {sw * 8}-bit"
        s = array.array("h", w.readframes(w.getnframes()))
    if ch > 1: s = array.array("h", s[0::ch])  # first channel
    return rate, ch, s


def write(p, rate, s):
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(s.tobytes())


def stats(s):
    return max(abs(x) for x in s) / 32768, math.sqrt(sum(x * x for x in s) / len(s)) / 32768


def db(x): return round(20 * math.log10(x), 2)


def prepare(out):
    raw, gen = out / "raw", out / "gen"; gen.mkdir(exist_ok=True)
    cases, notes = [], []
    for s in SPEAKERS:
        rate, ch, r = read(raw / f"{s}_n_{REF:02}.wav"); ref = gen / f"{s}_ref_n{REF}.wav"; write(ref, rate, r)
        for t in TESTS:
            rn, _, n = read(raw / f"{s}_n_{t:02}.wav"); rs, _, sh = read(raw / f"{s}_s_{t:02}.wav"); assert rn == rs
            (pn, qn), (ps, qs) = stats(n), stats(sh)
            if ps >= 0.999 or pn >= 0.999:
                notes.append(f"{s}_{t}: source clips (normal peak {pn:.3f}, shout peak {ps:.3f}); scored as-is")
            g = qs / qn; att = min(1.0, PEAK / (pn * g))
            meta = {"speaker": s, "sentence": t, "gain_db": db(g), "common_atten_db": db(att), "channels": ch,
                    "shout_peak": round(ps, 3), "rate": rn}
            for v, src, k in (("normal", n, att), ("shout", sh, att), ("gain_only", n, g * att)):
                p = gen / f"{s}_{t}_{v}.wav"
                write(p, rn, array.array("h", (max(-32768, min(32767, round(x * k))) for x in src)))
                cases.append({**meta, "variant": v, "audio": str(p), "reference": str(ref)})
    return cases, notes


def score(a):
    out = pathlib.Path(a.out)
    got = hashlib.sha256(pathlib.Path(a.scorer).with_name("head.npz").read_bytes()).hexdigest()
    if got != a.model_sha: sys.exit(f"model hash {got} != expected {a.model_sha}")
    cases, notes = prepare(out)
    reqs = [(c, "ref", c["reference"]) for c in cases] + [(c, "noref", "") for c in cases]
    t0 = time.monotonic()
    p = subprocess.Popen([a.python, "-B", a.scorer, "--serve"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         text=True, cwd=str(pathlib.Path(a.scorer).parent))
    t_ready = None; rows = []
    for c, mode, ref in reqs:
        t = time.monotonic()
        p.stdin.write(json.dumps({"audio": c["audio"], "reference": ref}) + "\n"); p.stdin.flush()
        ans = json.loads(p.stdout.readline()); dt = time.monotonic() - t
        t_ready = t_ready or dt
        rows.append({**c, "mode": mode, "answer": ans, "seconds": round(dt, 3),
                     "shout": bool(ans.get("cues")), "audio_s": ans.get("duration")})
    p.stdin.close(); p.wait()
    total = time.monotonic() - t0
    lines = [f"# RISC panel, frozen head sha256 {a.model_sha}", ""]
    for mode in ("ref", "noref"):
        R = [r for r in rows if r["mode"] == mode]
        def k(v): return sum(r["shout"] for r in R if r["variant"] == v), sum(r["variant"] == v for r in R)
        (tp, ns), (fn_, nn), (fg, ng) = k("shout"), k("normal"), k("gain_only")
        status = sorted({r["answer"].get("status", r["answer"].get("error", "?")) for r in R})
        gate = tp / ns >= 0.8 and fn_ / nn <= 0.10 and fg / ng <= 0.10
        lines += [f"## mode {mode} (status {status})",
                  f"shouted: TP {tp}  FN {ns - tp}  (sensitivity {tp / ns:.1%})",
                  f"normal:  FP {fn_} TN {nn - fn_}  (FPR {fn_ / nn:.1%})",
                  f"gain-only normal: FP {fg} TN {ng - fg}  (FPR {fg / ng:.1%})",
                  f"gate (>=80% sens, <=10% FP each): {'PASS' if gate else 'FAIL'}", ""]
        lines.append("| speaker | shout hit | normal FP | gain-only FP |"); lines.append("|---|---|---|---|")
        for s in SPEAKERS:
            f = lambda v: f"{sum(r['shout'] for r in R if r['speaker'] == s and r['variant'] == v)}/4"
            lines.append(f"| {s} | {f('shout')} | {f('normal')} | {f('gain_only')} |")
        lines.append("")
    secs = [r["seconds"] for r in rows[1:]]; audio = sum(r["audio_s"] or 0 for r in rows)
    lines += [f"timing: {len(rows)} requests, total {total:.1f}s (first request incl. model warm-up {t_ready:.2f}s), "
              f"median {sorted(secs)[len(secs)//2]:.3f}s, max {max(secs):.3f}s, audio scored {audio:.0f}s, RTF {total/audio:.3f}",
              "notes: " + ("; ".join(notes) or "none")]
    (out / "results.json").write_text(json.dumps({"model_sha256": a.model_sha, "rows": rows, "notes": notes}, indent=1))
    (out / "report.md").write_text("\n".join(lines) + "\n"); print("\n".join(lines))


def replay(a):
    """Re-score known cases through the single-shot CLI (fresh process each) and compare with the panel run."""
    prior = {(r["speaker"], r["sentence"], r["variant"]): r for r in
             json.load(open(pathlib.Path(a.out) / "results.json"))["rows"] if r["mode"] == "ref"}
    ok = True
    for case in a.case:
        s, t, v = case.split(":"); r = prior[(s, int(t), v)]
        if a.tool:  # the installed tool the hook calls: `pitch-effort WAV` with PITCH_NEUTRAL_REFERENCE
            p = subprocess.run([a.tool, r["audio"]], capture_output=True, text=True, timeout=120,
                               env={**os.environ, "PITCH_NEUTRAL_REFERENCE": r["reference"]})
        else:
            p = subprocess.run([a.python, "-B", a.scorer, r["audio"], "--reference", r["reference"]],
                               capture_output=True, text=True, cwd=str(pathlib.Path(a.scorer).parent), timeout=120)
        now = json.loads(p.stdout)
        same = now.get("cues") == r["answer"].get("cues")
        ok &= same
        print(f"{case}: panel shout={r['shout']} replay shout={bool(now.get('cues'))} identical_cues={same} "
              f"{[(c['start'], c['end'], c['confidence']) for c in now.get('cues', [])]}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); sp = ap.add_subparsers(dest="cmd", required=True)
    f = sp.add_parser("fetch"); f.add_argument("--out", required=True)
    s = sp.add_parser("score")
    for k in ("--out", "--python", "--scorer", "--model-sha"): s.add_argument(k, required=True)
    rp = sp.add_parser("replay")
    for k in ("--out", "--python", "--scorer"): rp.add_argument(k, required=True)
    rp.add_argument("--case", action="append", required=True, help="speaker:sentence:variant")
    rp.add_argument("--tool", help="replay through this installed CLI instead of score.py")
    a = ap.parse_args()
    {"fetch": lambda: fetch(pathlib.Path(a.out)), "score": lambda: score(a), "replay": lambda: replay(a)}[a.cmd]()
