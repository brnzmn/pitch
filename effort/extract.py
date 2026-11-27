"""Cache fixed representations and level-distortion controls for fitting the linear head."""
import argparse
import hashlib
from pathlib import Path
import numpy as np
from features import Encoder, load, windows


def distorted(x, name):
    rng=np.random.default_rng(int.from_bytes(hashlib.sha256(name.encode()).digest()[:4],"little"))
    # Mild broad microphone coloration and peak limiting. Both labels see the
    # same distribution, so a louder file or a different polar pattern is no label.
    frequency=np.fft.rfftfreq(len(x),1/16000)
    color=np.clip(np.log2(np.maximum(frequency,80)/900),-2,2)*rng.uniform(-2.0,2.0)
    y=np.fft.irfft(np.fft.rfft(x)*10**(color/20),len(x))
    limit=np.quantile(np.abs(y),rng.uniform(.95,.995))
    return np.clip(y,-limit,limit).astype("float32")


def extract(folder, output, with_encoder):
    output.mkdir(parents=True,exist_ok=True)
    encoder=Encoder() if with_encoder else None
    done=0
    for path in sorted(folder.glob("*.wav")):
        dest=output/(path.stem+".npz")
        if dest.exists():
            continue
        x=load(path)
        saved={}
        for key,y in [("clean",x),("limited",distorted(x,path.name))]:
            vecs=windows(y, encoder)
            if vecs:
                saved[key+"_a"]=np.stack([v[2] for v in vecs])
                if with_encoder:
                    saved[key+"_h"]=np.stack([v[3] for v in vecs])
        np.savez_compressed(dest,**saved)
        done+=1
        if done%100==0:print("extracted",done,flush=True)
    print("extracted this pass",done,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--encoder",action="store_true")
    a=p.parse_args()
    extract(a.folder,a.output,a.encoder)
