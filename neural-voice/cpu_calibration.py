"""Bounded opt-in CPU calibration on a synthetic fixture; no microphone."""
import hashlib
import math
import statistics
import time
import numpy as np
from reference_pool import reference_mode

def choose_threads(rows):
    if not rows:raise ValueError("No measurements")
    for n,s in rows.items():
        if type(n)!=int or not 1<=n<=8 or len(s)!=3 or any(not math.isfinite(x) or x<=0 for x in s):
            raise ValueError("Invalid CPU measurements")
    best=min(max(s) for s in rows.values())
    # Prefer fewer threads when worst measured times differ by at most 5%.
    return min(n for n,s in rows.items() if max(s)<=best*1.05)

def _validate_settings(strength,match_volume):
    if type(strength) not in (int,float) or not math.isfinite(strength) or not 0<strength<=1:
        raise ValueError("Invalid calibration strength")
    if type(match_volume)!=bool:raise ValueError("Invalid calibration volume matching")


def live_calibration_key(path,candidates,reference,pooled,speech_mode,strength,match_volume):
    """Reuse a measured CPU choice only for the same LIVE settings and audio."""
    _validate_settings(strength,match_volume)
    ref=np.asarray(reference,dtype=np.float32)
    if ref.ndim!=1 or not 22050<=len(ref)<=441001 or not np.isfinite(ref).all():
        raise ValueError("Invalid calibration reference")
    return (path,tuple(candidates),reference_mode(pooled),bool(speech_mode),float(strength),
            match_volume,hashlib.sha256(ref.tobytes()).digest())


def calibrate(get_model,reference,candidates,cancel,progress=None,clock=time.perf_counter,*,strength=.65,match_volume=False):
    _validate_settings(strength,match_volume)
    ref=np.asarray(reference,dtype=np.float32)
    if ref.ndim!=1 or not 22050<=len(ref)<=441001 or not np.isfinite(ref).all():
        raise ValueError("Invalid calibration reference")
    if not candidates or len(candidates)>4 or len(set(candidates))!=len(candidates) or any(type(n)!=int or not 1<=n<=8 for n in candidates):
        raise ValueError("Invalid CPU candidates")
    # Use a complete highest-energy second; identical input for each candidate.
    energy=np.r_[0.,np.cumsum(ref.astype(np.float64)**2)]
    index=int(np.argmax(energy[22050:]-energy[:-22050]))
    source=ref[index:index+22050].copy()
    if np.sqrt(np.mean(source*source))<.003:raise ValueError("Silent calibration fixture")
    rows={}
    for n in candidates:
        if cancel():raise InterruptedError("CPU calibration cancelled")
        if progress:progress({"phase":"calibration","threads":n})
        model=get_model(n)
        times=[]
        for i in range(4):
            if cancel():raise InterruptedError("CPU calibration cancelled")
            start=clock()
            z,_=model.convert(source,ref,seed=42,strength=strength,match_volume=match_volume)
            elapsed=clock()-start
            if z.shape!=source.shape or not np.isfinite(z).all() or np.max(np.abs(z))>.981:
                raise ValueError("Invalid calibration output")
            if i:times.append(elapsed)
        rows[n]=times
        del model
    if cancel():raise InterruptedError("CPU calibration cancelled")
    best=choose_threads(rows)
    return {"threads":best,"profiles":[{"threads":n,"median_ms":statistics.median(s)*1000,
             "max_ms":max(s)*1000} for n,s in rows.items()]}


class AutoThreads:
    """One session-only calibration result per active model configuration."""
    def __init__(self):
        self.key=None
        self.threads=None
    def select(self,key,measure,cancel):
        if cancel():raise InterruptedError("CPU calibration cancelled")
        if self.key==key and self.threads is not None:return self.threads
        result=measure()
        if cancel():raise InterruptedError("CPU calibration cancelled")
        n=result["threads"]
        if type(n)!=int or not 1<=n<=8:raise ValueError("Invalid measured CPU choice")
        self.key=key;self.threads=n
        return n
