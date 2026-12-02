"""Install the bounded read-only survey into its private internal review directory."""
import os
import plistlib
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from inventory import ROOT,read,save

LABEL='com.baran.pitch.v2-personal-trial'
HERE=Path(__file__).resolve().parent


def install():
    if not (ROOT/'freeze.json').is_file():raise SystemExit('Freeze required')
    binary=ROOT/'bin'
    binary.mkdir(exist_ok=True,mode=0o700)
    for path in HERE.glob('*.py'):
        shutil.copy2(path,binary/path.name)
    shutil.copy2(HERE/'protocol.md',binary/'protocol.md')
    for command,script in [('vote','ballot.py'),('refresh','refresh.py')]:
        wrapper=binary/command
        wrapper.write_text('#!/bin/sh\nset -eu\ncd "$(dirname "$0")"\nexport PITCH_REVIEW_DIR="$(cd .. && pwd -P)"\nexec '+sys.executable+' "$PWD/'+script+'" "$@"\n')
        wrapper.chmod(0o700)
    folder=Path.home()/'Library/LaunchAgents'
    plist=folder/(LABEL+'.plist')
    obj=dict(Label=LABEL,ProgramArguments=[sys.executable,str(binary/'survey.py')],WorkingDirectory=str(ROOT),RunAtLoad=True,KeepAlive={'SuccessfulExit':False},ThrottleInterval=30,StandardOutPath=str(ROOT/'survey.stdout.log'),StandardErrorPath=str(ROOT/'survey.stderr.log'),ProcessType='Background',EnvironmentVariables={'PITCH_REVIEW_DIR':str(ROOT),'PYTHONUNBUFFERED':'1','PATH':'/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin'})
    raw=plistlib.dumps(obj)
    if plist.exists() and plist.read_bytes()!=raw:raise RuntimeError('Another registration already owns this survey label')
    plist.write_bytes(raw)
    plist.chmod(0o600)
    target='gui/'+str(os.getuid())
    service=target+'/'+LABEL
    exists=subprocess.run(['launchctl','print',service],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode==0
    if not exists:subprocess.run(['launchctl','bootstrap',target,str(plist)],check=True)
    state=subprocess.check_output(['launchctl','print',service],text=True)
    assert str(binary/'survey.py') in state
    print(service,ROOT)


if __name__=='__main__':install()
