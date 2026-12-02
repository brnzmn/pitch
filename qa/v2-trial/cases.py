"""Build development cases from original receipts and hash-checked controlled audio."""
from pathlib import Path
import hashlib
import json
import sqlite3
import wave
from inventory import ROOT, PITCH_CHAT, FIELDS, connect, epoch, finish, read, save

HERE = Path(__file__).resolve().parents[2]


def dialogue(event):
    prior = []
    pending = {}
    with Path(event['path']).open('rb') as session:
        for i,raw in enumerate(session,1):
            if i>=event['line']:
                break
            if b'"response_item"' not in raw:
                continue
            d=json.loads(raw)
            if d['type']!='response_item':
                continue
            m=d['payload']
            if m['type']=='message' and m['role'] in ('user','assistant'):
                text='\n'.join(c.get('text','') for c in m.get('content',[]) if c.get('type') in ('input_text','output_text')).strip()
                if not text or text.startswith(('# AGENTS.md','<environment_context','<codex_internal_context','<subagent_notification','<agent')) or m['role']=='user' and text==event['text'].strip():
                    continue
                prior.append([m['role'],text])
            elif m['type']=='function_call' and m.get('name','').endswith('request_user_input'):
                try:
                    qs=json.loads(m['arguments'])['questions']
                except (ValueError,KeyError):
                    continue
                pending[m['call_id']] = [q.get('question',q.get('title','')) for q in qs]
                prior.append(['assistant','\n'.join(pending[m['call_id']])])
            elif m['type']=='function_call_output' and m.get('call_id') in pending:
                try:
                    ans=json.loads(m['output'])['answers']
                    prior.append(['user','\n'.join(a for values in ans.values() for a in values['answers'])])
                except (KeyError,TypeError,ValueError):
                    continue
    chosen=[]
    for msg in reversed(prior):
        if sum(len(x[1]) for x in chosen)+len(msg[1])>12000:
            break
        chosen.append(msg)
    return list(reversed(chosen)),len(prior)-len(chosen)


def capture(db, dest, event):
    ids=event['exact'][0]
    bytime=event['at']
    # Preserve unrelated recent and archived history. Availability of these rows
    # at Send is reconstructed by capture end time; archival status can change.
    columns = FIELDS + ',audio'
    from datetime import datetime, timezone
    sqltime=lambda t:datetime.fromtimestamp(t,timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
    rows=db.execute('select '+columns+' from History where timestamp>=? and timestamp<? order by timestamp',(sqltime(bytime-3700),sqltime(bytime+1))).fetchall()
    dbout=sqlite3.connect(dest/'source.sqlite')
    dbout.execute('create table if not exists History('+','.join(c for c in columns.split(','))+')')
    dbout.execute('delete from History')
    visible=[r for r in rows if finish(r)<=bytime+0.001]
    assert set(ids)<={r['transcriptEntityId'] for r in visible}
    dbout.executemany('insert into History values ('+','.join('?' for _ in columns.split(','))+')', [tuple(r) for r in visible])
    dbout.commit()
    dbout.close()
    prior,omitted=dialogue(event)
    return dict(text=event['text'], history=prior,omitted_earlier_messages=omitted,
                evidence='retrospective with reconstructed history; conversational text only, tools and attachments omitted', item=event['item'],session=event['session'],turn=event['turn'],source_line=event['line'],source_path=event['path'],at=bytime,ids=ids,first_visible=min(finish(r) for r in visible if r['transcriptEntityId'] in ids),rows=len(visible))


def main():
    inv=read(ROOT/'inventory.json')
    special=next(e for e in inv['linked'] if e['session']==PITCH_CHAT and e['has_audio'] and e['exact'][0][-1].startswith('594c04e9'))
    with connect() as db:
        for name,event in [('opinion',special)]+[(f'archive-{i:02}',e) for i,e in enumerate(inv['panel'],1)]:
            p=ROOT/'cases'/name
            p.mkdir(parents=True,exist_ok=True)
            data=capture(db,p,event)
            save(p/'case.json',data)
            print(name,len(data['history']),data['omitted_earlier_messages'],data['rows'])
    corpus=read(HERE/'qa/dialogue/baseline/cohort.json')
    alignment=read(HERE/'qa/dialogue/baseline/alignments.json')
    for r in corpus:
        name=r['wav']
        if name not in ('st-22','st-23','st-26','st-27'):
            continue
        wav=Path.home()/'Library/Caches/Pitch/meaning-eval/wav'/(name+'.wav')
        assert hashlib.sha256(wav.read_bytes()).hexdigest()==alignment[r['key']]['wavSha256']
        with wave.open(str(wav)) as fp:
            duration=fp.getnframes()/fp.getframerate()
        p=ROOT/'cases'/name
        p.mkdir(parents=True,exist_ok=True)
        with sqlite3.connect(p/'source.sqlite') as out:
            out.execute('create table if not exists History('+FIELDS+',audio)')
            out.execute('delete from History')
            out.execute('insert into History values (?,?,?,?,?,?,?,?,?,?)',(name,'2026-01-01 01:00:00.000 +00:00','com.openai.codex','formatted',0,duration,r['text'],r['text'],None,wav.read_bytes()))
        end=epoch('2026-01-01T01:00:00Z')+duration
        save(p/'case.json',dict(text=r['text'],history=r['history'],omitted_earlier_messages=0,at=end+2,first_visible=end,session='actor',turn=name,ids=[name],evidence='controlled actor, staged Send two seconds after recording',rows=1))


if __name__=='__main__':
    main()
