"""Install the optional offline conversational laughter analyzer on this Mac."""
import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import tempfile
import urllib.request

REVISION = '849623f8338341d7e07be00a487337e0086ec14d'
BASE_URL = f'https://huggingface.co/zencastr/laughter-detection/resolve/{REVISION}/'
ARTIFACTS = {
    'model.onnx': 'fa6445a9738c66b319d36b716d860b21703fba1fe41e1137e82ca288b04cb74f',
    'config.json': '0056eeec4cbcf8910b2eb895519703bbe9c19dc831e2292334135b213296043f',
    'laughter_core.py': 'dd958e9cab246e79a8adc3c6acdaf49ff939f59bb8ec9c2c1a21dc8d77549238',
    'LICENSE': 'c909fa17abe1fe39791a4ea4aedc228a8f1750fca4bb3f7cb8c444069349bd20',
    'LICENSE-EAT': 'f311fccd1f7ce6393cd743ab1135f62f9487e2d54f787b7d3399b6793df649c5',
}


def digest(path):
    with path.open('rb') as stream:
        h = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def write_atomic(path, data, mode=0o644):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        stream.write(data)
        tmp = Path(stream.name)
    tmp.chmod(mode)
    tmp.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--home', type=Path, default=Path.home() / 'Library/Application Support/Pitch/laugh')
    parser.add_argument('--assets', type=Path, help='copy locally cached, checksum-verified model files')
    args = parser.parse_args()
    home = args.home.expanduser().resolve()
    for sub in ('model', 'lib', 'bin'):
        (home / sub).mkdir(parents=True, exist_ok=True)
    python = home / 'venv/bin/python'
    if not python.exists():
        subprocess.run(['uv', 'venv', '--python', '3.12', str(home / 'venv')], check=True)
    subprocess.run(['uv', 'pip', 'install', '--python', str(python), 'numpy==2.5.5',
                    'onnxruntime==1.32.0', 'soundfile==0.14.0'], check=True)
    for name, expected in ARTIFACTS.items():
        target = home / 'model' / name
        if target.is_file() and digest(target) == expected:
            continue
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as dst:
            tmp = Path(dst.name)
            try:
                with ((args.assets / name).open('rb') if args.assets else urllib.request.urlopen(BASE_URL + name, timeout=120)) as src:
                    shutil.copyfileobj(src, dst)
                dst.flush()
                if digest(tmp) != expected:
                    raise ValueError(f'{name} checksum mismatch')
                tmp.replace(target)
            finally:
                tmp.unlink(missing_ok=True)
    write_atomic(home / 'lib/detect.py', Path(__file__).with_name('detect.py').read_bytes())
    launcher = b'#!/bin/sh\nset -eu\nbase=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)\nexec "$base/venv/bin/python" -I "$base/lib/detect.py" "$@"\n'
    write_atomic(home / 'bin/pitch-laugh', launcher, 0o755)
    print(home / 'bin/pitch-laugh')


if __name__ == '__main__':
    main()
