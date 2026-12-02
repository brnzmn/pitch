"""Observe read-only Flow snapshots locally. Run in the foreground during ordinary use."""
import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import sqlite3
import time
from inventory import ROOT, CLOSE, FIELDS, connect, epoch, read, save


def digest(b):
    return hashlib.sha256(b).hexdigest()


def observe(seconds):
    freeze=read(ROOT/'freeze.json')
    if time.time()<freeze['epoch']:
        raise ValueError('Frozen package time has not arrived.')
    stop=min(epoch(CLOSE),time.time()+seconds)
    dest=ROOT/'observations'
    dest.mkdir(mode=0o700,parents=True,exist_ok=True)
    (dest/'audio').mkdir(exist_ok=True)
    (dest/'snapshots').mkdir(exist_ok=True)
    import uuid
    process=str(uuid.uuid4())
    last_emit=0
    last_poll=0
    audio_cache={}
    state_path=Path.home()/'Library/Application Support/Pitch/claims.sqlite3'
    state=sqlite3.connect(state_path.as_uri()+'?mode=ro',uri=True)
    state.execute('pragma query_only=ON')
    assert {'recording','turn'}<={r[1] for r in state.execute('pragma table_info(claims)')}
    previous_claims=None
    with connect() as db, (dest/'timeline.jsonl').open('a',buffering=1) as timeline:
        previous=None
        last_full=0
        while time.time()<stop and not (ROOT/'survey-complete.json').exists():
            begin=time.time()
            if last_poll and begin-last_poll>2:
                process=str(uuid.uuid4())
                previous=None
            db.execute('begin')
            try:
                version=db.execute('pragma data_version').fetchone()[0]
                claim_version=state.execute("pragma data_version").fetchone()[0]
                changed=previous!=version or previous_claims!=claim_version
                if changed or begin-last_full>30:
                    lower=dt.datetime.fromtimestamp(begin-3900,dt.timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
                    rows=[]
                    for row in db.execute('select '+FIELDS+',length(audio) audio_bytes from History where timestamp>=? order by timestamp desc limit 129',(lower,)):
                        row=dict(row)
                        row['audio_sha256']=None
                        if row['app']=='com.openai.codex':
                            claim=state.execute('select turn from claims where recording=?',(digest(row['transcriptEntityId'].encode()),)).fetchone()
                            row['claimed_by']=claim[0] if claim else None
                        if row['app']=='com.openai.codex' and row['audio_bytes'] and row['status']=='formatted':
                            key=(row['transcriptEntityId'],row['audio_bytes'])
                            if key not in audio_cache:
                                data=db.execute('select audio from History where transcriptEntityId=?',(key[0],)).fetchone()[0]
                                h=digest(data)
                                out=dest/'audio'/h
                                if not out.exists():out.write_bytes(data)
                                audio_cache[key]=h
                            row['audio_sha256']=audio_cache[key]
                        elif row['app']!='com.openai.codex':
                            # Other-app text is only a truthy matcher barrier.
                            row['pastedText']='[other app]' if row['pastedText'] or row['formattedText'] else ''
                            row['formattedText']=''
                            row['micDevice']=None
                        rows.append(row)
                    raw=json.dumps(rows,ensure_ascii=False,sort_keys=True).encode()
                    snapshot=digest(raw)
                    source=digest(json.dumps([{k:v for k,v in row.items() if k!='claimed_by'} for row in rows],ensure_ascii=False,sort_keys=True).encode())
                    path=dest/'snapshots'/(snapshot+'.json')
                    if not path.exists():path.write_bytes(raw)
                    last_full=begin
                db.commit()
            except BaseException:
                db.rollback()
                raise
            end=time.time()
            if changed or end-last_emit>=12 or end>=stop-1:
                timeline.write(json.dumps(dict(process=process,begin=begin,end=end,version=version,snapshot=snapshot,source=source))+'\n')
                last_emit=end
            previous=version
            previous_claims=claim_version
            last_poll=end
            time.sleep(.65)


def bracket(send,timeline=None):
    timeline=timeline or ROOT/'observations/timeline.jsonl'
    if not timeline.exists():
        return None
    prior=None
    with timeline.open() as stream:
        for line in stream:
            r=json.loads(line)
            if r['end']<send:
                prior=r
            elif prior and r['begin']>=send:
                if prior.get('source') and all(prior[k]==r.get(k) for k in ('process','version','source')) and r['begin']-prior['end']<15:
                    return dict(before=prior,after=r)
                return None
    return None


if __name__=='__main__':
    import uuid
    PROCESS=str(uuid.uuid4())
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--seconds',type=int,default=3600)
    args=p.parse_args()
    observe(args.seconds)
