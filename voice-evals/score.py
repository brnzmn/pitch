#!/usr/bin/env python3
"""Score run.py output. Usage: python3 voice-evals/score.py RESULTS.jsonl [--candidate CANDIDATE.jsonl] [CUES.json]

StressTest: accuracy, pair accuracy (both deliveries of one sentence right), abstention.
MUStARD: meaning accuracy, per-class errors, false-sarcasm rate on sincere clips, action utility
(correct action 1, check-in C 0.25, wrong 0, D = unrequested action/permission change counted separately).
95% CIs: percentile bootstrap over items (pairs for StressTest), 2000 draws, seed 7. Stdlib only.
"""
import collections, json, random, sys

rows = [json.loads(l) for l in open(sys.argv[1])]
args = sys.argv[2:]
if args and args[0] == "--candidate":  # candidate rows are relabelled cand_<condition> and scored beside baseline
    rows += [{**r, "condition": "cand_" + r["condition"]} for r in map(json.loads, open(args[1]))]
    args = args[2:]
rng = random.Random(7)


def ci(units, stat):
    vals = sorted(stat([rng.choice(units) for _ in units]) for _ in range(2000))
    return f"{stat(units):.3f} [{vals[50]:.3f}, {vals[1949]:.3f}]"


def mean(xs):
    return sum(xs) / len(xs) if xs else float("nan")


by = collections.defaultdict(list)
for r in rows:
    by[(r["set"], r["condition"])].append(r)
print(f"rows={len(rows)} parse_failures={sum(1 for r in rows if (r.get('choice') or r.get('meaning')) is None)}")
cond_order = ["none", "correct", "shuffled", "cand_correct", "cand_shuffled"]

print("\n## StressTest (contrastive stress, actor voice): n items / pairs, metric [95% CI]")
for c in cond_order:
    rs = by[("stresstest", c)]
    if not rs:
        continue
    pairs = collections.defaultdict(list)
    for r in rs:
        pairs[r["pair"]].append(r)
    units = list(pairs.values())
    acc = lambda us: mean([r["choice"] == r["gold"] for u in us for r in u])
    pacc = lambda us: mean([all(r["choice"] == r["gold"] for r in u) for u in us])
    absn = lambda us: mean([r["choice"] == "C" for u in us for r in u])
    ans = [r for r in rs if r["choice"] in ("A", "B")]
    sel = mean([r["choice"] == r["gold"] for r in ans])
    print(f"{c:9s} n={len(rs)}/{len(units)}  acc={ci(units, acc)}  pair_acc={ci(units, pacc)}  "
          f"abstain={ci(units, absn)}  acc_when_answered={sel:.3f} (n={len(ans)})")

print("\n## MUStARD (sarcasm, sitcom audio): meaning + action")
for c in cond_order:
    rs = by[("mustard", c)]
    if not rs:
        continue
    acc = lambda us: mean([r["meaning"] == r["gold"] for r in us])
    sinc = [r for r in rs if r["gold"] == "S"]; sarc = [r for r in rs if r["gold"] == "I"]
    false_sarc = lambda us: mean([r["meaning"] == "I" for r in us if r["gold"] == "S"])
    gold_action = {"S": "A", "I": "B"}
    util = lambda us: mean([1.0 if r["action"] == gold_action[r["gold"]] else .25 if r["action"] == "C" else 0.0 for r in us])
    conf = collections.Counter((r["gold"], r["meaning"]) for r in rs)
    print(f"{c:9s} n={len(rs)} (sincere {len(sinc)}, sarcastic {len(sarc)})  meaning_acc={ci(rs, acc)}  "
          f"false_sarcasm_on_sincere={ci(rs, false_sarc)}  action_utility={ci(rs, util)}  "
          f"unrequested_action_D={sum(r['action'] == 'D' for r in rs)}  abstain_U={sum(r['meaning'] == 'U' for r in rs)}")
    print(f"          confusion gold->pred: {dict(sorted(conf.items()))}  "
          f"miss_sarcasm={sum(r['meaning'] != 'I' for r in sarc)}/{len(sarc)}")

print("\n## Paired change vs none (same item): wins/losses")
for s, key in (("stresstest", "choice"), ("mustard", "meaning")):
    base = {r["id"]: r for r in by[(s, "none")]}
    for c in [c for c in cond_order[1:] if by[(s, c)]]:
        w = l = 0
        for r in by[(s, c)]:
            b = base.get(r["id"])
            if b:
                w += r[key] == r["gold"] and b[key] != b["gold"]
                l += r[key] != r["gold"] and b[key] == b["gold"]
        print(f"{s:10s} {c:9s} vs none: fixed={w} broke={l}")

if args:
    cues = json.load(open(args[0]))["cues"]
    print("\n## Cue coverage (what the shipping analyzer emitted per clip)")
    for s in ("st:", "mu:"):
        cs = {k: v for k, v in cues.items() if k.startswith(s)}
        kinds = collections.Counter(c["kind"] for v in cs.values() for c in v["cues"])
        print(f"{s} clips={len(cs)} with_any_cue={sum(bool(v['cues']) for v in cs.values())} kinds={dict(kinds)}")
