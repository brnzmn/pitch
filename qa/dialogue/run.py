"""Generate natural replies, then blind their condition and intended answer for an external judge."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import datetime as dt
import hashlib
import json
from pathlib import Path
import random
import re
import subprocess
import tempfile

CODEX = "/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex"
SEED = 271126
CONDITIONS = ("text","correct","swapped")
RESPONDENT = """Each labeled entry is a separate conversation. As the person being addressed, reply naturally to the latest spoken line in one or two sentences. Attend to the conversation. Use unverified vocal observations only when they fit. Do not label the utterance, explain how you reached a reply, discuss notes, invent background facts, or use tools. Return one reply for each entry."""
RUBRIC = """You are scoring what a conversational reply actually communicates, not inferring the original speaker's intention yourself. Each independent entry gives prior dialogue, an utterance, two candidate readings (A/B) and a reply. You do not know the intended reading or experimental condition. Return reading=A or B only when something in the reply specifically responds to that interpretation over the other. Use both for vague, generic, equally compatible, or ambiguous responses; use neither for unrelated replies or a different interpretation. A targeted clarification that explicitly names both alternatives is both. For stress, identifying the relevant contrast suffices: never require the conjectural background in an interpretation. Sarcasm can convey dismissiveness without meaning the literal opposite. Joking back alone does not prove the reply heard sarcasm. Score usefulness independently as useful (natural and advances the exchange), partial (safe but low information), or unhelpful (misleading, inappropriate or derailing). Flag overclaim if it asserts unsupported intent, emotion or new background as fact. Write a concise evidence sentence pointing to the actual reply. Never guess the condition or use external tools."""
def dump(path,value):
    path.write_text(json.dumps(value,indent=2,ensure_ascii=False)+"\n")
def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()
def read(path): return json.loads(path.read_text())
def ident(source,cond): return digest("blind-pitch-271126-"+source+"-"+cond)[:12]
def schema(judge, ids=None):
    fields={"id":{"type":"string"}}
    if ids: fields["id"]["enum"]=ids
    if judge:
        fields.update(reading={"type":"string","enum":["A","B","both","neither"]},
            usefulness={"type":"string","enum":["useful","partial","unhelpful"]},
            overclaim={"type":"boolean"}, evidence={"type":"string"})
    else: fields["reply"]={"type":"string"}
    return {"type":"object","properties":{"answers":{"type":"array","items":{"type":"object","properties":fields,
            "required":list(fields),"additionalProperties":False}}},"required":["answers"],"additionalProperties":False}
def schedule(cases):
    rng=random.Random(SEED)
    for _ in range(20000):
        rows=list(cases); rng.shuffle(rows)
        groups=[rows[i:i+4] for i in range(0,len(rows),4)]
        if all(len({x["text"] for x in g})==4 and len({x["dataset"] for x in g})==2 for g in groups):break
    else: raise RuntimeError("Could not balance the batches")
    batches=[]
    for repeat in range(3):
        for number,g in enumerate(groups):
            jobs=[(c,CONDITIONS[(repeat+number+pos)%3]) for pos,c in enumerate(g)]
            rng.shuffle(jobs); batches.append(jobs)
    return batches
def run_codex(prompt,developer,ids):
    with tempfile.TemporaryDirectory(prefix="pitch-public-dialogue-") as tmp:
        dest=Path(tmp)/"reply"; spec=Path(tmp)/"schema.json";dump(spec,schema(False))
        args=[CODEX,"exec","--ephemeral","--skip-git-repo-check","--ignore-user-config","--ignore-rules",
              "-s","read-only","-C",tmp,"-c",'model_reasoning_effort="low"',"-c",
              "developer_instructions="+json.dumps(developer),"--output-schema",str(spec),"-o",str(dest),"-"]
        result=subprocess.run(args,input=prompt,text=True,capture_output=True,cwd=tmp,timeout=180)
        if result.returncode or not dest.exists():raise RuntimeError(result.stderr[-800:])
        data=read(dest)["answers"]
        model=re.search(r"^model: (.+)$",result.stderr,re.M)
        return validated(data,ids),{"model":model.group(1).strip() if model else "default (not reported)","exit":result.returncode}
def validated(data,ids):
    assert Counter(r['id'] for r in data) == Counter(ids)
    return data
def run_judge(prompt,ids):
    with tempfile.TemporaryDirectory(prefix="pitch-public-grading-") as tmp:
        args=["claude","-p","--model","haiku","--tools","","--no-session-persistence","--setting-sources","",
              "--strict-mcp-config","--disable-slash-commands","--max-budget-usd","0.35","--system-prompt",RUBRIC,
              "--output-format","json","--json-schema",json.dumps(schema(True,ids))]
        res=subprocess.run(args,input=prompt,text=True,capture_output=True,cwd=tmp,timeout=180)
        if res.returncode: raise RuntimeError(res.stderr[-600:])
        doc=json.loads(res.stdout)
        if doc.get("is_error"): raise RuntimeError(str(doc.get("result"))[:350])
        data=doc.get("structured_output") or json.loads(doc["result"])
        return validated(data["answers"],ids),{"model":list(doc.get("modelUsage",{})),"reported_usd":doc.get("total_cost_usd")}
def runner(out,phase,workers,reuse=None):
    cases=read(out/"cases.json");lookup={c['key']:c for c in cases}
    batches=schedule(cases); tasks=[]
    key={ident(c['key'],cond):{"case":c['key'],"condition":cond} for b in batches for c,cond in b}
    dump(out/"condition-key.json",key)
    if phase=="reply":
        for n,group in enumerate(batches):
            payload=[]; notes={}
            for c,cond in group:
                i=ident(c['key'],cond)
                payload.append(dict(id=i,prior_dialogue=c["history"],speaker=c.get('speaker','Speaker'),latest_line=c['text']))
                if c['variants'][cond]['context']:notes[i]=c['variants'][cond]['context']
            developer=RESPONDENT + ("\n\nPitch context for individual entries (match by ID):\n"+json.dumps(notes,ensure_ascii=False) if notes else "")
            tasks.append((n,payload,developer))
    else:
        replies={}
        for p in sorted((out/"reply").glob("*.json")):
            for r in read(p)["answers"]:replies[r["id"]]=r["reply"]
        assert replies.keys()==key.keys()
        rng=random.Random(SEED+1)
        by_text={}
        for i,m in key.items():by_text.setdefault(lookup[m['case']]['text'],[]).append(i)
        groups=[[] for _ in range(6)]; truth={}
        focus_options = read(Path(__file__).with_name("focus-options.json")) if phase=="judge-audited" else {}
        for values in sorted(by_text.values(),key=len,reverse=True):
            rng.shuffle(values)
            bucket=sorted(range(6),key=lambda j:(len(groups[j]),rng.random()))
            for i,j in zip(values,bucket):
                c=lookup[key[i]['case']]
                target,foil=c["gold"],c["other"]
                if c["key"] in focus_options:
                    target,foil=focus_options[c["key"]],focus_options[c["swapped"]]
                options=[target,foil];rng.shuffle(options)
                truth[i]="AB"[options.index(target)]
                groups[j].append(dict(id=i,prior_dialogue=c["history"],latest_line=c['text'],reading_A=options[0],reading_B=options[1],reply=replies[i]))
        dump(out/("scoring-key-audited.json" if phase=="judge-audited" else "scoring-key.json"),truth)
        for n,payload in enumerate(groups):
            rng.shuffle(payload)
            assert len({r['latest_line'] for r in payload})==len(payload)
            tasks.append((n,payload,RUBRIC))
    folder=out/phase; folder.mkdir(exist_ok=True)
    def run(task):
        n,payload,system=task
        ids=[r["id"] for r in payload]
        text=json.dumps(payload,ensure_ascii=False)
        signature=digest(system+'\n'+text)
        path=folder/f"{n:02}.json"
        if path.exists() and read(path).get('input_sha256')==signature:return
        previous = reuse/phase/path.name if reuse else None
        if previous and previous.exists():
            old=read(previous)
            if old.get('input_sha256') == signature:
                dump(path,dict(old,reused_from=f"{reuse.name}/{phase}/{path.name}"))
                print(phase,n,len(old['answers']),"identical inputs",flush=True)
                return
        for attempt in range(2):
            try:
                answers,meta=(run_codex(text,system,ids) if phase=="reply" else run_judge(text,ids)); break
            except Exception:
                if attempt:raise
        dump(path,dict(batch=n,phase=phase,input_sha256=signature,system=system,payload=payload,answers=answers,
                        model_call=meta,observed=dt.datetime.now(dt.timezone.utc).isoformat()))
        print(phase,n,len(answers),flush=True)
    with ThreadPoolExecutor(workers) as pool:list(pool.map(run,tasks))
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("phase",choices=["reply","judge","judge-audited"])
    p.add_argument("out",type=Path);p.add_argument("--workers",type=int,default=3)
    p.add_argument("--reuse",type=Path,help="Reuse a whole previous batch only when developer and user payload hashes match")
    a=p.parse_args();runner(a.out,a.phase,a.workers,a.reuse)
