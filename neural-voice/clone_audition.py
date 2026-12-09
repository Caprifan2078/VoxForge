"""Compare real model outputs locally; no automated identity scoring or upload."""
import numpy as np
from voice_converter import read_wav,write_wav,mix_rendered_by_method,validate_wet_mix,validate_mix_method,MIX_METHODS
from reference_quality import trim_reference_edges

def audition(model,source,reference,directory,cancel=lambda:False,progress=lambda n:None,trim=False,match_volume=True,wet_mix=1.,strengths=(.45,.65,1.),mix_method="waveform"):
    wet_mix=validate_wet_mix(wet_mix);mix_method=validate_mix_method(mix_method)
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
        if wet_mix!=1:z=mix_rendered_by_method(x,z,wet_mix,mix_method)
        path=directory/f"voice-{round(amount*100)}.wav"
        write_wav(path,z)
        rows.append({"strength":round(amount*100),"path":path,"seconds":stats["seconds"],"compute":stats["inference_seconds"],"wet_mix":wet_mix,"mix_method":mix_method})
    return rows

def audition_mix(model,source,reference,directory,strength=.45,cancel=lambda:False,progress=lambda n:None,trim=False,match_volume=True,mix_method="waveform"):
    """One conversion, three controlled wet mixes. No repeated inference."""
    strength=validate_wet_mix(strength);mix_method=validate_mix_method(mix_method)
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
        write_wav(path,mix_rendered_by_method(x,z,wet,mix_method))
        rows.append({"strength":round(strength*100),"path":path,"seconds":stats["seconds"],
                     "compute":stats["inference_seconds"] if not rows else 0.,"wet_mix":wet,"mix_method":mix_method})
    return rows

def audition_methods(model,source,reference,directory,strength=.65,cancel=lambda:False,
                     progress=lambda n:None,trim=False,match_volume=True):
    """Three matched methods, one actual model call, fixed nominal wet .75."""
    strength=validate_wet_mix(strength)
    if strength<=0:raise ValueError("Для сравнения выберите тембр выше 0%")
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
    for method in MIX_METHODS:
        if cancel():raise InterruptedError("Сравнение отменено")
        progress(len(rows)+1)
        path=directory/(method+".wav")
        mixed=mix_rendered_by_method(x,z,.75,method)
        if cancel():raise InterruptedError("Сравнение отменено")
        write_wav(path,mixed)
        rows.append({"strength":round(strength*100),"path":path,"seconds":stats["seconds"],
                     "compute":stats["inference_seconds"] if not rows else 0.,"wet_mix":.75,"mix_method":method})
    return rows

def audition_conditioning(model,source,reference,directory,strength=.45,cancel=lambda:False,
                          progress=lambda n:None,trim=False,match_volume=True):
    """Compare two fully converted WAVs; restore shared model mode on every exit."""
    strength=validate_wet_mix(strength)
    if strength<=0:raise ValueError("Для сравнения выберите тембр выше 0%")
    from pathlib import Path
    directory=Path(directory)
    if not directory.is_dir() or any(directory.iterdir()):raise ValueError("Нужна новая пустая папка для сравнения")
    if cancel():raise InterruptedError("Сравнение отменено")
    x=read_wav(source);ref=read_wav(reference)
    if trim:ref,_=trim_reference_edges(ref)
    rows=[];original_mode=model.speech_mode
    try:
        for mode in (False,True):
            if cancel():raise InterruptedError("Сравнение отменено")
            progress(len(rows)+1)
            model.speech_mode=mode
            z,stats=model.convert(x,ref,seed=0,strength=strength,match_volume=match_volume)
            if cancel():raise InterruptedError("Сравнение отменено")
            if z.shape!=x.shape or not np.isfinite(z).all():raise ValueError("Некорректный результат")
            path=directory/("conditioned.wav" if mode else "classic.wav")
            write_wav(path,z)
            rows.append({"strength":round(strength*100),"path":path,"seconds":stats["seconds"],
                         "compute":stats["inference_seconds"],"wet_mix":1.,"mix_method":"waveform",
                         "speech_mode":mode,"match_volume":match_volume})
    finally:
        model.speech_mode=original_mode
    return rows

def dispose_audition(temp,stop_audio,destroy):
    """Attempt all cleanup steps even if a playback backend or widget fails."""
    try:
        try:stop_audio()
        finally:destroy()
    finally:temp.cleanup()
