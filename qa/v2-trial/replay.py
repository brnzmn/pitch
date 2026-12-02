"""Run each frozen real hook against a private reconstruction of available Flow rows."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import runpy
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
from inventory import ROOT, FIELDS, finish, read, save


def child():
    # Keep product matching on its original timestamp and budgets on real monotonic time.
    module,operation,base,real_start=sys.argv[2:]
    base,real_start=float(base),float(real_start)
    actual_wall=time.time
    time.time=lambda:base+actual_wall()-real_start
    sys.path.insert(0,str(Path(module).parent))
    sys.argv=[module,*operation.split()]
    runpy.run_path(module,run_name='__main__')


def default_env(flow_path,state):
    env={k:v for k,v in os.environ.items() if not k.startswith('PITCH_')}
    env.update(PITCH_FLOW_DB=str(flow_path),PITCH_STATE_DIR=str(state),PITCH_FEEDBACK_DB=str(state/'no-feedback.sqlite'),PYTHONDONTWRITEBYTECODE='1',PYTHONHASHSEED='0')
    return env


def run(case,version):
    data=read(case/'case.json')
    module=ROOT/'builds'/version/'pitch.py'
    if not module.exists():
        raise ValueError(f'Freeze {version} first')
    dest=case/version
    if (dest/'hook.json').is_file():
        return
    dest.mkdir(exist_ok=True)
    with sqlite3.connect((case/'source.sqlite').as_uri()+'?mode=ro',uri=True) as src:
        src.row_factory=sqlite3.Row
        rows=list(src.execute('select * from History order by timestamp'))
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        tmp=Path(tmp)
        f=tmp/'flow.sqlite'
        db=sqlite3.connect(f)
        db.execute('pragma journal_mode=WAL')
        db.execute('create table History('+FIELDS+',audio)')
        state=tmp/'state'
        state.mkdir()
        env=default_env(f,state)
        start=data['first_visible']
        # The worker may start when the first target take becomes available.
        future=[]
        def available(row):
            recorded=data.get('row_visible',{})
            if 'row_visible' in data:
                return recorded.get(row['transcriptEntityId'],start)
            return finish(row)
        for row in rows:
            if available(row)<=start:
                db.execute('insert into History values (?,?,?,?,?,?,?,?,?,?)',tuple(row))
            else:
                future.append(row)
        db.commit()
        started=time.monotonic()
        wall_start=time.time()
        def cmd(op):
            return ['/usr/bin/python3',__file__,'child',str(module),op,str(start),str(wall_start)]
        warm_log=(dest/'worker.log').open('w')
        w=subprocess.Popen(cmd('warm --watch'),env=env,stdout=warm_log,stderr=warm_log,start_new_session=True)
        try:
            def pace(target):
                time.sleep(max(0,started+target-start-time.monotonic()))
            for row in sorted(future,key=available):
                pace(available(row))
                db.execute('insert into History values (?,?,?,?,?,?,?,?,?,?)',tuple(row))
                db.commit()
            pace(data['at'])
            submit=time.monotonic()
            event=dict(hook_event_name='UserPromptSubmit',session_id=data['session'],turn_id=data['turn'],prompt=data['text'])
            try:
                res=subprocess.run(cmd('hook'),input=json.dumps(event),text=True,env=env,capture_output=True,timeout=12)
                elapsed=time.monotonic()-submit
                output=res.stdout
                if res.returncode:
                    raise RuntimeError(res.stderr)
                status='delivered' if output.strip() else 'fallback'
            except subprocess.TimeoutExpired:
                output=''
                elapsed=time.monotonic()-submit
                status='host-timeout-fallback'
        finally:
            try:os.killpg(w.pid,signal.SIGTERM)
            except ProcessLookupError:pass
            w.wait(timeout=5)
            db.close()
            warm_log.close()
        cue=json.loads(output)['hookSpecificOutput']['additionalContext'] if output.strip() else ''
        claims=[]
        counts={}
        if (state/'claims.sqlite3').exists():
            with sqlite3.connect(state/'claims.sqlite3') as private:
                names={r[0] for r in private.execute("select name from sqlite_master where type='table'")}
                for table in sorted(names & {'prepared','partial_prepared','claims','turns'}):
                    counts[table]=private.execute('select count(*) from '+table).fetchone()[0]
                if 'claims' in names:
                    claims=[r[0] for r in private.execute('select recording from claims')]
        expected={hashlib.sha256(i.encode()).hexdigest() for i in data['ids']}
        assert not claims or set(claims)==expected
        receipt=dict(module_sha256=hashlib.sha256(module.read_bytes()).hexdigest(),event=event,cue=cue,status=status,matched=bool(claims),state_counts=counts,warm_lead_s=data['at']-start,hook_seconds=elapsed,send_jitter_s=submit-(started+data['at']-start),source_rows=len(rows))
        save(dest/'hook.json',receipt)
        print(case.name,version,status,round(elapsed,2),len(cue),flush=True)


if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='child':
        child()
    else:
        p=argparse.ArgumentParser(description=__doc__)
        p.add_argument('version',choices=['v1','v2'])
        p.add_argument('cases',nargs='*')
        args=p.parse_args()
        names=args.cases or ['opinion','st-22','st-23','st-26','st-27']+sorted(q.name for q in (ROOT/'cases').glob('archive-*'))
        for name in names:
            run(ROOT/'cases'/name,args.version)
