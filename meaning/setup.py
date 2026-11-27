"""Install pitch-meaning (offline voice cues) into ~/Library/Application Support/Pitch/meaning. Idempotent.

Network is used only here, to fetch the pinned model and Python wheels. The runtime is offline.
  python3 meaning/setup.py                 # normal install
  python3 meaning/setup.py --home DIR      # configured location
  python3 meaning/setup.py --assets DIR    # copy model files from a local, checksum-verified cache
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import urllib.request

REPO = 'pipecat-ai/voice-reader'
REVISION = '268fea4e14ce57410f033f75f8026060e5cc3419'   # rc6, staged 2026-11-11
BASE_URL = f'https://huggingface.co/{REPO}/resolve/{REVISION}/voice-reader-tiny/'
ARTIFACTS = {
    'model.int8.onnx': 'ca218fa645bc278422dff45a2f6bad50305d87fc6c2628f24b7ee2b6d0881d13',
    'config.json': '493fd57c9ee69f646b0f391b49ee82907d03d57dc1c8ff3586907456f323afdc',
    'MANIFEST.json': '69bd7b70d83b8be30192f3a36bcf0833ab7d3dea3dbfb2dc8875eea839630ff1',
}
PACKAGES = ['numpy==2.5.5', 'onnxruntime==1.32.0', 'soundfile==0.14.0', 'soxr==1.0.0']
SRC = Path(__file__).resolve().parent
LIB_FILES = ('reader.py', 'whisper_features.py', 'policy.md', 'LICENSE-pipecat', 'NOTICE.md')


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def write_atomic(path, data, mode=0o644):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
        tmp = Path(f.name)
    tmp.chmod(mode)
    tmp.replace(path)


def fetch(name, target, assets):
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as dst:
        tmp = Path(dst.name)
        with ((assets / name).open('rb') if assets else urllib.request.urlopen(BASE_URL + name, timeout=120)) as src:
            shutil.copyfileobj(src, dst)
    if digest(tmp) != ARTIFACTS[name]:
        tmp.unlink()
        raise SystemExit(f'{name}: checksum mismatch, refusing to install')
    tmp.chmod(0o644)
    tmp.replace(target)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--home', type=Path, default=Path.home() / 'Library/Application Support/Pitch/meaning')
    ap.add_argument('--assets', type=Path)
    args = ap.parse_args()
    home = args.home.expanduser().resolve()
    for sub in ('model', 'lib', 'bin'):
        (home / sub).mkdir(parents=True, exist_ok=True)
    py = home / 'venv/bin/python'
    if not py.exists():
        subprocess.run(['uv', 'venv', '--python', '3.12', str(home / 'venv')], check=True)
    subprocess.run(['uv', 'pip', 'install', '-q', '--python', str(py), *PACKAGES], check=True)
    for name in ARTIFACTS:
        target = home / 'model' / name
        if not (target.is_file() and digest(target) == ARTIFACTS[name]):
            fetch(name, target, args.assets)
    manifest = json.loads((home / 'model/MANIFEST.json').read_text())
    if manifest['files']['model.int8.onnx']['sha256'] != ARTIFACTS['model.int8.onnx']:
        raise SystemExit('upstream MANIFEST disagrees with pinned model hash')
    write_atomic(home / 'model/PIN.json', json.dumps({'repo': REPO, 'revision': REVISION, 'variant': 'tiny',
                                                      'precision': 'int8', 'license': 'BSD-2-Clause'}, indent=1).encode())
    for name in LIB_FILES:
        write_atomic(home / 'lib' / name, (SRC / name).read_bytes())
    launcher = f'#!/bin/sh\nexec "{py}" -I -B "{home}/lib/reader.py" "$@"\n'
    write_atomic(home / 'bin/pitch-meaning', launcher.encode(), 0o755)
    print(home / 'bin/pitch-meaning')


if __name__ == '__main__':
    main()
