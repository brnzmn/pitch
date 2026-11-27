"""Prepare public, CC BY 4.0 Aalto calibrated normal/very-loud sentence proxies."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import argparse
import json
import re
import zipfile

from fetch_development import ArchiveRange, extract_members


def fetch(folder):
    folder.mkdir(parents=True,exist_ok=True)
    remote=ArchiveRange("https://zenodo.org/api/records/10524873/files/AVID.zip/content",9947986886)
    z=zipfile.ZipFile(remote)
    rows=[]
    members=[]
    # These are distinct voice-intensity proxies. The strongest recording condition is
    # named very loud; validation uses actual shout labels in RISC and SNE.
    for item in z.infolist():
        m=re.fullmatch(r"AVID/Repository 2/SENT/sp(\d+)_s1_sen(\d+)_(normal|veryloud)\.wav",item.filename)
        if m:
            speaker,phrase,label=m.groups()
            if int(speaker) in (1,5,9,13,17,21,25,29,33,37,41,45,49) and int(phrase) in (1,2,4,6,8,10):
                members.append(item)
                rows.append(dict(speaker="avid-"+speaker,phrase=int(phrase),label=int(label=="veryloud"),
                                 path=str(folder / Path(item.filename).name)))
    extract_members(remote,members,folder)
    (folder/"avid.json").write_text(json.dumps(rows,indent=2))
    print(f"Prepared {len(rows)} Aalto sentences with {len(set(r['speaker'] for r in rows))} speakers")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    fetch(parser.parse_args().folder.resolve())
