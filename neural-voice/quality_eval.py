"""Independent offline QA for generated neural gallery; no quality claims from waveform difference alone."""
import argparse
import itertools
import json
import math
from pathlib import Path
import re
import wave
import numpy as np
from scipy.signal import resample_poly
import parselmouth
from vosk import Model, KaldiRecognizer, SetLogLevel
from voice_gallery import VOICES

SENTENCE="проверяем преобразование тембра голоса"
# Measured from the original gallery with Praat, same pitch floor/ceiling.
BASELINE={"bass":87.4,"warm":82.7,"bright_m":113.1,"narrator":88.7,"low_f":169.6,"soft_f":201.9,"bright_f":261.6,"character":278.8}
def audio(path):
    with wave.open(str(path),"rb") as w:
        assert w.getsampwidth()==2 and w.getnchannels()==1
        sr=w.getframerate()
        x=np.frombuffer(w.readframes(w.getnframes()),dtype="<i2").astype(np.float32)/32768
    return x,sr

def acoustic(x,sr):
    snd=parselmouth.Sound(x,sampling_frequency=sr)
    pitch=snd.to_pitch(pitch_floor=60,pitch_ceiling=600).selected_array["frequency"]
    voiced=pitch[pitch>0]
    rms=float(np.sqrt(np.mean(x*x)))
    return {"f0_median_hz":float(np.median(voiced)) if len(voiced) else None,
            "f0_p10_hz":float(np.percentile(voiced,10)) if len(voiced) else None,
            "f0_p90_hz":float(np.percentile(voiced,90)) if len(voiced) else None,
            "voiced_fraction":float(len(voiced)/max(1,len(pitch))),
            "rms_dbfs":float(20*np.log10(max(1e-10,rms))),
            "peak":float(np.max(np.abs(x))),
            "clipped_samples":int(np.count_nonzero(np.abs(x)>=.999)),
            "seconds":len(x)/sr}

def norm(text):
    return re.findall(r"[а-яё]+",text.lower().replace("ё","е"))

def edit(a,b):
    previous=list(range(len(b)+1))
    for i,x in enumerate(a,1):
        row=[i]
        for j,y in enumerate(b,1):row.append(min(row[-1]+1,previous[j]+1,previous[j-1]+(x!=y)))
        previous=row
    return previous[-1]

def recognize(model,x,sr):
    d=math.gcd(sr,16000)
    pcm=np.rint(np.clip(resample_poly(x,16000//d,sr//d),-1,1)*32767).astype("<i2").tobytes()
    recognizer=KaldiRecognizer(model,16000)
    parts=[]
    for i in range(0,len(pcm),8000):
        if recognizer.AcceptWaveform(pcm[i:i+8000]):parts.append(json.loads(recognizer.Result()).get("text",""))
    parts.append(json.loads(recognizer.FinalResult()).get("text",""))
    return " ".join(p for p in parts if p)

def main():
    p=argparse.ArgumentParser();p.add_argument("--gallery",required=True);p.add_argument("--source",required=True);p.add_argument("--asr",required=True);p.add_argument("--report",required=True)
    a=p.parse_args();gallery=Path(a.gallery)
    SetLogLevel(-1);model=Model(a.asr)
    source,sr=audio(a.source);source_text=recognize(model,source,sr)
    expected=norm(SENTENCE);source_wer=edit(expected,norm(source_text))/len(expected)
    rows=[]
    for key,_,_,_,_ in VOICES:
        x,sr=audio(gallery/(key+"-preview.wav"));ref,rr=audio(gallery/(key+"-reference.wav"))
        m=acoustic(x,sr);m["reference"]=acoustic(ref,rr)
        words=recognize(model,x,sr)
        m.update({"id":key,"baseline_f0_hz":BASELINE.get(key),"transcript":words,
                  "wer":edit(expected,norm(words))/len(expected),
                  "char_error_rate":edit(list("".join(expected)),list("".join(norm(words))))/len("".join(expected))})
        assert m["clipped_samples"]==0 and m["f0_median_hz"] is not None and m["voiced_fraction"]>.05,key
        assert m["reference"]["peak"]<=.951,key
        rows.append(m)
    pairs=[]
    for x,y in itertools.combinations(rows,2):
        separation=abs(12*math.log2(x["f0_median_hz"]/y["f0_median_hz"]))
        previous=abs(12*math.log2(x["baseline_f0_hz"]/y["baseline_f0_hz"])) if x["baseline_f0_hz"] and y["baseline_f0_hz"] else None
        pairs.append({"a":x["id"],"b":y["id"],"semitones":separation,"baseline_semitones":previous})
    report={"source":{"transcript":source_text,"wer":source_wer,"baseline_reliable":source_wer<=.25},"voices":rows,"pairs":pairs,
            "closest_pair":min(pairs,key=lambda q:q["semitones"]),
            "note":"Vosk small Russian ASR is imperfect, especially on synthetic speech. WER is a proxy for intelligibility, not MOS. F0 distance is not identity or perceptual timbre."}
    Path(a.report).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print("INDEPENDENT GALLERY QA",json.dumps(report,ensure_ascii=False))
if __name__=="__main__":main()
