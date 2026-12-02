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


def prior_context(e,destination=None):
    from native import extract
    try:return extract(e,destination)
    except (ValueError,TypeError,KeyError,OSError) as exc:
        if destination:save(destination/'context-missing.json',dict(reason=str(exc)))
        return None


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
    from novelty import inspect as inspect_novelty
    registration=read(ROOT/'excluded-conversations.json')
    for e in report['review_queue']:
        k=e['item']
        if k not in ownership:
            text=e['text'].casefold()
            if e['text'].startswith('<send_user_message_question_reply>') and ('blind ballot' in text or 'which reply' in text):
                ownership[k]=dict(status='exclude',reason='speaker response to study ballot')
                continue
            if e['session']==__import__('inventory').PITCH_CHAT:
                ownership[k]=dict(status='exclude',reason='ongoing Pitch study and prior development conversation')
                continue
            novel,family,novelty_reason=inspect_novelty(Path(e['path']),registration)
            if not novel:
                ownership[k]=dict(status='exclude',reason=novelty_reason)
                continue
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
            ownership[k]=dict(status='ordinary',recordings=ids,source=why,lineage_root=family,novelty=novelty_reason)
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
        dest=ROOT/'source-receipts'/k
        hist=prior_context(e,dest)
        if hist is None:continue
        dest=ROOT/'source-receipts'/k
        save(dest/'prior-dialogue.json',hist)
        save(dest/'dispatch.json',dict(path=e['path'],item_line=e['line'],dispatch=send,receipt=e['at'],measure='host task dispatch preceding hook; OS click time unavailable'))
        save(dest/'ownership.json',dict(at=send,matched_ids=ids,bounds=bound))
        proofs[k]=dict(submit_epoch=send,submit_receipt=str(dest/'dispatch.json'),full_context_receipt=str(dest/'prior-dialogue.json'),prior_ownership_receipt=str(dest/'ownership.json'),native_source=str(dest/'native.json'),complete_conversation=True,no_prior_owner=True,verified_by='original-host and observed-Flow join')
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
        from components import verify
        if (folder/'unavailable.json').exists():
            slot['status']=read(folder/'unavailable.json')['reason']
            continue
        if not (folder/'guarded-ballot.json').exists():
            failures=verify()
            if not failures:
                if not (folder/'ballot.json').exists():
                    try:
                        for v in ('v1','v2'):command('replay.py',v,name)
                        command('receiver.py',name)
                    except (subprocess.SubprocessError,OSError) as exc:
                        pending=folder/'generation-attempts.json'
                        attempts=read(pending) if pending.exists() else []
                        attempts.append(dict(at=time.time(),error=str(exc)))
                        save(pending,attempts)
                        slot['status']='pending receiver verification'
                        if len(attempts)>=2:
                            save(folder/'unavailable.json',dict(reason='receiver verification failed twice',at=time.time()))
                            slot['status']='missing receiver evidence'
                        continue
                failures=verify()
            if failures:
                save(folder/'unavailable.json',dict(reason='frozen local component changed or missing',details=failures,at=time.time()))
                slot['status']='missing frozen component evidence'
                continue
            save(folder/'guarded-ballot.json',dict(at=time.time(),source='immutable file hashes checked before and after generation'))
            from publish import main as publish_ready
            publish_ready()
        if not (folder/'blind-helpfulness.json').exists():
            try:command('receiver.py',name,'--judge')
            except subprocess.SubprocessError as exc:
                save(folder/'grading-pending.json',dict(at=time.time(),reason=str(exc)))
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
    save(ROOT/'source-status.json',status)
    save(ROOT/'survey-status.json',dict(at=time.time(),reserved=len(status['slots']),pending=status['remaining'],ready=sum(s['status']=='ready' for s in status['slots']),available_ballots=sum((ROOT/'cases'/q['case']/'guarded-ballot.json').exists() for q in status['slots']),awaiting_source_review=len(read(ROOT/'prospective.json')['review_queue'])-len(read(ROOT/'ownership.json')),close=CLOSE))
    from publish import main as publish
    publish()
    stale=ROOT/'survey-error.json'
    if stale.is_file():
        last=read(stale)
        if 'resolved_at' not in last:save(stale,dict(last,resolved_at=time.time()))
    return status['remaining']==0 and not any(q['status']=='pending receiver verification' for q in status['slots'])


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
