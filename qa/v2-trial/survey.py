"""Bounded local collector. Input profiles are read-only; outputs stay in the review directory."""
import concurrent.futures
import contextlib
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from inventory import ROOT, CLOSE, connect, epoch, read, save
from observe import observe, bracket

HERE=Path(__file__).resolve().parent


def command(script,*args):
    subprocess.run([sys.executable,str(HERE/script),*args],check=True,cwd=HERE)


def prior_context(e):
    history=[]
    current_seen=False
    has_attachment=bool(e['nontext'])
    with Path(e['path']).open('rb') as f:
        for i,raw in enumerate(f,1):
            if i>=e['line']:break
            if b'"response_item"' not in raw and b'"SessionCompacted"' not in raw:continue
            d=json.loads(raw)
            m=d.get('payload',{})
            if d['type']!='response_item':continue
            kind=m.get('type','')
            if kind=='message':
                role=m.get('role')
                parts=m.get('content',[])
                if any(c['type'] in ('input_image','input_file','output_image') for c in parts):
                    has_attachment=True
                text='\n'.join(c['text'] for c in parts if c.get('type') in ('input_text','output_text'))
                if role=='user' and text.strip()==e['text'].strip() and i>=e['line']-2:
                    current_seen=True
                    continue
                if role=='developer' and text.startswith(('Pitch delivery observations','Voice notes from the dictation')) and e['started'] and epoch(d['timestamp'])>=e['started']:
                    continue
                if role not in ('user','assistant','developer') or not text:continue
                if role=='developer' and i<15:continue  # host-global model instructions are frozen separately
                if text.startswith(('<environment_context>','<codex_internal_context')):continue
                history.append([role,text])
            elif kind in ('function_call','custom_tool_call'):
                history.append(['assistant tool invocation',json.dumps({k:m.get(k) for k in ('name','arguments' if kind=='function_call' else 'input')},ensure_ascii=False)])
            elif kind in ('function_call_output','custom_tool_call_output'):
                out=m.get('output')
                if not isinstance(out,str) or len(out)>15000 or '[Image' in out:
                    has_attachment=True
                else:history.append(['tool result',out])
    if not current_seen or has_attachment or sum(len(s) for _,s in history)>40000:
        return None
    return history  # [] is valid for a new conversation


def identify(e, by_id):
    import difflib,re
    from inventory import normalize
    words=normalize(e['text'])
    tokens=lambda text: re.findall(r"[^\W_]+",text.casefold())
    if len(e['exact'])==1:return e['exact'][0],'unique exact adjacent capture group'
    if e['exact']:return [],'multiple exact capture groups'
    # File-list serialization may precede the actual request. Use this only
    # to establish research ownership; the product still gets the original.
    body=words.split('My request for Codex:',1)[-1].lstrip('# ').strip()
    candidates=[]
    for group in e['possible_edited']:
        if not all(key in by_id for key in group):continue
        txt=normalize(' '.join(by_id[key]['pastedText'] or by_id[key]['formattedText'] or '' for key in group))
        if body==txt:return group,'exact body within submitted wrapper'
        t,u=tokens(txt),tokens(body)
        if min(len(t),len(u))<10:continue
        ratio=difflib.SequenceMatcher(None,t,u,autojunk=False).ratio()
        if ratio>=.85:candidates.append((ratio,group))
    candidates.sort(reverse=True)
    if candidates and (len(candidates)==1 or candidates[0][0]-candidates[1][0]>=.08):
        return candidates[0][1],'uniquely overlapping edited wording'
    return [],'source ownership ambiguous'


def review_sources():
    report=read(ROOT/'prospective.json')
    ownership=read(ROOT/'ownership.json') if (ROOT/'ownership.json').exists() else {}
    proofs=read(ROOT/'source-proofs.json') if (ROOT/'source-proofs.json').exists() else {}
    with connect() as db:
        by_id={}
        wanted={key for e in report['review_queue'] for group in e['possible_edited'] for key in group}
        for key in wanted:
            row=db.execute('select pastedText,formattedText from History where transcriptEntityId=?',(key,)).fetchone()
            if row:by_id[key]=row
    for e in report['review_queue']:
        k=e['item']
        if k not in ownership:
            ids,why=identify(e,by_id)
            if not ids:
                if time.time()-e['at']>=120:ownership[k]=dict(status='exclude',reason=why)
                continue
            # Deliberate study turns require a source-only human decision before
            # enrollment. Unresolved edits also remain queued in chronological order.
            first=json.loads(Path(e['path']).open('rb').readline())['payload']
            text=e['text'].casefold()
            staged=any(phrase in text for phrase in ('sheesh, would you use pitch','this is a test recording','this is a test dictation','for the blind ballot','for the voice test'))
            if staged:
                ownership[k]=dict(status='exclude',reason='explicitly staged development performance')
                continue
            if e['text'].startswith('<') and 'user_message_question_reply' in e['text']:
                ownership[k]=dict(status='exclude',reason='structured form with unverified dictated scope')
                continue
            if 'pitch' in first.get('cwd','').lower() and any(term in text for term in ('sheesh','benchmark','trial recording','i am going to say','test the voice')):
                ownership[k]=dict(status='exclude',reason='ambiguous deliberate acoustics/testing task in the Pitch chat')
                continue
            ownership[k]=dict(status='ordinary',recordings=ids,source=why)
        if k in proofs or ownership[k]['status']!='ordinary':continue
        send=e.get('started')
        if not send or not 0<=e['at']-send<=12.5:continue
        # The dispatch time and matching pre-hook Flow state are observed.
        # Steering items sharing an old task do not have this bound.
        bound=bracket(send)
        if not bound:continue
        snapshot=read(ROOT/'observations/snapshots'/(bound['before']['snapshot']+'.json'))
        by_id={r['transcriptEntityId']:r for r in snapshot}
        ids=ownership[k]['recordings']
        if not all(i in by_id and 'claimed_by' in by_id[i] and by_id[i]['claimed_by'] is None for i in ids):continue
        hist=prior_context(e)
        if hist is None:continue
        dest=ROOT/'source-receipts'/k
        save(dest/'prior-dialogue.json',hist)
        save(dest/'dispatch.json',dict(path=e['path'],item_line=e['line'],dispatch=send,receipt=e['at'],measure='host task dispatch preceding hook; OS click time unavailable'))
        save(dest/'ownership.json',dict(at=send,matched_ids=ids,bounds=bound))
        proofs[k]=dict(submit_epoch=send,submit_receipt=str(dest/'dispatch.json'),full_context_receipt=str(dest/'prior-dialogue.json'),prior_ownership_receipt=str(dest/'ownership.json'),complete_conversation=True,no_prior_owner=True,verified_by='original-host and observed-Flow join')
    save(ROOT/'ownership.json',ownership)
    save(ROOT/'source-proofs.json',proofs)


def update():
    with (ROOT/'materialize.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        return materialize()


def materialize():
    command('inventory.py','--prospective')
    review_sources()
    command('inventory.py','--prospective')
    command('prospective.py')
    status=read(ROOT/'source-status.json')
    for slot in status['slots']:
        if slot['status']!='ready':continue
        name=slot['case']
        folder=ROOT/'cases'/name
        if not (folder/'ballot.json').exists():
            for v in ('v1','v2'):command('replay.py',v,name)
            command('receiver.py',name,'--judge')
        number=int(name.split('-')[-1])
        if number in (4,12,20):
            import shutil
            rep=ROOT/'cases'/(name+'-repeat')
            if not (rep/'ballot.json').exists():
                rep.mkdir(exist_ok=True)
                shutil.copy2(folder/'case.json',rep/'case.json')
                for v in ('v1','v2'):
                    (rep/v).mkdir(exist_ok=True)
                    shutil.copy2(folder/v/'hook.json',rep/v/'hook.json')
                command('receiver.py',rep.name,'--judge')
    save(ROOT/'survey-status.json',dict(at=time.time(),reserved=len(status['slots']),pending=status['remaining'],ready=sum(s['status']=='ready' for s in status['slots']),available_ballots=sum((ROOT/'cases'/q['case']/'ballot.json').exists() for q in status['slots']),awaiting_source_review=len(read(ROOT/'prospective.json')['review_queue'])-len(read(ROOT/'ownership.json')),close=CLOSE))
    from publish import main as publish
    publish()
    return status['remaining']==0


def main():
    os.umask(0o077)
    ROOT.mkdir(exist_ok=True,parents=True,mode=0o700)
    mutex=(ROOT/'survey.lock').open('a')
    try:fcntl.flock(mutex,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:return
    if (ROOT/'survey-complete.json').exists():return
    close=epoch(CLOSE)
    cutoff=read(ROOT/'freeze.json')['epoch']
    with concurrent.futures.ThreadPoolExecutor(1) as pool, connect() as db:
        observation=pool.submit(observe,max(0,int(close-time.time())+1))
        next_scan=0
        marker=None
        while time.time()<close:
            if observation.done():observation.result();break
            # No blob reads in this poll. Rescan active logs only when new target
            # dictation arrives and while it could still receive a submitted message.
            latest=db.execute("select timestamp from History where app='com.openai.codex' and status='formatted' order by timestamp desc limit 1").fetchone()
            version=db.execute('pragma data_version').fetchone()[0]
            current=(latest[0],version) if latest else None
            recent=bool(latest and epoch(latest[0])>=cutoff-1800 and time.time()-epoch(latest[0])<2100)
            if time.time()>=next_scan and (next_scan==0 or recent or current!=marker):
                try:
                    if update():
                        save(ROOT/'survey-complete.json',dict(reason='24 reserved conversations',at=time.time()))
                        break
                except Exception as e:
                    save(ROOT/'survey-error.json',dict(at=time.time(),error=repr(e)))
                next_scan=time.time()+45
                marker=current
            time.sleep(2)
        if not (ROOT/'survey-complete.json').exists():
            save(ROOT/'survey-complete.json',dict(reason='collection deadline',at=time.time()))
    if time.time()>=close:update()


if __name__=='__main__':main()
