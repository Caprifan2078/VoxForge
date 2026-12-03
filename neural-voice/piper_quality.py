"""QA-only Piper source speech and independent Vosk intelligibility measurements.
Does not include Piper in the application or distribute its model weights."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile
import urllib.request
import wave
import numpy as np
from piper import PiperVoice
from vosk import Model,SetLogLevel
from quality_eval import audio,recognize,norm,edit,acoustic
from voice_converter import VoiceConverter,read_wav,write_wav,spectrogram
from voice_gallery import VOICES
from streaming import Stitcher,STABLE,FAST

REV="664c651454f055ed34bd83f09e024ffbc0da09ac"
BASE=f"https://huggingface.co/rhasspy/piper-voices/resolve/{REV}/ru/ru_RU/dmitri/medium/"
NAME="ru_RU-dmitri-medium.onnx"
SHA="f073356ebc4bd0f80c5af58df2953a5988bd5bdab1eb38635ce960b071fbefcb"
PHRASES=[
    "Сегодня утром мы отправились в город на автобусе.",
    "Проверка микрофона должна сохранять каждое слово и паузу.",
    "На столе лежат три книги, синяя ручка и тетрадь.",
]

def fetch(root,name,limit,expected=None):
    target=root/name
    if target.is_file() and target.stat().st_size<=limit and expected and hashlib.sha256(target.read_bytes()).hexdigest()==expected:
        return target
    fd,tmp=tempfile.mkstemp(dir=root,suffix=".part");os.close(fd)
    try:
        h=hashlib.sha256();n=0
        with urllib.request.urlopen(BASE+name,timeout=120) as src,open(tmp,"wb") as dst:
            while chunk:=src.read(1024*1024):
                n+=len(chunk)
                if n>limit:raise ValueError("Oversized download: "+name)
                h.update(chunk);dst.write(chunk)
        if not n or (expected and h.hexdigest()!=expected):raise ValueError("Download integrity failed: "+name)
        os.replace(tmp,target)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
    return target

def wer(expected,actual):
    return edit(norm(expected),norm(actual))/max(1,len(norm(expected)))

def main():
    p=argparse.ArgumentParser()
    for key in ("models","gallery","asr","cache","output"):p.add_argument("--"+key,required=True)
    a=p.parse_args();cache=Path(a.cache);cache.mkdir(parents=True,exist_ok=True)
    out=Path(a.output);out.mkdir(parents=True,exist_ok=True)
    card=fetch(cache,"MODEL_CARD",65536).read_text(encoding="utf-8")
    if "* License: CC0" not in card:raise RuntimeError("Dataset CC0 not confirmed at pinned revision")
    model_path=fetch(cache,NAME,80_000_000,SHA)
    fetch(cache,NAME+".json",262144)
    tts=PiperVoice.load(model_path)
    SetLogLevel(-1);asr=Model(a.asr)
    converter=VoiceConverter(a.models)
    references={v[0]:read_wav(Path(a.gallery)/(v[0]+"-reference.wav")) for v in VOICES}
    rows=[];profiles=[];sweep=[]
    strengths=(.65,.8,1.)
    target_embeddings={k:converter.embed(spectrogram(v)) for k,v in references.items()}
    def cosine(a,b):return float(np.sum(a*b)/max(1e-9,np.linalg.norm(a)*np.linalg.norm(b)))
    for i,phrase in enumerate(PHRASES):
        path=out/f"source-{i}.wav"
        with wave.open(str(path),"wb") as w:tts.synthesize_wav(phrase,w)
        x=read_wav(path)
        # Compare on the exact PCM used as model input, not a different resampling path.
        source_text=recognize(asr,x,22050)
        baseline=wer(phrase,source_text)
        baseline_ok=baseline<=.25
        for key,ref in references.items():
            target=target_embeddings[key]
            source_cos=cosine(converter.embed(spectrogram(x)),target)
            for amount in strengths:
                z,stats=converter.convert(x,ref,seed=0,strength=amount,match_volume=True)
                assert z.shape==x.shape and np.isfinite(z).all() and np.max(np.abs(z))<=.981
                words=recognize(asr,z,22050);score=wer(phrase,words)
                sim=cosine(converter.embed(spectrogram(z)),target)
                row={"phrase":i,"voice":key,"strength":amount,"source_text":source_text,"expected":phrase,"converted_text":words,
                         "baseline_wer":baseline,"converted_wer":score,"delta_wer":score-baseline,
                         "baseline_reliable":baseline_ok,"peak":float(np.max(np.abs(z))),"inference_seconds":stats["inference_seconds"],
                         "source_target_cosine":source_cos,"converted_target_cosine":sim,"cosine_gain":sim-source_cos}
                sweep.append(row)
                if amount==1.:rows.append(row)
                if i==0:write_wav(out/(f"{key}-converted.wav" if amount==1. else f"{key}-strength-{round(amount*100)}.wav"),z)
        if i==0:
            ref=references["bright_f"]
            for name,c in (("stable",STABLE),("fast",FAST)):
                # Pad only the terminal window, trim exactly to input length.
                count=int(np.ceil(len(x)/c.hop))
                padded=np.pad(x,(c.context,count*c.hop+c.overlap-len(x)))
                stitch=Stitcher(lambda w,j:converter.convert(w,ref,seed=j)[0],c)
                z=np.concatenate([stitch.push(padded[j*c.hop:j*c.hop+c.window]) for j in range(count)])[:len(x)]
                text=recognize(asr,z,22050)
                profiles.append({"profile":name,"source_text":source_text,"converted_text":text,"baseline_wer":baseline,"converted_wer":wer(phrase,text),"baseline_reliable":baseline_ok})
                write_wav(out/f"stream-{name}.wav",z)
    valid=[r for r in rows if r["baseline_reliable"]]
    strength_summary=[]
    for amount in strengths:
        group=[r for r in sweep if r["baseline_reliable"] and r["strength"]==amount]
        if group:strength_summary.append({"strength":amount,"count":len(group),"mean_wer":float(np.mean([r["converted_wer"] for r in group])),"mean_delta_wer":float(np.mean([r["delta_wer"] for r in group])),"mean_target_cosine":float(np.mean([r["converted_target_cosine"] for r in group])),"mean_cosine_gain":float(np.mean([r["cosine_gain"] for r in group]))})
    (out/"strength-quality.json").write_text(json.dumps({"summary":strength_summary,"rows":sweep},ensure_ascii=False,indent=2),encoding="utf-8")
    print("PIPER STRENGTH QA",json.dumps(strength_summary))
    report={"piper_revision":REV,"piper_sha256":SHA,"source_count":len(PHRASES),"comparisons":len(rows),
            "reliable_comparisons":len(valid),
            "mean_delta_wer_reliable":float(np.mean([r["delta_wer"] for r in valid])) if valid else None,
            "rows":rows,"stream_profiles":profiles,
            "note":"Piper generated synthetic sources; Vosk WER remains a proxy. Exclude source WER > 25% from aggregate. Not a listening MOS or real microphone test."}
    (out/"quality-piper.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    (out/"PIPER_MODEL_CARD.txt").write_text(card,encoding="utf-8")
    print("PIPER QA",json.dumps(report,ensure_ascii=False))
if __name__=="__main__":main()
