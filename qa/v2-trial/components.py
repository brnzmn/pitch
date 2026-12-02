"""Attest frozen local products and shared receiver/model components at each real case."""
import argparse
import hashlib
from pathlib import Path
import subprocess
import time
from inventory import ROOT,read,save
from receiver import CLI,LIVE_CLI


def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def stamp(p):
    s=p.stat()
    return [s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns]


def deployed(p):
    original=Path(LIVE_CLI).parent.parent
    pinned=ROOT/'builds/receiver-cli'
    if (pinned.exists() or (ROOT/'receiver-package.json').exists()) and p.is_relative_to(original):
        return pinned/p.relative_to(original)
    return p


def support_files():
    support=Path.home()/'Library/Application Support/Pitch'
    cli=Path(LIVE_CLI).resolve().parent
    found={cli/'../CodexCLI.app/Contents/MacOS/codex',cli/'codex-code-mode-host',cli/'codex-exec-server'}
    for mask in ('*/lib/**/*.py','*/model/**/*.json','*/model/**/*.txt','effort/releases/*/*.py','calibration/normal.*'):
        found.update(support.glob(mask))
    return {str(p.resolve()) for p in found if deployed(p.resolve()).is_file()}


def register():
    frozen=read(ROOT/'freeze.json')
    target=ROOT/'component-lock.json'
    if target.exists():raise ValueError('Component lock already registered')
    baseline={str(ROOT/'builds'/v/k):h for v in ('v1','v2') for k,h in frozen[v].items()}
    baseline.update(frozen['common_local_components'])
    baseline[LIVE_CLI]=frozen['cli_hash']
    extra=support_files()
    for path in extra:
        file=deployed(Path(path))
        # Additional dependencies recorded after initial setup must predate the freeze.
        if file.stat().st_mtime>frozen['epoch']:raise RuntimeError('Dependency changed since freeze: '+path)
        baseline[path]=sha(file)
    save(target,dict(epoch=time.time(),expected=baseline,extra=sorted(extra),cli=frozen['cli']))
    diff=verify()
    if diff:raise RuntimeError(diff)


def verify():
    target=ROOT/'component-lock.json'
    if not target.is_file():return ['component lock missing']
    baseline=read(target)
    cache_file=ROOT/'component-verification-cache.json'
    old=read(cache_file) if cache_file.exists() else {}
    new={}
    errors=[]
    if set(baseline['extra'])!=support_files():errors.append('set of shared inference or CLI files changed')
    frozen=read(ROOT/'freeze.json')
    for v in ('v1','v2'):
        base=ROOT/'builds'/v
        names={str(f.relative_to(base)) for f in base.rglob('*') if f.is_file() and '__pycache__' not in f.parts}
        if names!=set(frozen[v]):errors.append(f'{v} hook package file list changed')
    for path,wanted in baseline['expected'].items():
        p=deployed(Path(path))
        try:
            sig=stamp(p)
            prior=old.get(path)
            h=prior['sha'] if prior and prior['stamp']==sig else sha(p)
            if stamp(p)!=sig:errors.append(path+' changed during hash check')
            if h!=wanted:errors.append(path+' hash mismatch')
            new[path]=dict(stamp=sig,sha=h)
        except OSError as exc:errors.append(path+' '+type(exc).__name__)
    save(cache_file,new)
    return errors


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--register',action='store_true')
    if p.parse_args().register:register()
    failures=verify()
    if failures:raise SystemExit(failures)
    print('Verified',len(read(ROOT/'component-lock.json')['expected']),'frozen local files')
