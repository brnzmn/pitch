"""Compare frozen focus locations to held-out annotations after response inputs have been frozen."""
import argparse
import json
from pathlib import Path
import pyarrow.parquet as pq

p=argparse.ArgumentParser(description=__doc__);p.add_argument('out',type=Path)
p.add_argument('--cache',type=Path,default=Path.home()/'Library/Caches/Pitch/meaning-eval')
args=p.parse_args()
rows=pq.read_table(args.cache/'dl-stress/test.parquet',columns=['transcription_id','interpretation_id','stress_pattern']).to_pylist()
gold={f"st:{r['transcription_id']}:{r['interpretation_id']}":r['stress_pattern'] for r in rows}
cases=json.loads((args.out/'cases.json').read_text());checks=[]
for case in cases:
    if case['dataset']!='StressTest':continue
    truth=[n+1 for n in gold[case['key']]['indices']]
    predicted=[e['focusWord'] for e in case['variants']['correct']['events'] if 'focusWord' in e]
    checks.append(dict(case=case['key'],gold_words=gold[case['key']]['words'],gold_one_based=truth,predicted=predicted,matches=[n in truth for n in predicted]))
(args.out/'focus-audit.json').write_text(json.dumps(checks,indent=2)+'\n')
flags=[value for row in checks for value in row['matches']]
print(len(checks),'takes;',sum(flags),'of',len(flags),'emitted focus indices in annotated span')
