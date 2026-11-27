"""Freeze public dialogue cases, ground word spans in ASR and render shipping cue blocks."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import wave

import pyarrow.parquet as pq


def read(path):
    return json.loads(path.read_text())


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def cohort(cache, frozen):
    stress = pq.read_table(cache/"dl-stress/test.parquet", columns=["transcription_id","transcription","interpretation_id","possible_answers","label"]).to_pylist()
    mustard = {r["file"]:r for r in pq.read_table(cache/"dl-mustard/test.parquet", columns=["file","speaker","utterance","context","context_speakers","label"]).to_pylist()}
    rows = []
    for pair in frozen["stresstest_pairs"]["test"][:8]:
        matches = [(i,r) for i,r in enumerate(stress) if r["transcription_id"] == pair]
        assert len(matches) == 2 and matches[0][1]["transcription"] == matches[1][1]["transcription"]
        members = []
        for i,r in matches:
            gold = r["possible_answers"][r["label"]]
            members.append(dict(key="st:" + pair + ":" + str(r["interpretation_id"]), group=pair, dataset="StressTest",
                wav="st-" + str(i), text=r["transcription"], history=[], gold=gold,
                other=next(k for k in r["possible_answers"] if k != gold)))
        for n in range(2):
            rows.append(dict(members[n], swapped=members[1-n]["key"]))
    sets = [[file for file in frozen["mustard_files"]["test"] if bool(mustard[file]["label"]) == flag][:4] for flag in (False,True)]
    assert len(sets[0]) == len(sets[1]) == 4
    for n,files in enumerate(sets):
        for i,file in enumerate(files):
            r = mustard[file]
            rows.append(dict(key="mu:"+file, group=file, dataset="MUStARD", swapped="mu:"+sets[1-n][i],
                             wav="mu-"+Path(file).stem, text=r["utterance"], speaker=r["speaker"],
                             history=[{"speaker":s,"line":t} for s,t in zip(r["context_speakers"],r["context"])],
                             gold="sarcastic" if n else "sincere",other="sincere" if n else "sarcastic"))
    assert len({r["key"] for r in rows}) == 24
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--voice-evals", type=Path, required=True)
    parser.add_argument("--cache", type=Path, default=Path.home()/"Library/Caches/Pitch/meaning-eval")
    parser.add_argument("--shipping", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--aligner", type=Path, default=Path.home()/"Library/Application Support/Pitch/align/bin/pitch-align")
    args=parser.parse_args()
    out=args.out; out.mkdir(parents=True,exist_ok=True)
    snapshot = tempfile.TemporaryDirectory(prefix="pitch-baseline-source-")
    plugin = Path(snapshot.name)
    revision = subprocess.check_output(["git","-C",args.shipping,"rev-parse","526bfaf"], text=True).strip()
    for name in ("pitch.py", "conversation.py", "personal_reference.py"):
        (plugin/name).write_bytes(subprocess.check_output(["git","-C",args.shipping,"show",f"{revision}:plugin/{name}"]))
    files = [plugin/"pitch.py",plugin/"conversation.py",args.voice_evals/"holdout.json",
             args.voice_evals/"results/cues.json",args.voice_evals/"results/meaning.json",args.aligner]
    hashes = {p.name:sha(p) for p in files}
    sys.path.insert(0,str(plugin))
    import pitch
    import conversation
    frozen = read(args.voice_evals/"holdout.json")
    for source,folder in (("stresstest","dl-stress"),("mustard","dl-mustard")):
        assert sha(args.cache/folder/"test.parquet") == frozen["sources"][source]["parquet_sha256"]
    rows=cohort(args.cache,frozen)
    save(out/"cohort.json",rows)
    base=read(args.voice_evals/"results/cues.json")["cues"]
    raw=read(args.voice_evals/"results/meaning.json")["cues"]
    def align(row):
        path=args.cache/"wav"/(row["wav"]+".wav")
        result = subprocess.run([args.aligner,path], text=True, capture_output=True, timeout=150, check=True)
        words=json.loads(result.stdout)["words"]
        with wave.open(str(path)) as f:
            duration=f.getnframes()/f.getframerate()
        return row["key"], {"words":words,"wavSha256":sha(path),"duration":duration}
    if (out/"alignments.json").exists():
        aligned=read(out/"alignments.json")
    else:
        with ThreadPoolExecutor(2) as pool:
            aligned=dict(pool.map(align,rows))
        save(out/"alignments.json",aligned)
    cases=[]
    for row in rows:
        variants={"text":{"context":"","events":[]}}
        for condition, donor in (("correct",row["key"]),("swapped",row["swapped"])):
            audio=aligned[donor]
            events=deepcopy(base[donor]["cues"])+conversation.windows(raw[donor]["raw"],audio["duration"])
            for event in events:
                for k in ("afterWord","beforeWord","words","betweenWords","takeWords"):
                    event.pop(k,None)
                event["recording"]=1
            pitch.word_positions(audio["words"],row["text"],events,0)
            variants[condition]={"context":pitch.context(events) if events else "", "events":events,"donor":donor}
        cases.append(dict(row,variants=variants))
    assert hashes == {p.name:sha(p) for p in files}, "Shipping implementation changed during preparation"
    # The shipping emitter iterates a set of field names. Python's hash seed can
    # change JSON key order without changing a cue. Preserve byte-exact strings
    # that actually went to completed respondent batches when replaying a run.
    by_key = {row["key"]:row for row in cases}
    if (out/"condition-key.json").exists():
        condition_key = read(out/"condition-key.json")
        for path in sorted((out/"reply").glob("*.json")):
            batch = read(path)
            marker = "match by ID):\n"
            notes = json.loads(batch["system"].split(marker,1)[1]) if marker in batch["system"] else {}
            for request in batch["payload"]:
                identifier = request["id"]
                mapping = condition_key[identifier]
                variant = by_key[mapping["case"]]["variants"][mapping["condition"]]
                delivered = notes.get(identifier, "")
                expected = variant["context"]
                if delivered != expected:
                    left = expected.index("[{")
                    right = delivered.index("[{")
                    assert expected[:left] == delivered[:right] and json.loads(expected[left:]) == json.loads(delivered[right:])
                    variant["context"] = delivered
    save(out/"cases.json",cases)
    save(out/"sources.json",{"source_revision":revision,"sha256":hashes,"cohort_sha256":sha(out/"cohort.json"),"mode":"shipping voice readings and conservative word anchors"})
    print("Frozen",len(cases),"public recordings")


if __name__=="__main__": main()
