"""Speech level conditioning: static bounded gain, no denoising or dry mix."""
import numpy as np

def active_rms(x,rate=22050):
    x=np.asarray(x,dtype=np.float32)
    if x.ndim!=1 or not len(x) or not np.isfinite(x).all():raise ValueError("Invalid signal")
    if type(rate)!=int or not 8000<=rate<=96000:raise ValueError("Invalid rate")
    frame=max(1,rate//50)
    # Include the partial last frame without diluting it with zero padding.
    n=len(x)//frame
    frames=x[:n*frame].reshape(n,frame)
    rms=np.sqrt(np.einsum("ij,ij->i",frames,frames,dtype=np.float64)/frame) if n else np.empty(0)
    if len(x)%frame:rms=np.append(rms,np.sqrt(np.mean(x[n*frame:].astype(np.float64)**2)))
    peak=float(np.max(rms))
    if peak<.003:return 0.
    active=rms[rms>=max(.003,peak*.10)]
    return float(np.sqrt(np.mean(active**2))) if len(active) else 0.

def condition_speech(x,rate=22050,target=.075,max_db=12.):
    x=np.asarray(x,dtype=np.float32)
    rms=active_rms(x,rate)
    if not 0<target<=.2 or not 0<=max_db<=12:raise ValueError("Invalid gain settings")
    if not rms:return x.copy(),1.
    bound=10**(max_db/20)
    gain=min(float(np.clip(target/rms,1/bound,bound)),.95/max(float(np.max(np.abs(x))),1e-9))
    return (x*gain).astype(np.float32),gain

def match_active(source,wet,rate=22050,max_db=12.):
    source=np.asarray(source,dtype=np.float32);wet=np.asarray(wet,dtype=np.float32)
    if wet.shape!=source.shape or not 0<=max_db<=12:raise ValueError("Invalid level matching")
    a,b=active_rms(source,rate),active_rms(wet,rate)
    bound=10**(max_db/20)
    desired=float(np.clip(a/b,1/bound,bound)) if a and b else 1.
    gain=min(desired,.98/max(float(np.max(np.abs(wet))),1e-9))
    return (wet*gain).astype(np.float32),float(20*np.log10(gain))
