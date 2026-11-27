"""Metadata-only cohort selection, independent of audio, cues and model responses."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re
import pyarrow.parquet as pq

SALT = "Pitch/explicit-check-one-word/2026-11-27/v1"
PARQUET = "204d9a605ecd94d4913158d4264ff149fdab4de5ae532e5c3a65034bee9a4e96"
def token(text):
    return re.sub(r"^\W+|\W+$","",text.casefold()).replace("’","'")
def rank(v):
    return hashlib.sha256((SALT+"\0"+v).encode()).hexdigest()
def freeze(parquet,prior):
    if hashlib.sha256(parquet.read_bytes()).hexdigest()!=PARQUET:raise ValueError("dataset mismatch")
    old=json.loads(prior.read_text())
    exclude=set(old["stresstest_pairs"]["dev"]+old["stresstest_pairs"]["test"])
    rows=pq.read_table(parquet,columns=["transcription_id","interpretation_id","metadata","transcription","stress_pattern"]).to_pylist()
    groups=defaultdict(list)
    for i,r in enumerate(rows):
        groups[r["transcription_id"]].append((i,r))
    eligible=[]
    for pair,takes in groups.items():
        if pair in exclude or len(takes)!=2:continue
        (a,ra),(b,rb)=takes
        if ra["transcription"]!=rb["transcription"]:continue
        words=[token(w) for w in ra["transcription"].split()]
        labels=[]
        for _,r in takes:
            ann=r["stress_pattern"]
            if r["metadata"]["voice_name"]!="actor" or len(ann["indices"])!=1 or len(ann["words"])!=1:break
            idx=ann["indices"][0]; gold=token(ann["words"][0])
            if not (0<=idx<len(words) and gold==words[idx] and words.count(gold)==1):break
            labels.append(gold)
        if len(set(labels))!=2:continue
        eligible.append((rank(pair),pair,ra["transcription"],takes,labels))
    seen=set(); selected=[]
    for _,pair,text,takes,labels in sorted(eligible):
        if text.casefold() in seen:continue
        seen.add(text.casefold())
        selected.append({"pair":pair,"text":text,"takes":[{"row":i,"key":r["interpretation_id"],"gold":w}
            for (i,r),w in zip(takes,labels)]})
        if len(selected)==10:break
    assert len(selected)==10
    return {"salt":SALT,"parquet_sha256":PARQUET,"previous_holdout_sha256":hashlib.sha256(prior.read_bytes()).hexdigest(),
            "excluded_pair_ids":sorted(exclude),"eligible_pairs":len(eligible),"pairs":selected}
if __name__=="__main__":
    parser=argparse.ArgumentParser()
    for key in ["parquet","prior","out"]:parser.add_argument(key,type=Path)
    args=parser.parse_args(); args.out.write_text(json.dumps(freeze(args.parquet,args.prior),indent=2)+"\n")
