"""Replay the exact committed warm production path on public WAVs using a private in-memory fixture."""
import argparse
import contextlib
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import wave


def dump(path,value):
    path.write_text(json.dumps(value,indent=2,ensure_ascii=False)+"\n")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo',type=Path,required=True);p.add_argument('--revision',required=True)
    p.add_argument('--baseline',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--cache',type=Path,default=Path.home()/'Library/Caches/Pitch/meaning-eval')
    p.add_argument('--render-donor-wording',action='store_true',help='Render each donor against its own transcript before swapping the entire resulting note')
    a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    cohort=json.loads((a.baseline/'cohort.json').read_text())
    aligned=json.loads((a.baseline/'alignments.json').read_text())
    keys={row['key']:row for row in cohort}
    support=Path.home()/'Library/Application Support/Pitch'
    defaults={'PITCH_ANALYZER':support/'runtime/plugin/bin/pitch-analyze','PITCH_ALIGNER':support/'align/bin/pitch-align',
              'PITCH_LAUGHER':support/'laugh/bin/pitch-laugh','PITCH_MEANING_READER':support/'meaning/bin/pitch-meaning'}
    tools={k:Path(os.getenv(k) or v) for k,v in defaults.items()}
    binary_hashes={k:sha(v) for k,v in tools.items()}
    revision=subprocess.check_output(['git','-C',a.repo,'rev-parse',a.revision],text=True).strip()
    with tempfile.TemporaryDirectory(prefix='pitch-public-engine-') as temp:
        snapshot=Path(temp);plugin=snapshot/'plugin';plugin.mkdir()
        modules = subprocess.check_output(['git', '-C', a.repo, 'ls-tree', '--name-only', f'{revision}:plugin'],
                                          text=True).splitlines()
        for name in modules:
            if name.endswith('.py'):
                (plugin/name).write_bytes(subprocess.check_output(['git','-C',a.repo,'show',f'{revision}:plugin/{name}']))
        sys.path.insert(0,str(plugin))
        os.environ.update({k:str(v) for k,v in tools.items()})
        os.environ.update(PITCH_NEUTRAL_REFERENCE='',PITCH_FEEDBACK_DB=str(snapshot/'absent.sqlite'), PITCH_STATE_DIR=str(snapshot/'state'))
        import pitch
        def swapped_text(row):
            return keys[row['swapped']]['text'] if a.render_donor_wording else row['text']
        combos={(row['key'],row['text']) for row in cohort}|{(row['swapped'],swapped_text(row)) for row in cohort}
        def replay(combo):
            donor,text=combo
            wav=a.cache/'wav'/(keys[donor]['wav']+'.wav')
            assert sha(wav)==aligned[donor]['wavSha256']
            with wave.open(str(wav)) as raw:duration=raw.getnframes()/raw.getframerate()
            db=sqlite3.connect(':memory:')
            try:
                db.execute('CREATE TABLE History (transcriptEntityId TEXT, audio BLOB)')
                db.execute('INSERT INTO History VALUES (?, ?)',(donor,wav.read_bytes()))
                row={'transcriptEntityId':donor,'pastedText':text,'formattedText':text,'duration':duration}
                with contextlib.closing(pitch.state_connection()) as state:
                    events=pitch.analyze(db,[row],120,state=state,warm=True)
                assert all(e['kind'] != 'speaker_confirmed' for e in events)
                rendered = pitch.context(events, text) if a.render_donor_wording else pitch.context(events)
                return combo,{'context':rendered if events else '', 'events':events,'donor':donor}
            finally: db.close()
        with ThreadPoolExecutor(2) as pool: contexts=dict(pool.map(replay,sorted(combos)))
        assert binary_hashes=={k:sha(v) for k,v in tools.items()},'Deployed binary changed during evaluation'
        cases=[dict(row,variants={'text':{'context':'','events':[]},
            'correct':contexts[(row['key'],row['text'])],'swapped':contexts[(row['swapped'],swapped_text(row))]}) for row in cohort]
        dump(a.out/'cases.json',cases)
        dump(a.out/'sources.json',{'source_revision':revision,'source_sha256':{p.name:sha(p) for p in plugin.glob('*.py')},
            'executables_sha256':binary_hashes,'cohort_sha256':sha(a.baseline/'cohort.json'),
            'audio_text_combinations':len(combos),'swapped_donor_wording':a.render_donor_wording,
            'mode':'Committed warm analyze() and context(), no personal calibration or feedback'})
    print('Prepared',len(cases),'public recordings;',sum(any('focusWord' in e for e in c['variants']['correct']['events']) for c in cases),'with grounded focus',flush=True)

if __name__=='__main__': main()
