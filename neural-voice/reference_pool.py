"""Bounded reference-segment consensus. Signal/embedding heuristics, not speaker authentication."""
import numpy as np

RATE=22050
REFERENCE_MODES=("whole","pooled","robust")

def reference_mode(value):
    if type(value)==bool:return "pooled" if value else "whole"
    if type(value)!=str or value not in REFERENCE_MODES:raise ValueError("Invalid reference mode")
    return value

def select_windows(signal,rate=RATE):
    x=np.asarray(signal,dtype=np.float32)
    if type(rate)!=int or not 8000<=rate<=96000 or x.ndim!=1 or not 3*rate<=len(x)<=20*rate+1 or not np.isfinite(x).all():
        raise ValueError("Устойчивый эталон: нужен WAV 3–20 с")
    width=len(x) if len(x)<=4*rate else 3*rate
    count=1 if width==len(x) else min(5,max(2,len(x)//(2*rate)+1))
    starts=np.unique(np.rint(np.linspace(0,len(x)-width,count)).astype(np.int64))
    step=rate//50
    selected=[]
    for start in starts:
        seg=x[start:start+width]
        n=len(seg)//step
        levels=np.sqrt(np.mean(seg[:n*step].reshape(n,step)**2,axis=1))
        threshold=max(.003,float(np.percentile(levels,95))*.08)
        active=float(np.mean(levels>=threshold))
        rms=float(np.sqrt(np.mean(seg*seg)))
        clipped=float(np.mean(np.abs(seg)>=.995))
        dc=float(abs(np.mean(seg)))
        if active<.5 or rms<.008 or clipped>.005 or dc>.04:continue
        selected.append((int(start),seg.copy(),active))
    if not selected:raise ValueError("Устойчивый эталон: нет пригодных фрагментов; проверьте уровень и перегрузку")
    return selected,len(starts)

def consensus(embeddings,weights):
    raw=np.asarray(embeddings,dtype=np.float32)
    q=np.asarray(weights,dtype=np.float64)
    if raw.ndim!=4 or raw.shape[1:]!=(1,256,1) or not 1<=len(raw)<=5 or q.shape!=(len(raw),) or not np.isfinite(raw).all() or not np.isfinite(q).all() or np.any(q<=0):
        raise ValueError("Invalid reference candidates")
    z=raw.reshape(len(raw),256).astype(np.float64)
    norms=np.linalg.norm(z,axis=1)
    if np.any(norms<=1e-8):raise ValueError("Empty reference embedding")
    z/=norms[:,None]
    sim=np.clip(z@z.T,-1.,1.)
    agreement=sim>=.70
    np.fill_diagonal(agreement,True)
    medoid=int(np.argmax(agreement.sum(axis=1)*len(raw)+sim.mean(axis=1)))
    keep=np.flatnonzero(agreement[medoid])
    if len(raw)>1 and (len(keep)<2 or 2*len(keep)<=len(raw)):
        raise ValueError("Устойчивый эталон: фрагменты слишком различаются; используйте одну чистую запись")
    weights=q[keep]/q[keep].sum()
    result=np.sum(raw[keep]*weights.astype(np.float32)[:,None,None,None],axis=0,dtype=np.float32)
    if not np.isfinite(result).all() or np.linalg.norm(result)<=1e-8:raise ValueError("Invalid reference consensus")
    return result,{"inliers":int(len(keep)),"medoid":medoid,"indices":keep.tolist(),
                   "min_medoid_cosine":float(np.min(sim[medoid,keep])) if len(keep)>1 else None}

def robust_embedding(signal,encode,rate=RATE):
    selected,windows=select_windows(signal,rate)
    values=[encode(seg) for _,seg,_ in selected]
    pooled,details=consensus(values,[.5+.5*active for _,_,active in selected])
    details.update(windows=windows,usable=len(selected),single_segment=len(selected)==1,
                   starts_seconds=[start/rate for start,_,_ in selected])
    return pooled,details
