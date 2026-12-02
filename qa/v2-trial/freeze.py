"""Pin a director-approved integrated Git revision and the installed incumbent."""
import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import time
from inventory import ROOT,epoch,read,save
from receiver import MODEL,EFFORT,COMMON,CLI

SUPPORT=Path.home()/'Library/Application Support/Pitch'


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def manifest(directory):
    return {str(p.relative_to(directory)):sha(p) for p in sorted(directory.rglob('*')) if p.is_file() and '__pycache__' not in p.parts}


def freeze(repo,revision,instant):
    if (ROOT/'freeze.json').exists():
        raise ValueError('This comparison already has a frozen pair')
    full=subprocess.check_output(['git','-C',str(repo),'rev-parse',revision+'^{commit}'],text=True).strip()
    v1=ROOT/'builds/v1'
    v2=ROOT/'builds/v2'
    v2.mkdir(parents=True,exist_ok=False)
    names=subprocess.check_output(['git','-C',str(repo),'ls-tree','-r','--name-only',full,'plugin'],text=True).splitlines()
    for name in names:
        target=v2/Path(name).relative_to('plugin')
        target.parent.mkdir(exist_ok=True,parents=True)
        target.write_bytes(subprocess.check_output(['git','-C',str(repo),'show',full+':'+name]))
    (v2/'bin').mkdir(exist_ok=True)
    shutil.copy2(repo/'plugin/bin/pitch-analyze',v2/'bin/pitch-analyze')
    assert all(sha(SUPPORT/'runtime/plugin'/p)==h for p,h in manifest(v1).items())
    dates=epoch(instant)
    assert dates<=time.time()
    tools={}
    for path in [*SUPPORT.glob('*/bin/pitch-*'),*SUPPORT.glob('*/model/*.onnx'),*SUPPORT.glob('*/model/*.safetensors'),*SUPPORT.glob('effort/releases/*/head.npz'),*SUPPORT.glob('calibration/normal.*')]:
        tools[str(path)]=sha(path)
    cli_version=subprocess.check_output([CLI,'--version'],text=True).strip()
    save(ROOT/'freeze.json',dict(epoch=dates,candidate=full,v1=manifest(v1),v2=manifest(v2),common_local_components=tools,receiver_model=MODEL,receiver_effort=EFFORT,receiver_instructions=COMMON,cli=cli_version,cli_hash=sha(Path(CLI)),remote_revision='The rollout exposes a model alias only. Generate both arms together and verify identical host settings.',app='isolated hook replay',source='incumbent installed sources; compiled candidate analyzer copied from director-approved build'))
    print(full,cli_version)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('repository',type=Path)
    p.add_argument('revision')
    p.add_argument('instant')
    a=p.parse_args()
    freeze(a.repository,a.revision,a.instant)
