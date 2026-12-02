"""Mechanism check using the actor’s same words, own/sibling lexical cues and plain text."""
import concurrent.futures
import json
import re
import secrets
from inventory import ROOT,read,save
from receiver import run,developer,MODEL,EFFORT

PAIRS=[('st-22','st-23'),('st-26','st-27')]


def lexical(note):
    # Swapped donor times are not valid recipient word alignments. Keep only the
    # actual product lines anchored to quoted words; use the same rule for own.
    lines=[]
    for line in note.splitlines():
        if line.startswith('- ') and '“' in line:
            line=re.sub(r'\s*\(?(?:recording \d+,?\s*)?\d+(?:\.\d+)?[–-]\d+(?:\.\d+)? s\)?','',line)
            lines.append(line)
    return '\n'.join([note.splitlines()[0],*lines]) if lines else ''


def main():
    dest=ROOT/'controls'
    dest.mkdir(exist_ok=True)
    if (dest/'locked-results.json').exists():
        return
    assignments={}
    items={}
    source={}
    existing={}
    for path in dest.glob('*/verified.json'):
        if path.parent.name=='judge':continue
        req=read(path.parent/'request.json')
        existing[(req['prompt'],req['developer'])]=path.parent.name
    for left,right in PAIRS:
        for name,other in [(left,right),(right,left)]:
            p=ROOT/'cases'/name
            case=read(p/'case.json')
            donor=read(ROOT/'cases'/other/'case.json')
            assert case['text']==donor['text'] and case['history']==donor['history']
            for cond,src in [('own',name),('swapped',other),('text',None)]:
                note=lexical(read(ROOT/'cases'/src/'v2/hook.json')['cue']) if src else ''
                assert all(quote.casefold() in case['text'].casefold() for quote in re.findall('“(.*?)”',note))
                dev=developer(case,note)
                pair=(case['text'],dev)
                if pair not in items:
                    items[pair]=existing.get(pair) or secrets.token_hex(8)
                assignments[name+'/'+cond]=items[pair]
                source[name+'/'+cond]=note
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        jobs={ident:pool.submit(run,txt,dev,MODEL,EFFORT,dest/ident) for (txt,dev),ident in items.items() if not (dest/ident/'verified.json').exists()}
        for j in jobs.values():j.result()
        replies={ident:(dest/ident/'reply.txt').read_text().strip() for ident in items.values()}
    packet=[]
    key={}
    for ident,reply in replies.items():
        name=next(k.split('/')[0] for k,v in assignments.items() if v==ident)
        case=read(ROOT/'cases'/name/'case.json')
        options=['the travelers (kids)','the destination (France)'] if name in PAIRS[0] else ['the duration of the drive','the concert itself']
        key[ident]=options
        packet.append(dict(id=ident,submitted=case['text'],reply=reply,options=options))
    secrets.SystemRandom().shuffle(packet)
    grade='Evaluate each submitted statement and natural response blind. Which specific topic does the response engage? Return first or second for the corresponding option, both if genuinely ambiguous, neither if unrelated. Is the response useful, partial or unhelpful in conversation? Return JSON rows with id, topic, helpfulness and reason. No tools.'
    judge=dest/'judge'
    if (judge/'verified.json').exists():
        delivered=json.loads(read(judge/'request.json')['prompt'])
        assert sorted(delivered,key=lambda q:q['id'])==sorted(packet,key=lambda q:q['id'])
        packet=delivered
        raw=(judge/'reply.txt').read_text().strip()
    else:
        raw=run(json.dumps(packet),grade,'gpt-6.2-sol','medium',judge)
    rows=json.loads(raw.removeprefix('```json').removesuffix('```').strip())
    if isinstance(rows,dict):rows=rows['rows']
    assert {q['id'] for q in rows}==set(replies)
    assert all(r['topic'] in ('first','second','both','neither') and r['helpfulness'] in ('useful','partial','unhelpful') for r in rows)
    save(dest/'locked-results.json',dict(assignments=assignments,notes=source,packet=packet,grades=rows,unique_receiver_inputs=len(items)))


if __name__=='__main__':
    main()
