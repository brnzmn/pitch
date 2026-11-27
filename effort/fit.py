"""Fit a regularized effort head against speaker-disjoint out-of-fold predictions.

Run with the development venv (numpy, scikit-learn, scipy). Training requires
only cached fixed features. All scoring at runtime uses numpy dot products.
"""
from collections import Counter, defaultdict
from pathlib import Path
import argparse
import json
import numpy as np
from scipy.special import expit
from sklearn.linear_model import LogisticRegression


def representations(row, kind):
    a,h=row
    return a if kind=="acoustic" else np.column_stack([a,h])


def records(data, vectors):
    examples = json.loads((data / "manifest.json").read_text())+json.loads((data/"avid.json").read_text())
    groups=defaultdict(list)
    missing=[]
    for r in examples:
        path=vectors/(Path(r["path"]).stem+".npz")
        with np.load(path) as v:
            views={}
            for k in ("clean","limited"):
                if k+"_a" in v:views[k]=(v[k+"_a"],v[k+"_h"])
        if "clean" in views:
            groups[r["speaker"]].append((r["phrase"],r["label"],Path(r["path"]).stem,views))
        refnum=12 if r["speaker"].startswith("risc-") else 1
        if r["phrase"]!=refnum:
            for condition in ("clean","limited"):
                if condition not in views:
                    missing.append((r["label"],r["speaker"].split("-")[0],condition,0.0))
    return groups,missing


def design(groups,kind):
    X=[];y=[];speakers=[];sources=[];ids=[];condition=[];phrases=[]
    for speaker,rows in sorted(groups.items()):
        refnum=12 if speaker.startswith("risc-") else 1
        ref=next((r for r in rows if r[0]==refnum and r[1]==0),None)
        if ref is None:continue
        calibration=representations(ref[3]["clean"],kind).mean(0)
        for phrase,label,stem,views in rows:
            if phrase==refnum:continue
            for view,vec in views.items():
                x=representations(vec,kind)
                for features in x:
                    X.append(np.r_[features,features-calibration])
                    y.append(label); speakers.append(speaker); sources.append(speaker.split("-")[0])
                    ids.append(stem); condition.append(view);phrases.append(phrase)
    return [np.asarray(z) for z in (X,y,speakers,sources,ids,condition,phrases)]


def learn(x,y,sp,ids,kind,regularization):
    # Each speaker and label contribute equally, despite duration and corpus size.
    n_per_file=Counter(ids)
    n_per_group=Counter((t,l) for t,l,_ in set(zip(sp,y,ids)))
    w=np.array([1/(n_per_file[i]*n_per_group[s,l]) for s,l,i in zip(sp,y,ids)])
    w*=len(w)/w.sum()
    mu=np.average(x,weights=w,axis=0)
    sigma=np.maximum(np.sqrt(np.average((x-mu)**2,weights=w,axis=0)),1e-3)
    dim=x.shape[1]//2
    # Equalize the expected contribution of the spectral and embedding blocks.
    factors=np.full(dim,np.sqrt(90),dtype=float)
    if kind!="acoustic":factors[90:]=np.sqrt(dim-90)
    scale=np.tile(factors,2)*sigma
    m=LogisticRegression(C=regularization,solver="liblinear",max_iter=300)
    m.fit((x-mu)/scale,y,sample_weight=w)
    weight=m.coef_[0]/scale
    bias=m.intercept_[0]-weight@mu
    return weight,bias


def summarized(y,ids,sources,views,p):
    keys=defaultdict(list)
    for i,k in enumerate(zip(ids,views)):
        keys[k].append(i)
    out=[]
    for (name,view),ii in keys.items():
        out.append((int(y[ii[0]]),str(sources[ii[0]]),view,float(np.max(p[ii]))))
    return out


def threshold(rows):
    # Choose the lowest threshold giving <= 5% false-positive clips in EACH
    # clean and peak-limited source cell. Test corpora never enter this choice.
    targets=[]
    for source in set(r[1] for r in rows):
        for view in ("clean","limited"):
            vals=sorted(r[3] for r in rows if r[:3]==(0,source,view))
            if vals:
                allowed=int(.05*len(vals))
                targets.append(np.nextafter(vals[len(vals)-allowed-1],np.inf))
    return float(max(.5,max(targets)))


def counts(rows,t):
    result={}
    for source in sorted(set(r[1] for r in rows)):
        for view in ("clean","limited"):
            subset=[r for r in rows if r[1:3]==(source,view)]
            pos=sum(r[0] for r in subset);neg=len(subset)-pos
            result[f"{source}/{view}"]={"tp":sum(r[0]==1 and r[3]>=t for r in subset),"pos":pos,
                                        "fp":sum(r[0]==0 and r[3]>=t for r in subset),"neg":neg}
    return result


def fit(data,vectors,out,report):
    groups,missing=records(data,vectors)
    reports=[];best=None
    for kind in ("acoustic","fusion"):
        x,y,sp,src,ids,views,phrases=design(groups,kind)
        # One held-out speaker from each source per fold where available. No
        # calibration clip is a scored example or a training example.
        folds={}
        for source in sorted(set(src)):
            speaker_ids=sorted(set(sp[src==source]))
            for i,s in enumerate(speaker_ids):folds[s]=i % 4
        fold=np.array([folds[s] for s in sp]); p=np.zeros(len(x))
        c=5.0
        for k in range(4):
            use=fold!=k
            w,b=learn(x[use],y[use],sp[use],ids[use],kind,c)
            p[~use]=expit(x[~use]@w+b)
        rows=summarized(y,ids,src,views,p)+missing
        cut=threshold(rows); table=counts(rows,cut)
        # Product positives are shouted takes. AVID very loud is a training proxy.
        merit=np.mean([v["tp"]/v["pos"] for key,v in table.items() if not key.startswith("avid/")])
        record={"features":kind,"threshold":float(cut),"mean_shout_recall":float(merit),
                "windows":len(x),"development_speakers":len(set(sp)),"counts":table}
        reports.append(record)
        if best is None or merit>best[0]:best=(merit,kind,cut,learn(x,y,sp,ids,kind,c))
        print(json.dumps(record),flush=True)
    _,kind,cut,(w,b)=best
    x,y,sp,src,ids,views,phrases=design(groups,kind)
    # A second split tests unfamiliar sentences. The selected model, regularization
    # and threshold are already fixed. Phrases are balanced across production modes.
    f=phrases%4
    phrase_prob=np.zeros(len(x))
    for k in sorted(set(f)):
        use=f!=k
        ww,bb=learn(x[use],y[use],sp[use],ids[use],kind,5.0)
        phrase_prob[~use]=expit(x[~use]@ww+bb)
    phrase_table=counts(summarized(y,ids,src,views,phrase_prob)+missing,cut)
    np.savez_compressed(out,kind=kind,weight=w.astype("float32"),bias=float(b),
                        threshold=float(cut),version=1)
    report.write_text(json.dumps({"selection":"speaker-disjoint; 5% FPR cap per source and gain condition",
                                 "selected":kind,"candidates":reports,"held_out_phrases":phrase_table},indent=2)+"\n")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ["data","vectors","out","report"]:p.add_argument(arg,type=Path)
    a=p.parse_args()
    fit(a.data,a.vectors,a.out,a.report)
