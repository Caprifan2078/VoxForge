"""Bounded local recording diagnostics. Energy activity is not a speech recognizer."""
import wave
import numpy as np

def inspect_reference(path):
    with wave.open(str(path),"rb") as f:
        rate=f.getframerate();frames=f.getnframes();channels=f.getnchannels()
        if f.getsampwidth()!=2 or channels not in (1,2) or not 8000<=rate<=96000 or not rate<=frames<=rate*20:
            raise ValueError("WAV PCM16 mono/stereo, 1–20 seconds, 8–96 kHz required")
        data=f.readframes(frames)
        if len(data)!=frames*channels*2:raise ValueError("Truncated WAV")
    raw=np.frombuffer(data,dtype="<i2").reshape(frames,channels)
    x=raw.astype(np.float32)/32768
    mono=x.mean(axis=1)
    peak=float(np.max(np.abs(x)))
    clip=float(np.mean((raw>=32760)|(raw<=-32760)))
    rms=float(np.sqrt(np.mean(mono*mono)))
    dc=float(abs(np.mean(mono)))
    block=max(1,rate//50)
    n=frames//block
    levels=np.sqrt(np.mean(mono[:n*block].reshape(n,block)**2,axis=1))
    # A relative threshold catches silence in recordings at varying levels.
    threshold=max(.003,float(np.percentile(levels,95))*.08)
    active=levels>=threshold
    active_seconds=float(np.sum(active)*block/rate)
    # Includes noise and music; no claim that these are speech seconds.
    warnings=[]
    if rms<.01:warnings.append("very_quiet")
    if clip>.001:warnings.append("clipping")
    if dc>.03:warnings.append("dc_offset")
    if active_seconds<2:warnings.append("short_active")
    if active_seconds<frames/rate*.4:warnings.append("mostly_quiet")
    channel_rms=float(np.sqrt(np.mean(x*x)))
    if channels==2 and channel_rms>.01 and rms<channel_rms*.25:warnings.append("stereo_cancellation")
    return {"seconds":frames/rate,"rate":rate,"channels":channels,"peak":peak,
            "rms_dbfs":float(20*np.log10(max(rms,1e-10))),"clipped_fraction":clip,
            "active_seconds":active_seconds,"dc_offset":dc,"warnings":warnings}

def trim_reference_edges(signal,rate=22050):
    """Optional edge-only energy trimming, no denoising or internal pause removal.
    Return a copy, at least one second long, preserving 120 ms boundary context."""
    x=np.asarray(signal,dtype=np.float32)
    if type(rate)!=int or not 8000<=rate<=96000 or x.ndim!=1 or not rate<=len(x)<=rate*20+1 or not np.isfinite(x).all():
        raise ValueError("Invalid reference audio")
    step=rate//50
    padded=np.pad(x,(0,(-len(x))%step))
    levels=np.sqrt(np.mean(padded.reshape(-1,step)**2,axis=1))
    threshold=max(.003,float(np.percentile(levels,95))*.08)
    active=np.flatnonzero(levels>=threshold)
    if not len(active):raise ValueError("Reference too quiet to trim")
    margin=round(rate*.12)
    start=max(0,int(active[0])*step-margin)
    end=min(len(x),(int(active[-1])+1)*step+margin)
    # A model needs at least one second; expand instead of padding new audio.
    missing=max(0,rate-(end-start))
    start=max(0,start-missing//2)
    end=min(len(x),max(end,start+rate))
    start=min(start,end-rate)
    return x[start:end].copy(),{"removed_seconds":(len(x)-(end-start))/rate,"retained_seconds":(end-start)/rate}
