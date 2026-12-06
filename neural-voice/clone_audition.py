"""Compare real model outputs locally; no automated identity scoring or upload."""
import numpy as np
from voice_converter import read_wav,write_wav,mix_rendered,mix_rendered_spectral,validate_wet_mix
from reference_quality import trim_reference_edges

def audition(model,source,reference,directory,cancel=lambda:False,progress=lambda n:None,trim=False,match_volume=True,wet_mix=1.,strengths=(.45,.65,1.)):
    wet_mix=validate_wet_mix(wet_mix)
    strengths=tuple(strengths)
    if len(strengths)!=3 or len(set(strengths))!=3 or any(type(v) not in (int,float) or not np.isfinite(v) or not .01<=v<=1 for v in strengths):
        raise ValueError("Invalid comparison strengths")
    if len({round(v*100) for v in strengths})!=3:raise ValueError("Duplicate comparison filenames")
    from pathlib import Path
    directory=Path(directory)
    if not directory.is_dir() or any(directory.iterdir()):raise ValueError("Нужна новая пустая папка для сравнения")
    x=read_wav(source);ref=read_wav(reference)
    if trim:ref,_=trim_reference_edges(ref)
    rows=[]
    for amount in strengths:
        if cancel():raise InterruptedError("Сравнение отменено")
        progress(len(rows)+1)
        z,stats=model.convert(x,ref,seed=0,strength=amount,match_volume=match_volume)
        if cancel():raise InterruptedError("Сравнение отменено")
        if z.shape!=x.shape or not np.isfinite(z).all():raise ValueError("Некорректный результат")
        if wet_mix!=1:z=mix_rendered(x,z,wet_mix)
        path=directory/f"voice-{round(amount*100)}.wav"
        write_wav(path,z)
        rows.append({"strength":round(amount*100),"path":path,"seconds":stats["seconds"],"compute":stats["inference_seconds"],"wet_mix":wet_mix})
    return rows

def audition_mix(model,source,reference,directory,strength=.45,cancel=lambda:False,progress=lambda n:None,trim=False,match_volume=True):
    """One conversion, three controlled wet mixes. No repeated inference."""
    strength=validate_wet_mix(strength)
    from pathlib import Path
    directory=Path(directory)
    if not directory.is_dir() or any(directory.iterdir()):raise ValueError("Нужна новая пустая папка для сравнения")
    if cancel():raise InterruptedError("Сравнение отменено")
    x=read_wav(source);ref=read_wav(reference)
    if trim:ref,_=trim_reference_edges(ref)
    if cancel():raise InterruptedError("Сравнение отменено")
    progress(1)
    z,stats=model.convert(x,ref,seed=0,strength=strength,match_volume=match_volume)
    if z.shape!=x.shape or not np.isfinite(z).all():raise ValueError("Некорректный результат")
    rows=[]
    for wet in (.5,.75,1.):
        if cancel():raise InterruptedError("Сравнение отменено")
        progress(len(rows)+1)
        path=directory/f"mix-{round(wet*100)}.wav"
        write_wav(path,mix_rendered(x,z,wet))
        rows.append({"strength":round(strength*100),"path":path,"seconds":stats["seconds"],
                     "compute":stats["inference_seconds"] if not rows else 0.,"wet_mix":wet})
    return rows


def audition_spectral_mix(model,source,reference,directory,strength=.45,cancel=lambda:False,progress=lambda n:None,trim=False,match_volume=True):
    """Create phase-preserving spectral A/B WAVs; preview-only, never changes defaults."""
    if type(strength) not in (int,float) or not np.isfinite(strength) or not .01<=strength<=1:
        raise ValueError("Invalid spectral audition strength")
    from pathlib import Path
    directory=Path(directory)
    if not directory.is_dir() or any(directory.iterdir()):raise ValueError("Нужна новая пустая папка для сравнения")
    if cancel():raise InterruptedError("Сравнение отменено")
    x=read_wav(source);ref=read_wav(reference)
    if trim:ref,_=trim_reference_edges(ref)
    if cancel():raise InterruptedError("Сравнение отменено")
    progress(1)
    z,stats=model.convert(x,ref,seed=0,strength=float(strength),match_volume=match_volume)
    if z.shape!=x.shape or not np.isfinite(z).all():raise ValueError("Некорректный результат")
    rows=[]
    for wet in (.25,.5,.75,1.):
        if cancel():raise InterruptedError("Сравнение отменено")
        mixed=mix_rendered_spectral(x,z,wet)
        path=directory/f"spectral-{round(wet*100)}.wav"
        write_wav(path,mixed)
        rows.append({"strength":round(strength*100),"path":path,"seconds":stats["seconds"],
                     "compute":stats["inference_seconds"] if len(rows)==0 else 0.,
                     "wet_mix":wet,"mix_type":"spectral"})
        progress(len(rows)+1)
    return rows

def dispose_audition(temp,stop_audio,destroy):
    """Attempt all cleanup steps even if a playback backend or widget fails."""
    try:
        try:stop_audio()
        finally:destroy()
    finally:temp.cleanup()
