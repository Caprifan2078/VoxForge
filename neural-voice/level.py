"""Bounded RMS level matching; deliberately not an LUFS meter or compressor."""
import numpy as np


def match_level(source, converted, max_db=3.0, peak_limit=.98):
    source=np.asarray(source,dtype=np.float32)
    converted=np.asarray(converted,dtype=np.float32)
    if source.ndim!=1 or converted.shape!=source.shape or not len(source):
        raise ValueError('Invalid audio shape')
    if not np.isfinite(source).all() or not np.isfinite(converted).all():
        raise ValueError('Non-finite audio')
    if not 0<=max_db<=6 or not 0<peak_limit<=1:
        raise ValueError('Invalid level limit')
    src=float(np.sqrt(np.mean(source.astype(np.float64)**2)))
    dst=float(np.sqrt(np.mean(converted.astype(np.float64)**2)))
    if src<.001 or dst<.001:
        raise ValueError('Audio too quiet to match safely')
    bound=10**(max_db/20)
    desired=float(np.clip(src/dst,1/bound,bound))
    gain=min(desired,peak_limit/max(float(np.max(np.abs(converted))),1e-9))
    return (converted*gain).astype(np.float32),float(20*np.log10(gain))
