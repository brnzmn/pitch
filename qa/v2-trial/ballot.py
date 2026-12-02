"""Show blind packets in groups of four, lock speaker choices and score a completed trial."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import time
from inventory import ROOT, CLOSE, epoch, read, save

CHOICES=('A','B','equally good','neither acceptable')


def lock(path,value):
    with path.open('x') as out:
        json.dump(value,out,ensure_ascii=False,indent=2)


def case_names(group):
    if group=='personal':return ['opinion']
    if group=='archive':return sorted(p.name for p in (ROOT/'cases').glob('archive-*'))
    if group=='actors':return ['st-22','st-23','st-26','st-27']
    if group=='staged':return ['performed']
    if group=='trial':return [f'trial-{i:02}' for i in range(1,25)]
    raise ValueError(group)


def display(names,mark_shown=True):
    for name in names:
        case=ROOT/'cases'/name
        if not (case/'ballot.json').exists():
            print(f'[{name}] Pending research evidence')
            continue
        row=read(case/'ballot.json')
        if mark_shown and not (case/'shown.json').exists():
            lock(case/'shown.json',{'at':time.time()})
        print(f"\n## {name}\n")
        for role,text in row['history']:
            print(f'**{role.title()}** {text}\n')
        print('**Submitted**',row['submitted'].strip(),'\n')
        for label in 'AB':
            print('**'+label+'**',row[label],'\n')
        print('Which reply would you rather have received to move this task forward? A, B, equally good, or neither acceptable.')


def totals(names):
    counted=Counter()
    for n in names:
        case=ROOT/'cases'/n
        if not (case/'vote.json').exists():
            counted['missing']+=1
            continue
        vote=read(case/'vote.json')['choice']
        counted[read(case/'sealed-assignment.json')[vote]['version'] if vote in ('A','B') else vote]+=1
    return {k:counted[k] for k in ('v2','v1','equally good','neither acceptable','missing')}


def exact(w,l):
    return sum(math.comb(w+l,k) for k in range(w,w+l+1))/2**(w+l)


def score():
    names=case_names('trial')
    rows=read(ROOT/'prospective.json')['slots']
    if len(rows)<24 and time.time()<epoch(CLOSE):
        raise SystemExit('Primary sample remains open')
    if not (ROOT/'votes-closed.json').exists():
        raise SystemExit('Voting remains open')
    all_votes=totals(names)
    matched=[]
    for n in names:
        p=ROOT/'cases'/n
        if all((p/v/'hook.json').exists() and read(p/v/'hook.json')['matched'] for v in ('v1','v2')):
            matched.append(n)
    w,l,m=[all_votes[k] for k in ('v2','v1','missing')]
    dates=len({e['timestamp'][:10] for e in rows})
    return dict(all_24=all_votes,both_matched=totals(matched),both_matched_n=len(matched),distinct_days=dates,net=w-l,sign_p=exact(w,l),worst_case_net=w-l-m,worst_case_sign_p=exact(w,l+m),preference_rule_pass=len(rows)==24 and dates>=2 and w-l-m>=6 and exact(w,l+m)<=.05)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    sp=p.add_subparsers(dest='action',required=True)
    show=sp.add_parser('show')
    show.add_argument('group',choices=('personal','archive','actors','trial','staged'))
    show.add_argument('--batch',type=int,default=1)
    vote=sp.add_parser('vote')
    vote.add_argument('case')
    vote.add_argument('choice',choices=CHOICES)
    vote.add_argument('--reason',default='')
    intent=sp.add_parser('intent')
    intent.add_argument('case')
    intent.add_argument('text')
    sp.add_parser('score')
    sp.add_parser('close')
    args=p.parse_args()
    if args.action=='show':
        if args.batch<1:raise SystemExit('Batch starts at 1')
        display(case_names(args.group)[(args.batch-1)*4:args.batch*4])
    elif args.action=='score':print(json.dumps(score(),indent=2))
    elif args.action=='close':
        rows=read(ROOT/'prospective.json')['slots']
        if len(rows)<24 and time.time()<epoch(CLOSE):raise SystemExit('Primary sample remains open')
        lock(ROOT/'votes-closed.json',dict(at=time.time(),slots=len(rows)))
        print(json.dumps(score(),indent=2))
    else:
        if Path(args.case).name!=args.case:raise ValueError('Use a case name')
        folder=ROOT/'cases'/args.case
        if args.action=='intent':
            if (folder/'shown.json').exists():raise SystemExit('Replies already shown. Post-exposure explanation must accompany a vote.')
            lock(folder/'intent.json',dict(at=time.time(),text=args.text))
        else:
            if args.case.startswith('trial-') and (ROOT/'votes-closed.json').exists():raise SystemExit('Primary votes already locked')
            assert (folder/'ballot.json').exists()
            lock(folder/'vote.json',dict(at=time.time(),choice=args.choice,reason=args.reason,source='Baran'))
