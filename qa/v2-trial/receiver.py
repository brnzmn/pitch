"""Generate isolated natural replies and verify the host's actual respondent inputs."""
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
from inventory import ROOT,read,save

LIVE_CLI='/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex'
PINNED=ROOT/'builds/receiver-cli/bin/codex'
CLI=str(PINNED) if PINNED.is_file() or (ROOT/'receiver-package.json').exists() else LIVE_CLI
MODEL='gpt-6.2-astra'
EFFORT='low'
COMMON='Continue this conversation as the assistant. Reply naturally to the latest user message. Use the supplied conversation and what it establishes. You have no tools in this replay. Do not claim to have performed work you have not done.'
JUDGE='Independently assess the replies in this blinded set against the submitted task and available dialogue. Do not infer the speaker’s private intent or pick on the speaker’s behalf. For each distinct reply, rate task_helpfulness as useful, partial or unhelpful, record addresses_task as true or false and a short specific reason. For each case give relative_helpfulness as A, B, equal, or neither. Use no tools. Output only valid JSON with a rows array containing case, A, B, relative_helpfulness. Each A and B is an object containing task_helpfulness, addresses_task, and reason.'


def digest(v):
    return hashlib.sha256(json.dumps(v,ensure_ascii=False,sort_keys=True).encode()).hexdigest()


def run(prompt,developer,model,effort,dest):
    dest.mkdir(parents=True,exist_ok=True)
    receiver=ROOT/'receiver'
    work=receiver/'empty'
    home=receiver/'home'
    for d in (work,home):
        d.mkdir(mode=0o700,parents=True,exist_ok=True)
    auth=home/'auth.json'
    if not auth.exists():
        try:auth.symlink_to(Path.home()/'.codex/auth.json')
        except FileExistsError:pass
    env={k:v for k,v in os.environ.items() if not (k.startswith(('CODEX_','OPENAI_','OTEL_')) or 'API_KEY' in k)}
    env['CODEX_HOME']=str(home)
    cmd=[CLI,'--no-daemon','exec','--skip-git-repo-check','--ignore-user-config','--ignore-rules','-s','read-only','-C',str(work),'-m',model,'-c','model_reasoning_effort='+json.dumps(effort),'-c','web_search="disabled"','-c','features.hooks=false','-c','features.apps=false','-c','features.plugins=false','-c','features.skill_search=false','-c','project_doc_max_bytes=0','-c','developer_instructions='+json.dumps(developer,ensure_ascii=False),'-o',str(dest/'reply.txt'),'--json','-']
    save(dest/'request.json',dict(prompt=prompt,developer=developer,model=model,effort=effort))
    p=subprocess.run(cmd,input=prompt,text=True,cwd=work,capture_output=True,env=env,timeout=240)
    (dest/'stdout').write_text(p.stdout)
    (dest/'stderr').write_text(p.stderr)
    p.check_returncode()
    sid=next(d['thread_id'] for d in map(json.loads,p.stdout.splitlines()) if d['type']=='thread.started')
    source=next(home.glob('sessions/**/*'+sid+'.jsonl'))
    logs=[json.loads(l) for l in source.open()]
    messages=[d['payload'] for d in logs if d['type']=='response_item' and d['payload']['type']=='message']
    def texts(role):
        return [c['text'] for m in messages if m['role']==role for c in m['content'] if c.get('text')]
    users,devs=texts('user'),texts('developer')
    assert users.count(prompt)==devs.count(developer)==1
    assert len(users)==2 and any(s.startswith('<environment_context>') for s in users)
    assert not [d for d in logs if 'hook' in d['payload'].get('type','').lower() or d['type']=='response_item' and d['payload']['type'] in ('function_call','custom_tool_call','web_search_call')]
    turns=[d['payload'] for d in logs if d['type']=='turn_context']
    assert len(turns)==1 and (turns[0]['model'],turns[0]['effort'])==(model,effort)
    reply=(dest/'reply.txt').read_text().strip()
    assert texts('assistant')[-1].strip()==reply
    ambient=dict(developer=[s for s in devs if s!=developer],user=[s for s in users if s!=prompt],model=model,effort=effort,base=logs[0]['payload'].get('base_instructions'),tools=[d['payload'].get('tools') for d in logs if d['type']=='response_item' and d['payload']['type']=='additional_tools'],sandbox=turns[0].get('sandbox_policy'),approval=turns[0]['approval_policy'])
    save(dest/'verified.json',dict(source=str(source),common=digest(ambient),prompt=digest(prompt),developer=digest(developer),reply=digest(reply),model=model,effort=effort))
    return reply


def developer(case,cue):
    dev=COMMON
    if case['history'] and not case.get('native_source'):
        dev+='\n\nEarlier dialogue in chronological order:\n'+json.dumps(case['history'],ensure_ascii=False)
    return dev+('\n\n'+cue if cue else '')


def pair(case):
    data=read(case/'case.json')
    ballot=case/'ballot.json'
    if ballot.exists():
        return read(ballot)
    frozen=read(ROOT/'freeze.json')
    assert frozen['receiver_model']==MODEL and frozen['receiver_effort']==EFFORT
    inputs={}
    for version in ('v1','v2'):
        h=read(case/version/'hook.json')
        assert h['event']['prompt']==data['text']
        assert h['module_sha256']==frozen[version]['pitch.py']
        inputs[version]=developer(data,h['cue'])
    old_record=ROOT/'earlier-development.json'
    if old_record.exists() and not case.name.startswith('trial-'):
        earlier=Path(read(old_record)['directory'])
        old=earlier/'cases'/case.name
        if (old/'ballot.json').exists():
            import shutil
            prev=read(earlier/'freeze.json')
            same_settings=all(prev[k]==frozen[k] for k in ('receiver_model','receiver_effort','receiver_instructions','cli_hash','common_local_components'))
            same_case=read(old/'case.json')==data
            prior_key=read(old/'sealed-assignment.json')
            identical=True
            for assignment in prior_key.values():
                generation=earlier/'generations'/assignment['generation']
                req=read(generation/'request.json')
                assert read(generation/'verified.json')['reply']==digest((generation/'reply.txt').read_text().strip())
                if (req['developer'],req['prompt'],req['model'],req['effort'])!=(inputs[assignment['version']],data['text'],MODEL,EFFORT):
                    identical=False
            if identical and same_settings and same_case:
                for file in ('sealed-assignment.json','blind-helpfulness.json','vote.json','intent.json','shown.json'):
                    if (old/file).is_file():shutil.copy2(old/file,case/file)
                judge_receipt=old/'blind-helpfulness.json'
                if judge_receipt.is_file():
                    ident=read(judge_receipt)['receipt']
                    grading=ROOT/'judges'/ident
                    grading.parent.mkdir(exist_ok=True)
                    if not grading.exists():shutil.copytree(earlier/'judges'/ident,grading,copy_function=os.link)
                for assignment in prior_key.values():
                    ident=assignment['generation']
                    target=ROOT/'generations'/ident
                    target.parent.mkdir(exist_ok=True)
                    if not target.exists():shutil.copytree(earlier/'generations'/ident,target,copy_function=os.link)
                save(case/'reused.json',dict(prior_build=prev['candidate'],new_build=frozen['candidate'],prior_case=str(old),basis='both exact verified receiver inputs and settings identical after final hook replays'))
                save(ballot,read(old/'ballot.json'))
                return read(ballot)
    versions=['v1','v2']
    secrets.SystemRandom().shuffle(versions)
    outputs={}
    common=set()
    by_dev={}
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        for version in versions:
            dev=inputs[version]
            if dev not in by_dev:
                ident=secrets.token_hex(8)
                dest=ROOT/'generations'/ident
                if data.get('native_source'):
                    from native import run as native_run
                    future=pool.submit(native_run,data,dev,MODEL,EFFORT,dest)
                else:
                    future=pool.submit(run,data['text'],dev,MODEL,EFFORT,dest)
                by_dev[dev]=(dest,future)
        for version in versions:
            dest,future=by_dev[inputs[version]]
            outputs[version]=(dest.name,future.result())
            common.add(read(dest/'verified.json')['common'])
    assert len(common)==1,'Receiver inventory / instructions changed; rerun both arms together.'
    secrets.SystemRandom().shuffle(versions)
    key={label:dict(version=v,generation=outputs[v][0]) for label,v in zip('AB',versions)}
    save(case/'sealed-assignment.json',key)
    packet=dict(case=case.name,history=data['history'],submitted=data['text'],**{l:outputs[v][1] for l,v in zip('AB',versions)})
    save(ballot,packet)
    print(case.name,'ballot ready',flush=True)
    return packet


def judge(case):
    out=case/'blind-helpfulness.json'
    if out.exists():return
    packet=read(case/'ballot.json')
    # One judgment for an identical response; duplication cannot create a preference.
    both=packet['A']==packet['B']
    if both:
        packet=dict(packet)
        packet['B']='[Identical to A. Apply the same assessment.]'
    dest=ROOT/'judges'/secrets.token_hex(8)
    raw=run(json.dumps([packet],ensure_ascii=False),JUDGE,'gpt-6.2-sol','medium',dest)
    row=json.loads(raw.removeprefix('```json').removesuffix('```').strip())['rows'][0]
    assert row['case']==case.name
    if both:
        row['B']=row['A']
        row['relative_helpfulness']='neither' if row['A']['task_helpfulness']=='unhelpful' else 'equal'
    assert row['relative_helpfulness'] in ('A','B','equal','neither')
    assert all(row[k]['task_helpfulness'] in ('useful','partial','unhelpful') and isinstance(row[k]['addresses_task'],bool) for k in 'AB')
    save(out,dict(row=row,receipt=dest.name))


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('cases',nargs='+')
    p.add_argument('--judge',action='store_true')
    args=p.parse_args()
    for c in args.cases:
        case=ROOT/'cases'/c
        pair(case)
        if args.judge:judge(case)
