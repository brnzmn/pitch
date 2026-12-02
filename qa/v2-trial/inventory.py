"""Find original client submissions without inspecting Pitch claims or replies."""
import argparse
import collections
import datetime as dt
import difflib
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import time
import unicodedata

ROOT = Path(os.environ.get('PITCH_REVIEW_DIR') or (Path.home() / 'Library/Application Support/Pitch/Reviews/v2-trial-20261202')).resolve()
FLOW = Path.home() / 'Library/Application Support/Wispr Flow/flow.sqlite'
INSTALL = '2026-11-27T05:27:01Z'
REVIEW = '2026-12-01T23:41:57Z'
CLOSE = '2027-01-02T00:03:00Z'
PITCH_CHAT = '01a21b5c-0963-7a83-a456-9b6799c6b7b0'
FIELDS = 'transcriptEntityId,timestamp,app,status,isArchived,duration,pastedText,formattedText,micDevice'


def epoch(value):
    return dt.datetime.fromisoformat(value.replace(' +', '+').replace('Z', '+00:00')).timestamp()


def normalize(value):
    return ' '.join(unicodedata.normalize('NFC', value or '').split())


def save(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2))
    tmp.replace(path)


def read(path):
    return json.loads(path.read_text())


def connect():
    db = sqlite3.connect(FLOW.as_uri() + '?mode=ro', uri=True)
    db.row_factory = sqlite3.Row
    db.execute('pragma query_only=ON')
    return db


def history(db):
    assert set(FIELDS.split(',') + ['audio']) <= {r['name'] for r in db.execute('pragma table_info(History)')}
    return [dict(r) for r in db.execute('select ' + FIELDS + ',length(audio) audio_bytes from History where timestamp is not null order by timestamp')]


def target(r):
    return r['app'] == 'com.openai.codex' and r['status'] == 'formatted' and not r['isArchived'] and r['duration'] and normalize(r['pastedText'] or r['formattedText'])


def finish(r):
    return epoch(r['timestamp']) + (r['duration'] or 0)


def events(floor, ceiling, incremental=False):
    paths = []
    for dirname in ('sessions','archived_sessions'):
        paths.extend((Path.home()/'.codex'/dirname).rglob('*.jsonl'))
    ledger=ROOT/'original-item-index.json'
    cached=read(ledger) if incremental and ledger.exists() else {}
    if cached.get('floor')!=floor:cached={}
    cursors=cached.get('cursors',{})
    found={q['item']:q for q in cached.get('events',[])}
    counts = collections.Counter()
    for path in paths:
        if path.stat().st_mtime < floor:
            continue
        with path.open('rb') as f:
            try:
                meta = json.loads(f.readline())['payload']
            except (ValueError, KeyError):
                continue
            if meta.get('originator') != 'Codex Desktop' or meta.get('thread_source') == 'subagent' or isinstance(meta.get('source'),dict) and 'subagent' in meta['source']:
                continue
            counts['desktop_logs'] += 1
            previous=cursors.get(str(path),{})
            if incremental and previous.get('inode')==path.stat().st_ino and previous.get('offset',0)<=path.stat().st_size:
                f.seek(previous['offset'])
                last_line=previous['line']
                starts=previous['starts']
            else:
                last_line=1
                starts={}
            last_offset=f.tell()
            for line, raw in enumerate(f,last_line+1):
                if not raw.endswith(b'\n'):break
                last_line=line
                last_offset=f.tell()
                if b'"UserMessage"' not in raw and b'"task_started"' not in raw:
                    continue
                try:
                    d = json.loads(raw)
                except ValueError:
                    continue
                p = d['payload']
                if d['type'] != 'event_msg':
                    continue
                if p['type'] == 'task_started':
                    starts[p.get('turn_id')] = epoch(d['timestamp'])
                    continue
                item = p.get('item', {})
                if p['type'] != 'item_completed' or item.get('type') != 'UserMessage' or not item.get('client_id') or p.get('thread_id') != meta.get('id'):
                    continue
                at = epoch(d['timestamp'])
                if not floor <= at <= ceiling:
                    continue
                txt = '\n'.join(c['text'] for c in item['content'] if c.get('type') == 'text')
                event = dict(at=at, timestamp=d['timestamp'], session=meta['id'], turn=p['turn_id'], item=item['id'], text=txt, nontext=[c['type'] for c in item['content'] if c['type']!='text'], path=str(path), line=line, started=starts.get(p['turn_id']))
                found.setdefault(item['id'],event)
            if incremental:cursors[str(path)]=dict(offset=last_offset,line=last_line,starts=dict(list(starts.items())[-6:]),inode=path.stat().st_ino)
    if incremental:save(ledger,dict(floor=floor,cursors=cursors,events=list(found.values())))
    return list(found.values()),dict(counts)


def link(rows, event):
    """Retain unresolved edits for blinded human provenance review before selection."""
    now = event['at']
    text = normalize(event['text'])
    exact, edited = [], []
    for i, row in enumerate(rows):
        if not target(row) or not -3 <= now-finish(row) <= 102:
            continue
        words = ''
        group = []
        next_start = None
        for prior in reversed(rows[:i+1]):
            s = normalize(prior['pastedText'] or prior['formattedText'])
            if not s:
                continue
            if not target(prior) or next_start is not None and not -3 <= next_start-finish(prior) <= 90:
                break
            next_start = epoch(prior['timestamp'])
            words = normalize(s+' '+words)
            group.insert(0,prior['transcriptEntityId'])
            if words == text:
                exact.append(group.copy())
            elif len(words) >= 16 and (words in text or difflib.SequenceMatcher(None,words,text,autojunk=False).quick_ratio() >= .65):
                edited.append(group.copy())
            if len(words) > len(text)*2+100:
                break
    return exact, edited


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prospective', action='store_true')
    args = parser.parse_args()
    with connect() as db:
        rows = history(db)
    if args.prospective:
        floor = max(epoch('2026-12-02T00:03:00Z'), read(ROOT/'freeze.json')['epoch'])
    else:
        floor = min(finish(r) for r in rows if target(r) and r['audio_bytes']) - 105
    at = time.time()
    items, scan = events(floor,min(at,epoch(CLOSE)),args.prospective)
    by_id = {r['transcriptEntityId']:r for r in rows}
    linked = []
    import bisect
    starts = [epoch(r['timestamp']) for r in rows]
    for e in sorted(items,key=lambda q:(q['at'],q['item'])):
        recent = rows[bisect.bisect_left(starts,e['at']-3700):bisect.bisect_right(starts,e['at']+3)]
        exact, edited = link(recent,e)
        near=[r['transcriptEntityId'] for r in recent if target(r) and -3<=e['at']-finish(r)<=102]
        if exact or edited or args.prospective and near:
            linked.append(dict(**e, exact=exact,possible_edited=edited, nearby_recordings=near,has_audio=len(exact)==1 and all(by_id[k]['audio_bytes'] for k in exact[0])))
    if args.prospective:
        reviews = read(ROOT/'ownership.json') if (ROOT/'ownership.json').exists() else {}
        slots, seen = [], set()
        for e in linked:
            choice = reviews.get(e['item'],{})
            family=choice.get('lineage_root',e['session'])
            if family in seen:continue
            if choice.get('status')=='exclude':
                continue
            if choice.get('status')!='ordinary' or not choice.get('recordings'):
                # Chronological reservation cannot skip an unresolved earlier send.
                break
            if not set(choice['recordings']) <= set(e['nearby_recordings']+sum(e['exact']+e['possible_edited'],[])):
                raise ValueError('Unrecognized capture')
            seen.add(family)
            slots.append(dict(**e,recordings=choice['recordings'],history_status='requires observer bracket',audio_status='retained' if all(by_id[k]['audio_bytes'] for k in choice['recordings']) else 'missing'))
            if len(slots)==24:
                break
        existing=read(ROOT/'prospective.json')['slots'] if (ROOT/'prospective.json').exists() else []
        if [(e['item'],e['recordings']) for e in slots[:len(existing)]]!=[(e['item'],e['recordings']) for e in existing]:
            raise RuntimeError('Reserved sample changed; reconcile original receipts before proceeding')
        save(ROOT/'prospective.json',dict(at=at,scan=scan,review_queue=linked,slots=slots,remaining=24-len(slots)))
        print('Prospective submissions requiring review:',len(linked),'reserved:',len(slots))
        return
    eligible = [r for r in rows if target(r) and r['audio_bytes']]
    summary = {}
    for name,lo,hi in [('pre_install',0,epoch(INSTALL)),('review',epoch(INSTALL),epoch(REVIEW)),('after_review',epoch(REVIEW),at)]:
        turns = [e for e in linked if lo<=e['at']<hi and e['has_audio']]
        summary[name] = dict(captures=sum(lo<=finish(r)<hi for r in eligible),exact_original_turns=len(turns),exact_conversations=len({e['session'] for e in turns}))
    pool = [e for e in reversed(linked) if e['has_audio'] and e['at']<epoch(INSTALL) and e['session']!=PITCH_CHAT and not e['nontext'] and not e['text'].lstrip().startswith('<')]
    samples = {}
    for e in pool:
        samples.setdefault(e['session'],e)
    panel = list(samples.values())[:24]
    save(ROOT/'inventory.json',dict(at=at,scan=scan,summary=summary,linked=linked,panel=panel))
    print(json.dumps(dict(scan=scan,summary=summary,retrospective_panel=len(panel)),indent=2))


if __name__ == '__main__':
    main()
