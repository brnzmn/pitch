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
    if group=='trial':return [f'trial-new-{i:02}' for i in range(1,25)]
    raise ValueError(group)


def display(names,mark_shown=True):
    for name in names:
        case=ROOT/'cases'/name
        if not (case/'ballot.json').exists() or name.startswith('trial-') and not (case/'guarded-ballot.json').exists():
            print(f'[{name}] Pending research evidence')
            continue
        row=read(case/'ballot.json')
        if mark_shown and not (case/'shown.json').exists():
            lock(case/'shown.json',{'at':time.time()})
        detail=read(case/'case.json')
        source=detail.get('source_path') or (read(Path(detail['native_source']))['source'] if detail.get('native_source') else None)
        project=None
        if source:
            with Path(source).open('rb') as session:
                project=Path(json.loads(session.readline())['payload'].get('cwd') or '').name
        print(f"\n## {project+' · ' if project else ''}{name}\n")
        print('**You asked**',row['submitted'].strip(),'\n')
        print('Which answer would you have wanted to receive in that conversation? Choose A or B if one would have helped more. Choose equally good if both worked for you, or neither acceptable if both missed. You can skip if you do not remember the task or have no preference. Your choice records which reply you wanted. Technical verification happens separately.\n')
        for label in 'AB':
            print('**'+label+'**',row[label],'\n')
        if row['history']:
            print('<details><summary>Earlier conversation</summary>\n')
            for role,text in row['history']:
                print(f'**{role.title()}** {text}\n')
            print('</details>\n')



def totals(names):
    counted=Counter()
    for n in names:
        case=ROOT/'cases'/n
        if not (case/'vote.json').exists() or n.startswith('trial-') and not (case/'guarded-ballot.json').exists():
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
    skip=sp.add_parser('skip')
    skip.add_argument('case')
    skip.add_argument('--feedback',default='')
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
        if args.action=='skip':
            if not (folder/'ballot.json').is_file():raise SystemExit('No ballot')
            lock(folder/'skip.json',dict(at=time.time(),feedback=args.feedback,source='Baran',outcome='no preference recorded'))
        elif args.action=='intent':
            if (folder/'shown.json').exists():raise SystemExit('Replies already shown. Post-exposure explanation must accompany a vote.')
            lock(folder/'intent.json',dict(at=time.time(),text=args.text))
        else:
            if args.case.startswith('trial-') and (ROOT/'votes-closed.json').exists():raise SystemExit('Primary votes already locked')
            if args.case.startswith('trial-') and not (folder/'guarded-ballot.json').exists():raise SystemExit('Primary evidence is missing')
            assert (folder/'ballot.json').exists()
            lock(folder/'vote.json',dict(at=time.time(),choice=args.choice,reason=args.reason,source='Baran'))
