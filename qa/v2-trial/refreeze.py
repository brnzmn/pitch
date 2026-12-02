"""Start a new evidence directory and re-run every candidate hook at the new frozen build."""
import argparse
import os
from pathlib import Path
import shutil
from freeze import freeze,manifest
from inventory import ROOT,read,save


def copy(source,target):
    target.parent.mkdir(parents=True,exist_ok=True)
    if source.is_dir():
        shutil.copytree(source,target,copy_function=os.link,ignore=shutil.ignore_patterns('__pycache__'))
    else:
        os.link(source,target)


def main(prior,repo,rev,instant):
    assert prior!=ROOT and not ROOT.exists()
    ROOT.mkdir(mode=0o700,parents=True)
    copy(prior/'builds/v1',ROOT/'builds/v1')
    copy(prior/'inventory.json',ROOT/'inventory.json')
    for p in (prior/'cases').iterdir():
        if not (p/'case.json').exists() or p.name.startswith('trial-'):continue
        for name in ('case.json','source.sqlite','v1/hook.json'):
            copy(p/name,ROOT/'cases'/p.name/name)
    freeze(repo,rev,instant)
    assert read(ROOT/'freeze.json')['v1']==read(prior/'freeze.json')['v1']
    save(ROOT/'earlier-development.json',dict(directory=str(prior),candidate=read(prior/'freeze.json')['candidate']))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('prior',type=Path)
    p.add_argument('repo',type=Path)
    p.add_argument('revision')
    p.add_argument('instant')
    a=p.parse_args()
    main(a.prior,a.repo,a.revision,a.instant)
