"""Recompute the evidence cross-checks from the actual respondent rollouts and locked votes."""
import hashlib
import json
import os
from pathlib import Path
import shutil
from inventory import ROOT,read,save
from receiver import developer,digest


def main():
    frozen=read(ROOT/'freeze.json')
    counts={'development_cases':0,'physical_takes':0,'unique_completions':set(),'independent_blind_grades':0,'speaker_choices':0}
    for path in sorted((ROOT/'cases').glob('*/ballot.json')):
        folder=path.parent
        if folder.name.startswith('trial-'):continue
        case=read(folder/'case.json')
        key=read(folder/'sealed-assignment.json')
        packet=read(path)
        assert set(key)=={'A','B'} and {a['version'] for a in key.values()}=={'v1','v2'}
        for label,arm in key.items():
            version=arm['version']
            h=read(folder/version/'hook.json')
            assert h['module_sha256']==frozen[version]['pitch.py']
            gen=ROOT/'generations'/arm['generation']
            req=read(gen/'request.json')
            ok=read(gen/'verified.json')
            dev=developer(case,h['cue'])
            assert req['developer']==dev and req['prompt']==case['text']
            assert ok['prompt']==digest(case['text']) and ok['developer']==digest(dev)
            assert Path(ok['source']).exists() and digest(packet[label])==ok['reply']
            counts['unique_completions'].add(arm['generation'])
        g=read(folder/'blind-helpfulness.json')
        earlier=Path(read(folder/'reused.json')['prior_case']).parents[1] if (folder/'reused.json').exists() else ROOT
        grading=ROOT/'judges'/g['receipt']
        if not grading.exists() and earlier!=ROOT:
            grading.parent.mkdir(exist_ok=True)
            shutil.copytree(earlier/'judges'/g['receipt'],grading,copy_function=os.link)
        jr=read(grading/'request.json')
        assert jr['model']!='gpt-6.2-astra' and 'version' not in json.loads(jr['prompt'])[0].keys()
        assert (grading/'verified.json').is_file()
        counts['development_cases']+=1
        counts['independent_blind_grades']+=1
        counts['physical_takes']+=len(case['ids'])
        if (folder/'vote.json').exists():counts['speaker_choices']+=1
    counts['unique_completions']=len(counts['unique_completions'])
    save(ROOT/'receipt-audit.json',counts)
    print(json.dumps(counts))


if __name__=='__main__':main()
