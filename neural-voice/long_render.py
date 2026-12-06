"""Offline long render, separate from experimental real-time streaming."""
from pathlib import Path
import time
import wave
import numpy as np
from voice_converter import RATE,MAX_SECONDS,VoiceConverter,read_wav,write_wav,run,mix_rendered_by_method,validate_wet_mix,validate_mix_method
from reference_quality import trim_reference_edges
from speech_conditioning import active_rms

MAX_LONG=120
HOP=8*RATE
OVERLAP=RATE//5

def _has_activity(source):
    # Detect brief activity without diluting it over an eight-second block.
    # Check a second frame alignment so a boundary cannot hide a short burst.
    shift=RATE//100
    return active_rms(source,RATE)>0 or (len(source)>shift and active_rms(source[shift:],RATE)>0)


def render_long(x,reference,model,strength,match_volume,cancel=lambda:False,progress=lambda n,total:None):
    x=np.asarray(x,dtype=np.float32)
    if x.ndim!=1 or not RATE<=len(x)<=MAX_LONG*RATE+1 or not np.isfinite(x).all():
        raise ValueError("Invalid source duration")
    if type(strength) not in (float,int) or not np.isfinite(strength) or not 0<=strength<=1:raise ValueError("Strength must be 0..1")
    if cancel():raise InterruptedError("Cancelled")
    if strength==0:return x.copy(),{"blocks":0,"model_calls":0,"silent_blocks":0}
    count=(len(x)+HOP-1)//HOP
    fade=(.5-.5*np.cos(np.linspace(0,np.pi,OVERLAP,dtype=np.float32))).astype(np.float32)
    out=np.empty_like(x);tail=None;calls=0;silent=0
    for i in range(count):
        if cancel():raise InterruptedError("Cancelled")
        start=i*HOP
        n=min(HOP,len(x)-start)
        # When the final remainder is already covered by the preceding
        # converted overlap, reuse it instead of inferring a mostly padded
        # window (which can lose the final phoneme).
        if tail is not None and n<=OVERLAP and start+n==len(x):
            out[start:start+n]=tail[:n]
            progress(i+1,count)
            continue
        # Pad only the end of the last window to satisfy the existing model contract.
        # The padding is never emitted and does not change the result duration.
        source=x[start:min(len(x),start+HOP+OVERLAP)]
        wanted=max(RATE,n+OVERLAP)
        v=np.pad(source,(0,max(0,wanted-len(source))))
        if not _has_activity(source):
            z=np.zeros_like(v);silent+=1
        else:
            z,_=model.convert(v,reference,seed=42+i,strength=strength,match_volume=match_volume);calls+=1
            if z.shape!=v.shape or not np.isfinite(z).all() or np.max(np.abs(z))>.981:
                raise ValueError("Invalid long render block")
        if cancel():raise InterruptedError("Cancelled")
        piece=z[:n].copy()
        if tail is not None:
            k=min(n,OVERLAP)
            piece[:k]=tail[:k]*(1-fade[:k])+piece[:k]*fade[:k]
        out[start:start+n]=piece
        tail=z[n:n+OVERLAP].copy()
        progress(i+1,count)
    if cancel():raise InterruptedError("Cancelled")
    if not calls or not np.isfinite(out).all() or float(np.sqrt(np.mean(out*out)))<.001:
        raise ValueError("No usable converted audio")
    return out,{"blocks":count,"model_calls":calls,"silent_blocks":silent}

def run_extended(source,reference,output,model_dir,model=None,cancel=lambda:False,strength=1.,match_volume=False,trim_reference=False,progress=lambda n,total:None,wet_mix=1.,mix_method="waveform"):
    wet_mix=validate_wet_mix(wet_mix);mix_method=validate_mix_method(mix_method)
    out=Path(output).resolve()
    if out in (Path(source).resolve(),Path(reference).resolve()):raise ValueError("Output must not overwrite original or reference")
    if out.suffix.lower()!=".wav" or not out.parent.is_dir():raise ValueError("Choose valid WAV output")
    with wave.open(str(source),"rb") as f:
        short=f.getnframes()<=MAX_SECONDS*f.getframerate()
    if short:return run(source,reference,output,model_dir,model=model,cancel=cancel,strength=strength,match_volume=match_volume,trim_reference=trim_reference,wet_mix=wet_mix,mix_method=mix_method)
    start=time.perf_counter()
    if cancel():raise InterruptedError("Cancelled")
    x=read_wav(source,max_seconds=MAX_LONG);ref=read_wav(reference)
    trim_stats=None
    if trim_reference:ref,trim_stats=trim_reference_edges(ref,RATE)
    if cancel():raise InterruptedError("Cancelled")
    if model is None:model=VoiceConverter(model_dir)
    z,stats=render_long(x,ref,model,strength,match_volume,cancel,progress)
    if cancel():raise InterruptedError("Cancelled")
    if wet_mix!=1:z=mix_rendered_by_method(x,z,wet_mix,mix_method)
    if cancel():raise InterruptedError("Cancelled")
    write_wav(out,z,max_seconds=MAX_LONG)
    stats.update(seconds=len(x)/RATE,inference_seconds=time.perf_counter()-start,cpu_threads=model.threads,long_render=True,wet_mix=wet_mix,mix_method=mix_method)
    if trim_stats is not None:stats["reference_trim"]=trim_stats
    return stats
