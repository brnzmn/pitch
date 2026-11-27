"""Fetch the declared speech development partitions into an external cache.

SNE and RISC have research-use terms. WAV files are never shipped with Pitch.
The archive reader requests only directory metadata and approved member data.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import io
import json
from pathlib import Path
import struct
import subprocess
import time
import urllib.request
import zipfile
import zlib

SNE = "https://raw.githubusercontent.com/shikhabaghel/SNE-Speech-Corpus/master/"
RISC = "https://t-fukumori.net/t-fukumori-web/corpus/RISC/RISC.zip"
RISC_SPEAKERS = ("f1", "f7", "m1", "m7")


class ArchiveRange(io.RawIOBase):
    def __init__(self, url, size):
        self.url = url
        self.position = 0
        self.size = size

    def seekable(self):
        return True

    def seek(self, offset, whence=0):
        origin = [0, self.position, self.size][whence]
        self.position = origin + offset
        return self.position

    def tell(self):
        return self.position

    def read(self, count=-1):
        if count < 0:
            count = self.size - self.position
        if count <= 0:
            return b""
        first = self.position
        last = min(self.size - 1, first + count - 1)
        request = urllib.request.Request(
            f"{self.url}?pitchrange={first}-{last}", headers={"Range": f"bytes={first}-{last}"}
        )
        for attempt in range(4):
            try:
                with urllib.request.urlopen(request, timeout=45) as response:
                    if response.status != 206:
                        raise ValueError("Public corpus did not honor the range request")
                    data = response.read()
                break
            except (urllib.error.URLError, TimeoutError):
                if attempt == 3:
                    raise
                time.sleep(1 + attempt)
        self.position += len(data)
        return data


def extract_members(reader, members, destination):
    """Fetch contiguous selected members together when offsets are nearby."""
    groups = []
    for info in sorted(members, key=lambda i: i.header_offset):
        if not groups or info.header_offset > groups[-1][-1].header_offset + groups[-1][-1].compress_size + 512:
            groups.append([])
        groups[-1].append(info)

    def extract(group):
        out = [destination / Path(info.filename).name for info in group]
        if all(p.exists() for p in out):
            return
        first = group[0].header_offset
        last = group[-1].header_offset + group[-1].compress_size + 512
        local = ArchiveRange(reader.url, reader.size)
        local.seek(first)
        buf = local.read(last - first)
        for info, dest in zip(group, out):
            offset = info.header_offset - first
            name_size, extra_size = struct.unpack_from("<HH", buf, offset + 26)
            start = offset + 30 + name_size + extra_size
            payload = buf[start:start + info.compress_size]
            data = zlib.decompress(payload, -15) if info.compress_type == zipfile.ZIP_DEFLATED else payload
            if len(data) != info.file_size or zlib.crc32(data) != info.CRC:
                raise ValueError(f"Checksum failure for {dest.name}")
            dest.write_bytes(data)
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(extract, groups))


def prepare(folder):
    folder.mkdir(parents=True, exist_ok=True)
    rows = []

    def sne_record(args):
        speaker, label, number = args
        mode = ["NormalSpeech", "ShoutedSpeech"][label]
        basename = f"Spk{speaker}_s{number}.wav"
        dest = folder / f"sne-{speaker}-{label}-{number}.wav"
        if not dest.exists():
            try:
                with urllib.request.urlopen(f"{SNE}{mode}/Spk{speaker}/{basename}", timeout=30) as resp:
                    raw = resp.read()
            except urllib.error.HTTPError as error:
                if error.code == 404:
                    return None
                raise
            subprocess.run(["ffmpeg", "-y", "-nostdin", "-loglevel", "error","-i", "pipe:0",
                            "-af", "pan=mono|c0=c1", "-ar", "16000", str(dest)], input=raw,check=True)
        return {"speaker":f"sne-{speaker}", "label":label, "phrase":number, "path":str(dest)}

    tasks = [(s, y, i) for s in range(1, 5) for y in (0, 1) for i in range(1, 31)]
    with ThreadPoolExecutor(8) as pool:
        rows.extend(r for r in pool.map(sne_record,tasks) if r)
    r = ArchiveRange(RISC,310717776)
    index = zipfile.ZipFile(r)
    selection = []
    for s in RISC_SPEAKERS:
        for label, mode in enumerate(["normal","shout"]):
            for i in range(6, 46):
                n=f"{s}_{mode[0]}_{i:02}.wav"
                selection.append(index.getinfo(f"RISC/speech/{mode}/{s}/{n}"))
                rows.append({"speaker":f"risc-{s}", "label":label, "phrase":i, "path":str(folder/n)})
    extract_members(r, selection, folder)
    (folder / "manifest.json").write_text(json.dumps(rows, indent=2))
    print(f"Prepared {len(rows)} research examples from {len({r['speaker'] for r in rows})} development speakers")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    prepare(parser.parse_args().folder.resolve())
