"""Preserve original role order, tool records, inline media and native compactions."""
import base64
import fcntl
import shutil
import time
import hashlib
import json
import os
from pathlib import Path
import subprocess
from inventory import ROOT,read,save
from receiver import CLI,digest


def decoded_media(part):
    uri=part.get('image_url','')
    if not isinstance(uri,str) or not uri.startswith('data:image/') or ';base64,' not in uri:
        raise ValueError('Original image bytes are unavailable')
    header,raw=uri.split(',',1)
    data=base64.b64decode(raw,validate=True)
    if not data:raise ValueError('Empty original image')
    return header.split(';')[0].split('/')[1],data


def inspect_parts(parts):
    if not isinstance(parts,list):return
    for part in parts:
        if isinstance(part,dict) and part.get('type')=='input_image':
            decoded_media(part)


def inspect_record(record):
    payload=record['payload']
    if record['type']=='compacted':
        replacement=payload.get('replacement_history')
        if not replacement:raise ValueError('Native replacement history unavailable')
        for item in replacement:
            inspect_parts(item.get('content'))
            inspect_parts(item.get('output'))
    elif record['type']=='response_item':
        inspect_parts(payload.get('content'))
        inspect_parts(payload.get('output'))


def lineage(meta,destination=None,seen=()):
    parent=meta.get('forked_from_id')
    if not parent:return [],[]
    cutoff=meta.get('forked_from_ordinal_exclusive')
    if not isinstance(cutoff,int) or cutoff<=0 or parent in seen:
        raise ValueError('Unverifiable historical fork boundary')
    paths=[]
    for group in ('sessions','archived_sessions'):
        paths.extend((Path.home()/'.codex'/group).rglob('*'+parent+'.jsonl'))
    if len(paths)!=1:raise ValueError('Missing or ambiguous source fork ancestor')
    path=paths[0]
    prefix=[]
    talk=[]
    with path.open('rb') as f:
        for i,line in enumerate(f):
            if i>=cutoff:break
            record=json.loads(line)
            inspect_record(record)
            if record.get('ordinal')!=i:raise ValueError('Original ancestor ordinal gap')
            if i==0:
                if record['payload'].get('id')!=parent:raise ValueError('Ancestor identity mismatch')
                first=record['payload']
            payload=record['payload']
            if record['type']=='response_item' and payload.get('type')=='message':
                inspect_parts(payload.get('content'))
                text='\n'.join(c['text'] for c in payload['content'] if c.get('type') in ('input_text','output_text'))
                if payload['role'] in ('user','assistant') and text and not text.startswith(('# AGENTS.md','<environment_context>','<codex_internal_context','<subagent_notification')):
                    talk.append([payload['role'],text])
            prefix.append(line)
    if len(prefix)!=cutoff:raise ValueError('Incomplete original ancestor prefix')
    chain,prior=lineage(first,destination,(*seen,parent))
    if destination:
        destination.mkdir(parents=True,exist_ok=True)
        out=destination/path.name
        out.write_bytes(b''.join(prefix))
        chain.append(dict(source=str(path),file=str(out),sha256=hashlib.sha256(out.read_bytes()).hexdigest(),exclusive_ordinal=cutoff))
    return chain,prior+talk


def current_structure(parts):
    normalized=[]
    for part in parts:
        if part.get('type')=='input_text':
            normalized.append({'type':'input_text','text':part['text']})
        elif part.get('type')=='input_image':
            normalized.append(dict(type='input_image',sha256=hashlib.sha256(decoded_media(part)[1]).hexdigest(),detail=part.get('detail')))
        else:raise ValueError('Unsupported original user content')
    return normalized


def extract(e,destination=None):
    """Return display-ready dialogue and a native prefix; never admit later messages."""
    original=Path(e['path'])
    rows=[]
    dialogue=[]
    current=None
    started=None
    with original.open('rb') as f:
        for i,raw in enumerate(f,1):
            if i>=e['line']:break
            record=json.loads(raw)
            p=record['payload']
            if i==1 and (record['type']!='session_meta' or p['id']!=e['session']):
                raise ValueError('Original native conversation unavailable')
            if i==1:
                ancestors,prior=lineage(p,destination)
                dialogue.extend(prior)
            if record['type']=='event_msg' and p.get('type')=='task_started' and p.get('turn_id')==e['turn']:
                started=len(rows)
            inspect_record(record)
            if record['type']=='response_item':
                if p.get('type')=='message':
                    parts=p.get('content',[])
                    inspect_parts(parts)
                    txt='\n'.join(c['text'] for c in parts if c.get('type') in ('input_text','output_text'))
                    if p.get('role')=='user' and txt.strip()==e['text'].strip() and i>=e['line']-2:
                        current=parts
                        break
                    if p.get('role') in ('user','assistant') and txt and not txt.startswith(('# AGENTS.md','<environment_context>','<codex_internal_context','<subagent_notification')):
                        dialogue.append([p['role'],txt])
                    if p.get('role')=='developer' and txt.startswith(('Pitch delivery observations','Voice notes from the dictation')) and started is not None:
                        # In 26/26 field receipts each note immediately followed
                        # its own original UserMessage. The target's own note is
                        # past our cutoff; keep notes of earlier steering sends.
                        previous=json.loads(rows[-1]) if rows else {}
                        user_item=previous.get('payload',{}).get('item',{})
                        if previous.get('type')!='event_msg' or user_item.get('type')!='UserMessage':
                            raise ValueError('Unattributed voice note near current submission')
                elif p.get('type') in ('function_call_output','custom_tool_call_output'):
                    inspect_parts(p.get('output'))
            rows.append(raw)
    if current is None:raise ValueError('Missing model-facing original user message')
    if e.get('nontext') and not any(c.get('type')=='input_image' for c in current):
        raise ValueError('Original attachment not present in the model inputs')
    if any(c.get('type') not in ('input_text','input_image') for c in current):
        raise ValueError('Unsupported original user content')
    if destination:
        destination.mkdir(parents=True,exist_ok=True)
        path=destination/original.name
        # The dispatch for the new user item is not a prior turn. Excluding its
        # opening scaffolding avoids introducing a spurious turn-aborted message.
        # Keep intervening tool results, if present, in the original sequence.
        if started is not None:
            segment=[json.loads(line) for line in rows[started:]]
            keep=any(d['type']=='compacted' or d['type']=='response_item' and (d['payload'].get('type') in ('function_call','function_call_output','custom_tool_call','custom_tool_call_output','reasoning') or d['payload'].get('type')=='message' and d['payload'].get('role') in ('user','assistant')) for d in segment)
            if not keep:rows=rows[:started]
        with path.open('wb') as out:out.writelines(rows)
        media=[]
        for i,part in enumerate(current):
            if part.get('type')=='input_image':
                ext,data=decoded_media(part)
                image=destination/f'current-{i}.{ext}'
                image.write_bytes(data)
                media.append(dict(path=str(image),sha256=hashlib.sha256(data).hexdigest(),detail=part.get('detail')))
        save(destination/'native.json',dict(file=str(path),sha256=hashlib.sha256(path.read_bytes()).hexdigest(),session=e['session'],source=str(original),line=e['line'],current_media=media,ancestors=ancestors,current_structure=current_structure(current)))
    return dialogue


def run(case,developer,model,effort,dest):
    # The host publishes the skills path inside its developer envelope. Using
    # one real pathname for each fresh home makes those bytes identical.
    handles=ROOT/'native-runner'
    handles.mkdir(exist_ok=True)
    home=handles/'home'
    dest.mkdir(parents=True,exist_ok=True)
    with (handles/'lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if home.exists():home.rename(handles/('interrupted-'+str(time.time_ns())))
        home.mkdir(mode=0o700)
        try:
            return assigned(case,developer,model,effort,dest,home)
        finally:
            home.rename(dest/'home')


def assigned(case,developer,model,effort,dest,home):
    evidence=read(Path(case['native_source']))
    prefix=Path(evidence['file'])
    raw=prefix.read_bytes()
    assert hashlib.sha256(raw).hexdigest()==evidence['sha256']
    dest.mkdir(parents=True,exist_ok=True)
    work=ROOT/'receiver'/'empty'
    work.mkdir(parents=True,exist_ok=True)
    (home/'auth.json').symlink_to(Path.home()/'.codex/auth.json')
    source=Path(evidence['source'])
    target=home/'sessions'/source.parent.parent.parent.name/source.parent.parent.name/source.parent.name/source.name
    target.parent.mkdir(parents=True)
    for ancestor in evidence.get('ancestors',[]):
        file=Path(ancestor['file'])
        assert hashlib.sha256(file.read_bytes()).hexdigest()==ancestor['sha256']
        origin=Path(ancestor['source'])
        ancestor_dest=home/'sessions'/origin.parent.parent.parent.name/origin.parent.parent.name/origin.parent.name/origin.name
        ancestor_dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(file,ancestor_dest)
    note={'type':'response_item','timestamp':case['submit_timestamp'],'payload':{'type':'message','role':'developer','content':[{'type':'input_text','text':developer}]}}
    target.write_bytes(raw+json.dumps(note,ensure_ascii=False).encode()+b'\n')
    env={k:v for k,v in os.environ.items() if not (k.startswith(('CODEX_','OPENAI_','OTEL_')) or 'API_KEY' in k)}
    env['CODEX_HOME']=str(home)
    opts=[CLI,'--no-daemon','exec','--skip-git-repo-check','--ignore-user-config','--ignore-rules','-s','read-only','-C',str(work),'-m',model,'-c','model_reasoning_effort='+json.dumps(effort),'-c','web_search="disabled"','-c','features.hooks=false','-c','features.apps=false','-c','features.plugins=false','-c','features.skill_search=false','-c','project_doc_max_bytes=0','--json','-o',str(dest/'reply.txt')]
    for feature in ('shell_tool','unified_exec','computer_use','subagents'):
        opts.extend(['-c','features.'+feature+'=false'])
    opts.extend(['fork',evidence['session']])
    for media in evidence['current_media']:
        path=Path(media['path'])
        assert hashlib.sha256(path.read_bytes()).hexdigest()==media['sha256']
        opts.extend(['--image',str(path)])
    opts.append('-')
    save(dest/'request.json',dict(prompt=case['text'],developer=developer,model=model,effort=effort,native_prefix=evidence['sha256'],media=evidence['current_media']))
    p=subprocess.run(opts,input=case['text'],text=True,env=env,cwd=work,capture_output=True,timeout=240)
    (dest/'stdout').write_text(p.stdout)
    (dest/'stderr').write_text(p.stderr)
    p.check_returncode()
    sid=next(d['thread_id'] for d in map(json.loads,p.stdout.splitlines()) if d['type']=='thread.started')
    child=next(home.glob('sessions/**/*'+sid+'.jsonl'))
    logs=[json.loads(line) for line in child.open()]
    assert logs[0]['payload'].get('forked_from_id')==evidence['session']
    assert target.read_bytes()==raw+json.dumps(note,ensure_ascii=False).encode()+b'\n'
    turns=[d['payload'] for d in logs if d['type']=='turn_context']
    assert turns and (turns[-1]['model'],turns[-1]['effort'],turns[-1]['sandbox_policy']['type'])==(model,effort,'read-only')
    msgs=[d['payload'] for d in logs if d['type']=='response_item' and d['payload'].get('type')=='message']
    current=next(m for m in reversed(msgs) if m['role']=='user')
    assert '\n'.join(c['text'] for c in current['content'] if c.get('type')=='input_text').strip()==case['text'].strip()
    if evidence['current_media']:
        if 'current_structure' not in evidence:raise ValueError('Original current attachment structure missing')
        if current_structure(current['content'])!=evidence['current_structure']:
            raise ValueError('Receiver changed current text/image order, image detail or original bytes')
    images=[hashlib.sha256(decoded_media(c)[1]).hexdigest() for c in current['content'] if c.get('type')=='input_image']
    assert images==[m['sha256'] for m in evidence['current_media']]
    assert not any(d['type']=='response_item' and d['payload'].get('type') in ('function_call','custom_tool_call','web_search_call') or 'hook' in d['payload'].get('type','').lower() for d in logs)
    reply=(dest/'reply.txt').read_text().strip()
    assert '\n'.join(c['text'] for c in msgs[-1]['content'] if c.get('text')).strip()==reply and msgs[-1]['role']=='assistant'
    # Remaining current-turn inputs must be identical across the two forks.
    common=dict(prefix=evidence['sha256'],settings=[model,effort,turns[-1]['sandbox_policy'],turns[-1]['approval_policy']],ambient=[m['content'] for m in msgs if m is not current and m['role'] in ('user','developer')],tool_updates=[d['payload'].get('tools') for d in logs if d['type']=='response_item' and d['payload'].get('type')=='additional_tools'])
    save(dest/'verified.json',dict(source=str(dest/'home'/child.relative_to(home)),parent=str(dest/'home'/target.relative_to(home)),common=digest(common),prompt=digest(case['text']),developer=digest(developer),reply=digest(reply),native_prefix=evidence['sha256'],model=model,effort=effort))
    return reply
