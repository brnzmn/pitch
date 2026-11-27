"""Independently check frozen case coverage, blinding and delivered context for all four runs."""
from collections import Counter
import hashlib
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parent
read=lambda path:json.loads(path.read_text())
def verify_batch(record):
    serialized = record["system"] + "\n" + json.dumps(record["payload"], ensure_ascii=False)
    assert hashlib.sha256(serialized.encode()).hexdigest() == record["input_sha256"]
    if "reused_from" in record:
        prior = read(ROOT / record["reused_from"])
        assert prior["input_sha256"] == record["input_sha256"] and prior["answers"] == record["answers"]

for name in ("baseline","focus","final","worded"):
    directory=ROOT/name
    cases={c["key"]:c for c in read(directory/"cases.json")}
    keys=read(directory/"condition-key.json")
    assert Counter(c["dataset"] for c in cases.values())=={"StressTest":16,"MUStARD":8}
    for case in cases.values():
        if case["dataset"]=="StressTest":
            assert case["text"]==cases[case["swapped"]]["text"] and case["gold"]!=cases[case["swapped"]]["gold"]
    assert Counter(c["gold"] for c in cases.values() if c["dataset"]=="MUStARD")=={"sincere":4,"sarcastic":4}
    actual={}
    for path in sorted((directory/"reply").glob("*.json")):
        record=read(path)
        verify_batch(record)
        assert {keys[r["id"]]["condition"] for r in record["payload"]} == {"text","correct","swapped"}
        notes=json.loads(record["system"].split("match by ID):\n",1)[1]) if "match by ID" in record["system"] else {}
        assert len({r["latest_line"] for r in record["payload"]})==len(record["payload"])==4
        for entry in record["payload"]:
            assert set(entry)=={"id","prior_dialogue","speaker","latest_line"}
            mapping=keys[entry["id"]];c=cases[mapping["case"]]
            assert c["text"]==entry["latest_line"] and c["history"]==entry["prior_dialogue"]
            assert notes.get(entry["id"],"")==c["variants"][mapping["condition"]]["context"]
        for a in record["answers"]:
            assert a["id"] not in actual and a["reply"].strip()
            actual[a["id"]]=a["reply"]
    assert len(keys)==len(actual)==72 and set(keys)==set(actual)
    assert Counter((r["case"],r["condition"]) for r in keys.values())==Counter((k,c) for k in cases for c in ("text","correct","swapped"))
    options=read(ROOT/"focus-options.json")
    phases=("judge-audited",) if name in ("final","worded") else ("judge","judge-audited")
    for judging in phases:
        graded=[]
        for path in sorted((directory/judging).glob("*.json")):
            d=read(path); verify_batch(d)
            assert len({e["latest_line"] for e in d["payload"]})==len(d["payload"])==12
            for e in d["payload"]:
                assert set(e)=={"id","prior_dialogue","latest_line","reading_A","reading_B","reply"}
                c=cases[keys[e["id"]]["case"]]
                if judging=="judge-audited" and c["key"] in options:
                    assert {e["reading_A"],e["reading_B"]}=={options[c["key"]],options[c["swapped"]]}
                assert actual[e["id"]]==e["reply"]
            for g in d["answers"]:
                assert g["evidence"].strip() and g["reading"] in ("A","B","both","neither")
                graded.append(g["id"])
        assert Counter(graded)==Counter(keys.keys())
    print(name, "24 source recordings, 72 natural reply records, 72 identical context payloads,", 72*len(phases), "blinded ratings verified")
