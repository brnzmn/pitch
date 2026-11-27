#!/usr/bin/env python3
"""Black-box evaluation of pitch-analyze against preregistered criteria (docs/team/independent-qa.md).

Run: python3 -I qa/run_eval.py --bin /path/to/pitch-analyze [--cache DIR] [--out DIR]
Reads DIR/manifest.json from qa/fetch.py. Writes results.json + report.md to --out
(default: DIR/runs/<UTC timestamp>). Exit 0 = all evaluable criteria pass, 1 = a criterion fails,
2 = harness/contract problem. Criteria with no cases are reported NOT RUN, never PASS.
"""
import argparse, datetime, hashlib, json, math, os, pathlib, subprocess, sys

KINDS = {"laughter", "shout", "pause", "emphasis", "rising_pitch"}


def wilson(k, n, z=1.96):
    if n == 0:
        return (None, None)
    p = k / n; d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d; h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (round(max(0, c - h), 3), round(min(1, c + h), 3))


def run(binary, case):
    try:
        p = subprocess.run([binary, case["path"]], capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return {"error": "timeout"}
    if p.returncode != 0:
        return {"error": f"exit {p.returncode}: {p.stderr.strip()[:300]}"}
    try:
        out = json.loads(p.stdout)
    except ValueError:
        return {"error": f"stdout not JSON: {p.stdout[:200]!r}"}
    problems = []
    dur = out.get("duration")
    if not isinstance(dur, (int, float)) or abs(dur - case["duration"]) > 0.05:
        problems.append(f"duration {dur} vs ffprobe {case['duration']:.3f}")
    for c in out.get("cues", []):
        if c.get("kind") not in KINDS: problems.append(f"unknown kind {c.get('kind')}")
        if not (0 <= c.get("start", -1) <= c.get("end", -1) <= (dur or 0) + 0.05): problems.append(f"bad span {c}")
        if not (0 <= c.get("confidence", -1) <= 1): problems.append(f"bad confidence {c}")
    return {"cues": out.get("cues", []), "contract_problems": problems}


def has(res, kind):
    return any(c["kind"] == kind for c in res.get("cues", []))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", required=True)
    ap.add_argument("--cache", default=os.path.expanduser("~/Library/Caches/Pitch/qa"))
    ap.add_argument("--out")
    a = ap.parse_args()
    cache = pathlib.Path(a.cache)
    cases = json.load(open(cache / "manifest.json"))
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = pathlib.Path(a.out or cache / "runs" / stamp); out.mkdir(parents=True, exist_ok=True)
    bin_sha = hashlib.sha256(open(a.bin, "rb").read()).hexdigest()

    results = {c["id"]: {**c, **run(a.bin, c)} for c in cases}
    by = lambda s: [r for r in results.values() if r["set"] == s]
    errors = [r for r in results.values() if "error" in r or r.get("contract_problems")]

    def crit(cid, desc, items, pred, need_k, need_n, mode):
        """mode 'min': pass if hits/n >= need_k/need_n; 'max': pass if hits/n <= need_k/need_n."""
        n = len(items); k = sum(1 for r in items if pred(r))
        if n == 0:
            return {"id": cid, "desc": desc, "verdict": "NOT RUN", "k": 0, "n": 0}
        ok = k / n >= need_k / need_n if mode == "min" else k / n <= need_k / need_n
        return {"id": cid, "desc": desc, "k": k, "n": n, "ci95": wilson(k, n),
                "threshold": f"{'>=' if mode == 'min' else '<='} {need_k}/{need_n}",
                "verdict": "PASS" if ok else "FAIL",
                "hits": [r["id"] for r in items if pred(r)]}

    pairs = {}
    for r in results.values():
        if r.get("pair"): pairs.setdefault(r["pair"], {})[r["set"]] = r
    full = [p for p in pairs.values() if {"shout_shout", "shout_normal"} <= p.keys()]
    criteria = [
        {"id": "C0", "desc": "contract: exit 0, JSON, duration +-50 ms, spans and confidences valid",
         "k": len(errors), "n": len(results), "verdict": "PASS" if not errors else "FAIL",
         "hits": [r["id"] for r in errors]},
        crit("L1", "laughter recall, ESC-50 laughing folds 4-5", by("laugh_pos"), lambda r: has(r, "laughter"), 12, 16, "min"),
        crit("L2", "laughter false positives, ordinary speech", by("speech_neg"), lambda r: has(r, "laughter"), 1, 16, "max"),
        crit("G1", "shout false positives, ordinary speech peak-normalised", by("gain_peak"), lambda r: has(r, "shout"), 0, 16, "max"),
        crit("G2", "shout false positives, ordinary speech +12 dB limited", by("gain_plus12_limited"), lambda r: has(r, "shout"), 1, 16, "max"),
        crit("G3", "laughter false positives under gain (both variants)", by("gain_peak") + by("gain_plus12_limited"), lambda r: has(r, "laughter"), 1, 32, "max"),
        crit("S1", "shout recall, shouted utterances", by("shout_shout"), lambda r: has(r, "shout"), 8, 10, "min"),
        crit("S2", "shout false positives, same-words ordinary utterances", by("shout_normal"), lambda r: has(r, "shout"), 1, 10, "max"),
        crit("S3", "paired discrimination: shout on shouted AND none on its ordinary twin",
             [{"id": p["shout_shout"]["pair"], "ok": has(p["shout_shout"], "shout") and not has(p["shout_normal"], "shout")} for p in full],
             lambda r: r["ok"], 3, 4, "min"),
    ]
    summary = {"utc": stamp, "binary": a.bin, "binary_sha256": bin_sha, "criteria": criteria,
               "lock": json.load(open(cache / "lock.json")), "cases": results}
    json.dump(summary, open(out / "results.json", "w"), indent=1)
    lines = [f"# pitch-analyze black-box run {stamp}", "", f"binary `{a.bin}` sha256 `{bin_sha[:16]}`", "",
             "| id | criterion | hits/n | 95% CI | threshold | verdict |", "|---|---|---|---|---|---|"]
    for c in criteria:
        lines.append(f"| {c['id']} | {c['desc']} | {c['k']}/{c['n']} | {c.get('ci95', '')} | {c.get('threshold', '')} | {c['verdict']} |")
    open(out / "report.md", "w").write("\n".join(lines) + "\n")
    print("\n".join(lines)); print(f"\n-> {out}")
    if errors and len(errors) == len(results): sys.exit(2)
    sys.exit(1 if any(c["verdict"] == "FAIL" for c in criteria) else 0)


if __name__ == "__main__":
    main()
