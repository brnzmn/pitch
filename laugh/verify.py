"""Replay the independently annotated public corpus rows against the installed analyzer."""
import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import subprocess
import urllib.request

REVISION = '46f2f2057e2aa118f2c7479030b0df834e5aae72'


def fetch(row_id, path):
    query = f'dataset=hhoangphuoc%2Fbuckeye&config=default&split=test&offset={row_id}&length=1'
    with urllib.request.urlopen('https://datasets-server.huggingface.co/rows?' + query, timeout=45) as stream:
        row = json.load(stream)['rows'][0]
    url = row['row']['audio'][0]['src']
    if row['row_idx'] != row_id or f'/{REVISION}/' not in url:
        raise ValueError('Public corpus revision or row no longer matches the test manifest')
    with urllib.request.urlopen(url, timeout=45) as stream:
        data = stream.read()
        if data[:4] != b'RIFF':
            raise ValueError(f'Expected WAV for public row {row_id}')
        path.write_bytes(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', required=True, type=Path, help='directory for public WAV files')
    parser.add_argument('--analyzer', type=Path, default=Path.home() / 'Library/Application Support/Pitch/laugh/bin/pitch-laugh')
    parser.add_argument('--partition', choices=['comparison','held_out'], default='held_out')
    parser.add_argument('--fetch', action='store_true', help='download missing public recordings')
    args = parser.parse_args()
    args.cache.mkdir(parents=True, exist_ok=True)
    hits, count, drift = Counter(), Counter(), []
    with Path(__file__).with_name('benchmark.csv').open() as manifest:
        for row in csv.DictReader(manifest):
            if row['partition'] != args.partition:
                continue
            kind, idx = row['class'], int(row['row'])
            clip = args.cache / f'{kind}_{idx}.wav'
            if not clip.exists() and args.fetch:
                fetch(idx, clip)
            if hashlib.sha256(clip.read_bytes()).hexdigest() != row['sha256']:
                raise ValueError(f'Audio content changed for public row {idx}')
            p = subprocess.run([str(args.analyzer), str(clip)], check=True, capture_output=True)
            reply = json.loads(p.stdout)
            for cue in reply['cues']:
                assert cue['kind'] == 'laughter' and 0 <= cue['start'] < cue['end'] <= reply['duration']
            present = bool(reply['cues'])
            hits[kind] += present
            count[kind] += 1
            if present != bool(int(row['zencastr'])):
                drift.append(idx)
    if not count:
        raise SystemExit('No benchmark clips selected')
    print(json.dumps({'detected':hits,'examined':count,'rows_changed':drift}))
    return bool(drift)


if __name__ == '__main__':
    raise SystemExit(main())
