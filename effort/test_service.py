"""Exercise the installed command, warm-worker concurrency, and per-call calibration."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import tempfile


def test(audio, reference):
    source = Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory(prefix="pe-",dir="/private/tmp") as tmp:
        home = Path(tmp) / "effort"
        env = dict(os.environ, PITCH_EFFORT_HOME=str(home))
        for _ in range(2):
            subprocess.run(["python3","-B",str(source/"setup.py")],env=env,check=True,capture_output=True)
        exe = home / "bin/pitch-effort"
        try:
            def score(ref):
                data = subprocess.check_output([exe,audio],env=dict(env,PITCH_NEUTRAL_REFERENCE=ref),timeout=60)
                return json.loads(data)
            with ThreadPoolExecutor(max_workers=3) as pool:
                results = list(pool.map(score, [str(reference), "", str(reference)]))
            assert results[0] == results[2]
            assert results[0]["status"] == "ok" and any(c["kind"]=="shout" for c in results[0]["cues"])
            assert results[1]["status"] == "missing_normal_reference" and not results[1]["cues"]
            assert len(tuple((home/"run").glob("*.sock"))) == 1
            assert len(tuple((home/"releases").iterdir())) == 1
        finally:
            subprocess.run([exe,"--stop"],env=env,check=True,capture_output=True)
    print("PASS: idempotent install, shared worker, concurrent calls, explicit calibration and abstention")


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shouted_audio",type=Path)
    parser.add_argument("same_speaker_normal",type=Path)
    args=parser.parse_args()
    test(args.shouted_audio.resolve(),args.same_speaker_normal.resolve())
