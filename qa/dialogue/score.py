"""Decode independent grading only after the scorer returns; retain generic replies as their own outcome."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path


def load(path):return json.loads(path.read_text())
def dump(path,data):path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n")
def main(path, audited=False):
    suffix="-audited" if audited else ""
    judge_folder="judge"+suffix
    cases={c['key']:c for c in load(path/'cases.json')}; condition=load(path/'condition-key.json'); correct=load(path/f'scoring-key{suffix}.json')
    replies={a['id']:a['reply'] for f in sorted((path/'reply').glob('*.json')) for a in load(f)['answers']}
    grades={a['id']:a for f in sorted((path/judge_folder).glob('*.json')) for a in load(f)['answers']}
    assert len(replies)==len(grades)==len(condition)==72 and set(replies)==set(grades)==set(condition)
    records=[]
    for i,m in condition.items():
        c=cases[m['case']]; g=grades[i]
        result=('target' if g['reading']==correct[i] else 'opposite') if g['reading'] in ('A','B') else g['reading']
        records.append(dict(id=i,case=m['case'],group=c['group'],dataset=c['dataset'],condition=m['condition'],gold=c['gold'],
            reading=result,usefulness=g['usefulness'],overclaim=g['overclaim'],reply=replies[i],rationale=g['evidence']))
    groups={}
    for dataset in ('StressTest','MUStARD'):
        for cond in ('text','correct','swapped'):
            sub=[r for r in records if r['dataset']==dataset and r['condition']==cond]
            groups[dataset+' '+cond]={'count':len(sub),'readings':dict(Counter(r['reading'] for r in sub)),
                'usefulness':dict(Counter(r['usefulness'] for r in sub)),'overclaim':sum(r['overclaim'] for r in sub)}
            if dataset=='StressTest':
                paired=defaultdict(list)
                for r in sub:paired[r['group']].append(r['reading']=='target')
                groups[dataset+' '+cond]['both_takes_target']=sum(all(xs) for xs in paired.values())
            else:
                groups[dataset+' '+cond]['false_sarcasm_on_sincere']=sum(r['gold']=='sincere' and r['reading']=='opposite' for r in sub)
                groups[dataset+' '+cond]['target_on_sarcastic']=sum(r['gold']=='sarcastic' and r['reading']=='target' for r in sub)
    changes={}
    for dataset in ('StressTest','MUStARD'):
        for cond in ('text','swapped'):
            paired=Counter()
            for key,c in cases.items():
                if c['dataset']!=dataset:continue
                trials={r['condition']:r['reading'] for r in records if r['case']==key}
                delta=int(trials['correct']=='target')-int(trials[cond]=='target')
                paired[{1:'gained',-1:'lost',0:'tied'}[delta]]+=1
            changes[dataset+' vs '+cond]=dict(paired)
    cost=sum((load(f)['model_call']['reported_usd'] or 0) for f in (path/judge_folder).glob('*.json'))
    dump(path/f'decoded{suffix}.json',records);dump(path/f'summary{suffix}.json',{'groups':groups,'paired_target':changes,'judge_reported_usd':cost})
    print(json.dumps(groups))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('out',type=Path);p.add_argument('--audited',action='store_true');args=p.parse_args();main(args.out,args.audited)
