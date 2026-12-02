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
    with connect() as db, (dest/'timeline.jsonl').open('a',buffering=1) as timeline:
        previous=None
        last_full=0
        while time.time()<stop:
            begin=time.time()
            db.execute('begin')
            try:
                # Any intervening committed write invalidates a bracket, even if the
                # table subsequently returns to the same visible contents.
                version=db.execute('pragma data_version').fetchone()[0]
                if previous!=version or begin-last_full>30:
                    lower=dt.datetime.fromtimestamp(begin-3900,dt.timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
                    rows=[]
                    for row in db.execute('select '+FIELDS+',audio from History where timestamp>=? order by timestamp desc limit 129',(lower,)):
                        row=dict(row)
                        audio=row.pop('audio')
                        row['audio_sha256']=None
                        if isinstance(audio, bytes):
                            h=digest(audio)
                            out=dest/'audio'/h
                            if not out.exists():
                                out.write_bytes(audio)
                            row['audio_sha256']=h
                        rows.append(row)
                    raw=json.dumps(rows,ensure_ascii=False,sort_keys=True).encode()
                    snapshot=digest(raw)
                    path=dest/'snapshots'/(snapshot+'.json')
                    if not path.exists():
                        path.write_bytes(raw)
                    last_full=begin
                db.commit()
            except BaseException:
                db.rollback()
                raise
            end=time.time()
            timeline.write(json.dumps(dict(process=PROCESS,begin=begin,end=end,version=version,snapshot=snapshot))+'\n')
            previous=version
            time.sleep(.45)


def bracket(send):
    timeline=ROOT/'observations/timeline.jsonl'
    if not timeline.exists():
        return None
    prior=None
    for line in timeline.open():
        r=json.loads(line)
        if r['end']<send:
            prior=r
        elif prior and r['begin']>=send:
            if all(prior[k]==r[k] for k in ('process','version','snapshot')) and r['begin']-prior['end']<2:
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
