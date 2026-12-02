"""Write local speaker-facing Markdown ballots and an aggregate QA report."""
from collections import Counter
import contextlib
import json
from pathlib import Path
from inventory import ROOT,read,save
from ballot import display,case_names

GROUPS=[('personal',1),('archive',1),('archive',2),('archive',3),('actors',1)]


def main():
    directory=ROOT/'ballots'
    directory.mkdir(exist_ok=True)
    links=[]
    for group,i in GROUPS+[('trial',n) for n in range(1,7)]:
        names=case_names(group)[(i-1)*4:i*4]
        if not any((ROOT/'cases'/n/'ballot.json').exists() for n in names):continue
        output=directory/(f'{group}-{i}.md' if group in ('archive','trial') else group+'.md')
        with output.open('w') as stream,contextlib.redirect_stdout(stream):
            print('# Blind reply comparison\n')
            if group=='personal':print('This original November 27 turn joins two Wispr recordings. The archived dialogue follows.\n')
            elif group=='archive':print('These are ordinary historical conversations. The latest complete conversational messages fitting the replay limit appear with each pair. The models could reply in text and could not take external actions.\n')
            elif group=='actors':print('These are staged actor recordings with the same words spoken differently.\n')
            display(names,mark_shown=False)
        links.append((output.name,group,i))
    (directory/'index.md').write_text('# Blinded Pitch reply comparisons\n\n'+''.join(f'- [{g.capitalize()} batch {i}]({f})\n' for f,g,i in links)+'\nChoose which reply would have helped in the original project, or skip a case. Your preference and any optional reason can be saved using the local vote command.\n')
    summary={}
    for group in ('personal','archive','actors'):
        cases=[ROOT/'cases'/n for n in case_names(group)]
        rows=[]
        for c in cases:
            if not (c/'ballot.json').exists():continue
            k=read(c/'sealed-assignment.json')
            rec={v:read(c/v/'hook.json') for v in ('v1','v2')}
            g=read(c/'blind-helpfulness.json')['row'] if (c/'blind-helpfulness.json').is_file() else {}
            v=read(c/'vote.json')['choice'] if (c/'vote.json').is_file() else 'missing'
            gr=g.get('relative_helpfulness','missing')
            rows.append(dict(vote=k[v]['version'] if v in ('A','B') else v,helpfulness=k[gr]['version'] if gr in ('A','B') else gr,v1_cue=bool(rec['v1']['cue']),v2_cue=bool(rec['v2']['cue']),both_matched=all(x['matched'] for x in rec.values()),shared_completion=k['A']['generation']==k['B']['generation'],reused=(c/'reused.json').exists(),common_dialogue_truncated=read(c/'case.json')['omitted_earlier_messages']>0))
        summary[group]=dict(expected=len(cases),ready=len(rows),speaker=dict(Counter(r['vote'] for r in rows)),independent=dict(Counter(r['helpfulness'] for r in rows)),**{t:sum(r[t] for r in rows) for t in ('both_matched','v1_cue','v2_cue','shared_completion','reused','common_dialogue_truncated')})
    save(ROOT/'aggregate.json',summary)
    print(json.dumps(summary,indent=2))


if __name__=='__main__':main()
