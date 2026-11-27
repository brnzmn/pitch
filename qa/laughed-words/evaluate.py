"""Replay the frozen clip-level laughter comparison against the public Buckeye WAVs."""
import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import importlib.util
import json
from pathlib import Path


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def classify(windows):
    return any(w["reliability"] in ("ok", "short") and w["laughter"] >= 0.5 for w in windows)


def run(cache, meaning, benchmark):
    source = meaning / "lib/reader.py"
    spec = importlib.util.spec_from_file_location("pitch_meaning_reader", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    reader = module.Reader(meaning / "model")
    with benchmark.open() as stream:
        manifest = list(csv.DictReader(stream))
    expected = {("comparison", "mixed"): 17, ("comparison", "laugh"): 24, ("comparison", "speech"): 24,
                ("held_out", "mixed"): 7, ("held_out", "laugh"): 48, ("held_out", "speech"): 48}
    assert Counter((r["partition"], r["class"]) for r in manifest) == expected
    assert len({r["sha256"] for r in manifest}) == len(manifest)
    stats = defaultdict(Counter)
    output = []
    pin = None
    for row in manifest:
        part, kind, index = row["partition"], row["class"], int(row["row"])
        directory = cache if part == "comparison" else cache / "validation"
        path = directory / f"{kind}_{index}.wav"
        digest = sha256(path)
        if digest != row["sha256"]:
            raise RuntimeError(f"Public audio checksum differs for {part} row {index}")
        x, rate = module.load_wav(path)
        prediction = reader.analyze(x, rate)
        if prediction["truncated"]:
            raise ValueError(f"Incomplete analysis for row {index}")
        windows = prediction["windows"]
        if any(w["reliability"] not in ("ok", "short", "no_voicing", "too_short") for w in windows):
            raise ValueError(f"Unexpected reliability value for row {index}")
        pipecat = classify(windows)
        zencastr = {"0": False, "1": True}[row["zencastr"]]
        stats[part, kind].update(examined=1, pipecat=pipecat, zencastr=zencastr,
                                 either=pipecat or zencastr, pipecat_only=pipecat and not zencastr,
                                 zencastr_only=zencastr and not pipecat,
                                 no_eligible_window=not any(w["reliability"] in ("ok", "short") for w in windows))
        output.append({"partition": part, "class": kind, "row": index, "sha256": digest,
                       "pipecat": pipecat, "zencastr": zencastr, "either": pipecat or zencastr})
        if pin is None:
            pin = prediction["model"]
        elif pin != prediction["model"]:
            raise ValueError("Voice Reader model changed during evaluation")
    return {"unit": "entire public clip",
            "decision": "Any eligible Pipecat window at or above 0.5; union with frozen high-precision Zencastr event.",
            "benchmark_sha256": sha256(benchmark), "reader_source_sha256": sha256(source),
            "reader_features_sha256": sha256(meaning / "lib/whisper_features.py"), "pipecat_model": pin,
            "counts": {p: {k: dict(stats[p,k]) for k in ("mixed","laugh","speech")}
                       for p in ("comparison","held_out")}, "rows": output}


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True,
                        help="comparison class_row.wav files at root, held-out files under validation/")
    parser.add_argument("--meaning", type=Path, default=Path.home()/"Library/Application Support/Pitch/meaning")
    parser.add_argument("--benchmark", type=Path, default=root/"laugh/benchmark.csv")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = run(args.cache, args.meaning, args.benchmark)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report["counts"], indent=2))
