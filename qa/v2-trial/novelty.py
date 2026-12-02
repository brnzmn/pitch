"""Reserve new original conversations whose entire ancestry was unavailable at freeze."""
import json
from pathlib import Path
from inventory import ROOT,epoch,read,save,PITCH_CHAT


def originals():
    for group in ('sessions','archived_sessions'):
        yield from (Path.home()/'.codex'/group).rglob('*.jsonl')


def meta(path):
    with path.open('rb') as f:return json.loads(f.readline())['payload']


def register():
    floor=read(ROOT/'freeze.json')['epoch']
    prior={PITCH_CHAT}
    source_counts={}
    for path in originals():
        try:q=meta(path)
        except (ValueError,KeyError,OSError):continue
        if q.get('originator')=='Codex Desktop' and not (q.get('thread_source')=='subagent' or isinstance(q.get('source'),dict) and 'subagent' in q['source']):
            if q.get('timestamp') and epoch(q['timestamp'])<=floor:prior.add(q['id'])
    source_counts['original_desktop_at_or_before_freeze']=len(prior)
    field=ROOT.parent/'field-review-2026-12-02/field/audit.json'
    reviewed={e['session'] for e in read(field)['events']}
    development={e['session'] for e in read(ROOT/'inventory.json')['linked']}
    prior.update(reviewed|development)
    source_counts.update(previous_field_sessions=len(reviewed),archive_inventory_sessions=len(development))
    save(ROOT/'excluded-conversations.json',dict(freeze_epoch=floor,known=sorted(prior),source_counts=source_counts))
    return len(prior)


def inspect(path,registration):
    q=meta(path)
    visited=[]
    known=set(registration['known'])
    while True:
        k=q.get('id')
        if not k or k in visited or not q.get('timestamp'):
            return False,None,'original source ancestry unavailable'
        visited.append(k)
        if k in known or epoch(q['timestamp'])<=registration['freeze_epoch']:
            return False,None,'original conversation or ancestor existed before the final freeze'
        parent=q.get('forked_from_id')
        if not parent:return True,k,'new original conversation with verified post-freeze lineage'
        paths=[p for p in originals() if p.name.endswith(parent+'.jsonl')]
        if len(paths)!=1:return False,None,'unable to verify original fork ancestry'
        q=meta(paths[0])


if __name__=='__main__':print('Known pre-freeze conversations:',register())
