"""Research-only bounded phase alignment; production Stitcher unchanged."""
import numpy as np

def alignment(tail,head,rate):
    # Compare interior of overlap with a bounded +/- 3 ms lag.
    radius=min(round(rate*.003),len(tail)//8)
    if radius<1:return 0
    a=tail[radius:-radius].astype(np.float64)
    a=a-a.mean()
    aa=float(a@a)
    if aa<1e-8:return 0
    def score(lag):
        b=head[radius+lag:len(tail)-radius+lag].astype(np.float64)
        b=b-b.mean()
        bb=float(b@b)
        return float(a@b)/max(1e-12,(aa*bb)**.5) if bb>1e-8 else -1.
    zero=score(0)
    # Prefer the smallest displacement on near ties.
    best=max(range(-radius,radius+1),key=lambda k:(score(k)-.01*abs(k)/radius,-abs(k)))
    value=score(best)
    if best==0 or value<.7 or value-zero<.12:return 0
    return best

def join(windows,hop,overlap,rate,method):
    if method not in ("fixed","aligned") or not windows or not 1<=overlap<hop:raise ValueError("Invalid join")
    fade=(.5-.5*np.cos(np.linspace(0,np.pi,overlap,dtype=np.float32))).astype(np.float32)
    pieces=[];tail=None;ratios=[];lags=[]
    for v in windows:
        v=np.asarray(v,dtype=np.float32)
        if v.shape!=(hop+overlap,) or not np.isfinite(v).all() or np.max(np.abs(v))>.981:raise ValueError("Invalid block")
        out=v[:hop].copy()
        if tail is not None:
            lag=alignment(tail,out[:overlap],rate) if method=="aligned" else 0
            if lag:
                # Warp only this head, returning smoothly to its nominal time
                # by the end of the overlap; no inserted or removed samples.
                indices=np.arange(overlap,dtype=np.float64)
                shifted=indices+lag*(1-fade.astype(np.float64))
                head=np.interp(shifted,np.arange(len(v)),v).astype(np.float32)
            else:head=out[:overlap]
            out[:overlap]=tail*(1-fade)+head*fade
            ref=float(np.sqrt((np.mean(tail*tail)+np.mean(v[:overlap]**2))*.5))
            if ref>.003:ratios.append(float(np.sqrt(np.mean(out[:overlap]**2)))/ref)
            lags.append(lag)
        pieces.append(out);tail=v[hop:].copy()
    wet=np.concatenate(pieces)
    jumps=[float(abs(wet[k*hop]-wet[k*hop-1])) for k in range(1,len(windows))]
    return wet,{"overlap_rms_ratio":float(np.mean(ratios)) if ratios else 1.,"max_boundary_jump":max(jumps,default=0.),"aligned_seams":sum(k!=0 for k in lags),"max_lag_samples":max((abs(k) for k in lags),default=0)}

def self_test():
    rate=22050;hop=6615;overlap=1323
    x=(.2*np.sin(np.arange(hop*4+overlap)*.06)).astype(np.float32)
    windows=[x[k*hop:k*hop+hop+overlap].copy() for k in range(4)]
    for method in ("fixed","aligned"):
        z,stats=join(windows,hop,overlap,rate,method)
        assert np.allclose(z,x[:hop*4],atol=1e-7) and stats["aligned_seams"]==0
    tail=x[hop:hop+overlap]
    head=x[hop-20:hop-20+overlap]
    assert alignment(tail,head,rate)==20
    assert alignment(np.zeros(overlap),head,rate)==0
    print("PASS phase join identity, known lag and silence")
