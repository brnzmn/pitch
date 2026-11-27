"""Apply the local learned vocal-effort head using a separate normal-voice reference."""
import argparse
import json
import math
import os
from pathlib import Path
import sys
import numpy as np
from features import Encoder, SR, load, windows


class Detector:
    def __init__(self, model):
        with np.load(model, allow_pickle=False) as data:
            if int(data["version"]) != 1:
                raise ValueError("Unknown effort head format")
            self.kind=str(data["kind"])
            self.weight=data["weight"].copy()
            self.bias=float(data["bias"])
            self.threshold=float(data["threshold"])
        self.encoder=Encoder() if self.kind=="fusion" else None
        self.cached_key=None
        self.cached_reference=None

    def descriptor(self, row):
        return row[2] if self.kind=="acoustic" else np.r_[row[2],row[3]]

    def reference(self, path):
        if not path:
            return None
        path=Path(path)
        try:
            stat=path.stat()
        except OSError:
            return None
        key=(path.resolve(),stat.st_mtime_ns,stat.st_size)
        if self.cached_key != key:
            x=load(path)
            rows=windows(x,self.encoder) if len(x) <= 30*SR else []
            self.cached_reference=np.mean([self.descriptor(row) for row in rows],axis=0) if rows else None
            self.cached_key=key
        return self.cached_reference

    def score(self, path, reference):
        x=load(path)
        duration=len(x)/SR
        ref=self.reference(reference)
        cues=[]
        if ref is None:
            return {"duration":duration,"cues":[],"status":"missing_normal_reference"}
        chunk=12*SR
        context=2*SR
        for pos in range(0,len(x),chunk):
            begin=max(0,pos-context)
            end=min(len(x),pos+chunk+context)
            for start,stop,a,h in windows(x[begin:end],self.encoder):
                start+=begin/SR
                stop+=begin/SR
                middle=(start+stop)/2*SR
                if not pos <= middle < min(len(x),pos+chunk):
                    continue
                vector=a if self.kind=="acoustic" else np.r_[a,h]
                logit=float(np.r_[vector,vector-ref] @ self.weight + self.bias)
                prob=1/(1+math.exp(-float(np.clip(logit,-60,60))))
                if prob<self.threshold:
                    continue
                if cues and start<=cues[-1]["end"]:
                    cues[-1]["end"]=max(cues[-1]["end"],round(stop,3))
                    cues[-1]["confidence"]=max(cues[-1]["confidence"],round(prob,4))
                else:
                    cues.append({"kind":"shout","start":round(start,3),"end":round(stop,3),
                                 "confidence":round(prob,4)})
        return {"duration":duration,"cues":cues,"status":"ok"}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("wav",type=Path,nargs="?")
    p.add_argument("--reference",default=os.environ.get("PITCH_NEUTRAL_REFERENCE",str(
        Path.home()/"Library/Application Support/Pitch/calibration/normal.wav")))
    p.add_argument("--model",type=Path,default=Path(__file__).with_name("head.npz"))
    p.add_argument("--serve",action="store_true",help="read one JSON {audio, reference?} object per line")
    args=p.parse_args()
    if not args.serve and not args.wav:p.error("provide a WAV path or use --serve")
    detector=Detector(args.model)
    if not args.serve:
        print(json.dumps(detector.score(args.wav,args.reference),allow_nan=False))
        return
    for line in sys.stdin:
        try:
            request=json.loads(line)
            answer=detector.score(request["audio"],request.get("reference",args.reference))
        except (KeyError,ValueError,OSError,RuntimeError) as exc:
            answer={"error":str(exc)}
        print(json.dumps(answer,allow_nan=False),flush=True)


if __name__=="__main__":
    main()
