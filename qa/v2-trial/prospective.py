"""Materialize reserved turns using proof of Send time, observed Flow state and full context."""
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
from inventory import ROOT, FIELDS, finish, read, save
from observe import bracket


def ready(event, proof, dest):
    if not proof:
        return 'missing native Send timestamp and independent preceding context check'
    send=proof['submit_epoch']
    if not event['at']-12.5<=send<=event['at']+.01:
        return 'unverified Send time'
    for k in ('submit_receipt','full_context_receipt','prior_ownership_receipt'):
        if not Path(proof[k]).is_file():
            return 'missing '+k
    # Receipts are independently reviewed, separately from any responder outcome.
    if not proof.get('verified_by') or not proof.get('complete_conversation') or not proof.get('no_prior_owner'):
        return 'source context or prior recording ownership unverified'
    bounds=bracket(send)
    if not bounds:
        return 'missing contemporaneous Flow snapshot bracketing Send'
    observations=ROOT/'observations'
    rows=read(observations/'snapshots'/(bounds['before']['snapshot']+'.json'))
    by_id={r['transcriptEntityId']:r for r in rows}
    if not set(event['recordings'])<=set(by_id):
        return 'dictated source absent from contemporaneous snapshot'
    with sqlite3.connect(dest/'source.sqlite') as out:
        out.execute('create table if not exists History('+FIELDS+',audio)')
        out.execute('delete from History')
        for r in rows:
            h=r['audio_sha256']
            audio=(observations/'audio'/h).read_bytes() if h else None
            if audio is not None and hashlib.sha256(audio).hexdigest()!=h:
                raise ValueError('Snapshot audio changed')
            if r['transcriptEntityId'] in event['recordings'] and audio is None:
                return 'retained target audio missing'
            out.execute('insert into History values (?,?,?,?,?,?,?,?,?,?)',[r[k] for k in FIELDS.split(',')]+[audio])
    # The observer's ordered snapshots show when each row became visible. Use a
    # continuous stream beginning before any target appeared, not its ASR finish.
    first_seen={}
    prior=set()
    last=None
    for line in (observations/'timeline.jsonl').open():
        cur=json.loads(line)
        if cur['end']>send:break
        if cur['process']!=bounds['before']['process']:continue
        if not last or cur['begin']-last['end']>15:
            first_seen={}
            prior=None
        if last and cur['snapshot']==last['snapshot'] and prior is not None:
            present=prior
        else:
            present={r['transcriptEntityId'] for r in read(observations/'snapshots'/(cur['snapshot']+'.json'))}
        if prior is not None:
            first_seen.update({k:cur['end'] for k in present-prior})
        prior=present
        last=cur
    if not set(event['recordings'])<=set(first_seen):
        return 'missing continuous source history during preparation'
    hist=read(Path(proof['full_context_receipt']))
    if not isinstance(hist,list) or not all(isinstance(turn,list) and len(turn)==2 for turn in hist):
        raise ValueError('Expected chronology of role and observed content')
    save(dest/'case.json',dict(text=event['text'],history=hist,native_source=proof.get('native_source'),submit_timestamp=event['timestamp'],omitted_earlier_messages=0,at=send,first_visible=min(first_seen[k] for k in event['recordings']),row_visible=first_seen,session=event['session'],turn=event['turn'],item=event['item'],ids=event['recordings'],rows=len(rows),evidence='observer-bracketed original Send; independent context and source receipts',proof=proof,bracket=bounds))
    return 'ready'


def main():
    report=read(ROOT/'prospective.json')
    proofs=read(ROOT/'source-proofs.json') if (ROOT/'source-proofs.json').exists() else {}
    statuses=[]
    for i,e in enumerate(report['slots'],1):
        p=ROOT/'cases'/f'trial-new-{i:02}'
        p.mkdir(exist_ok=True,parents=True)
        status='ready' if (p/'guarded-ballot.json').exists() else ready(e,proofs.get(e['item']),p)
        statuses.append(dict(case=p.name,status=status,item=e['item']))
    save(ROOT/'source-status.json',dict(slots=statuses,remaining=report['remaining']))
    print(json.dumps(dict(reserved=len(statuses),ready=sum(q['status']=='ready' for q in statuses),pending=report['remaining'])))


if __name__=='__main__':
    main()
