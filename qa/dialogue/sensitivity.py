"""Count conflicting grades on exact repeated replies, treating every conflict as ambiguous."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

def read(path):
    return json.loads(path.read_text())
def save(path,value):
    path.write_text(json.dumps(value,indent=2,ensure_ascii=False)+"\n")

def main(root,versions):
    groups=defaultdict(list)
    for version in versions:
        path=root/version
        decoded={r["id"]:r for r in read(path/"decoded-audited.json")}
        intended=read(path/"scoring-key-audited.json")
        for file in sorted((path/"judge-audited").glob("*.json")):
            batch=read(file)
            answers={r["id"]:r["reading"] for r in batch["answers"]}
            for e in batch["payload"]:
                identity=json.dumps([e["prior_dialogue"],e["latest_line"],e["reply"],sorted([e["reading_A"],e["reading_B"]])],sort_keys=True,ensure_ascii=False)
                answer=answers[e["id"]]
                resolved=e["reading_"+answer] if answer in ("A","B") else answer
                row=decoded[e["id"]]
                groups[identity].append(dict(version=version,id=e["id"],case=row["case"],condition=row["condition"],
                    dataset=row["dataset"],intended_reading=e["reading_"+intended[e["id"]]],selected_reading=resolved,original_result=row["reading"]))
    duplicates={k:rows for k,rows in groups.items() if len(rows)>1}
    conflicts={k:rows for k,rows in duplicates.items() if len({r["selected_reading"] for r in rows})>1}
    adjusted=defaultdict(Counter)
    for identity,rows in groups.items():
        for r in rows:
            result="ambiguous_duplicate" if identity in conflicts else r["original_result"]
            adjusted[" ".join([r["version"],r["dataset"],r["condition"]])][result]+=1
    ranges=defaultdict(lambda: [0,0])
    margins=defaultdict(lambda: [0,0])
    for rows in groups.values():
        choices={r["selected_reading"] for r in rows}
        partitions=defaultdict(list)
        for r in rows:
            partitions[" ".join([r["version"],r["dataset"],r["condition"]])].append(r)
        for part,trial_rows in partitions.items():
            hits=[sum(r["intended_reading"]==choice for r in trial_rows) for choice in choices]
            ranges[part][0]+=min(hits)
            ranges[part][1]+=max(hits)
        for version,dataset in {(r["version"],r["dataset"]) for r in rows}:
            sample=[r for r in rows if r["version"]==version and r["dataset"]==dataset]
            for comparator in ("text","swapped"):
                effects=[]
                for choice in choices:
                    hits=Counter(r["condition"] for r in sample if r["intended_reading"]==choice)
                    effects.append(hits["correct"]-hits[comparator])
                margin=margins[f"{version} {dataset} correct minus {comparator}"]
                margin[0]+=min(effects)
                margin[1]+=max(effects)
    out={"scope":versions,"total_rows":sum(map(len,groups.values())),"unique_inputs":len(groups),"duplicate_groups":len(duplicates),
         "inconsistent_groups":len(conflicts),"inconsistent_rows":sum(map(len,conflicts.values())),
         "adjusted":dict(adjusted),"consistent_target_range":dict(ranges),"consistent_correct_margin_range":dict(sorted(margins.items())),"inconsistent_examples":[{"identity":json.loads(k),"ratings":rows} for k,rows in conflicts.items()]}
    save(root/("grade-consistency-"+str(len(versions))+"-versions.json"),out)
    print(out['total_rows'],'ratings,',len(duplicates),'duplicate groups,',len(conflicts),'conflicting,',out['inconsistent_rows'],'affected rows')
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("versions",nargs="+")
    main(Path(__file__).resolve().parent,p.parse_args().versions)
