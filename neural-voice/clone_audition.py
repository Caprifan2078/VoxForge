"""Compare real model outputs locally; no automated identity scoring or upload."""
import numpy as np
from voice_converter import read_wav,write_wav
from reference_quality import trim_reference_edges

def audition(model,source,reference,directory,cancel=lambda:False,progress=lambda n:None,trim=False,match_volume=True):
    from pathlib import Path
    directory=Path(directory)
    if not directory.is_dir() or any(directory.iterdir()):raise ValueError("Нужна новая пустая папка для сравнения")
    x=read_wav(source);ref=read_wav(reference)
    if trim:ref,_=trim_reference_edges(ref)
    rows=[]
    for amount in (.65,.8,1.):
        if cancel():raise InterruptedError("Сравнение отменено")
        progress(len(rows)+1)
        z,stats=model.convert(x,ref,seed=42,strength=amount,match_volume=match_volume)
        if cancel():raise InterruptedError("Сравнение отменено")
        if z.shape!=x.shape or not np.isfinite(z).all():raise ValueError("Некорректный результат")
        path=directory/f"voice-{round(amount*100)}.wav"
        write_wav(path,z)
        rows.append({"strength":round(amount*100),"path":path,"seconds":stats["seconds"],"compute":stats["inference_seconds"]})
    return rows
