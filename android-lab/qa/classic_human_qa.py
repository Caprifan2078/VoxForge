"""Independent Classic human-speech QA. No training or identity scoring.
Reuse the existing pinned FLEURS fixture reader and Vosk/Praat evaluation."""
import argparse
import array
import ast
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import numpy as np
from vosk import Model,SetLogLevel

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"neural-voice"))
from human_speech_qa import download,select_rows,REVISION,URL,EXPECTED_SHA256
from quality_eval import norm,edit,recognize,acoustic,audio
RATE=48000
FRAME=480

def presets():
    tree=ast.parse((ROOT/"desktop-lab/app.py").read_text(encoding="utf-8"))
    catalog=ast.literal_eval(next(n.value for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(v,ast.Name) and v.id=="PRESETS" for v in n.targets)))
    choices={"bass":"Глубокий бас","light":"Светлый голос","robot":"Робот","vader":"Дарт Вейдер · стиль","optimus":"Оптимус Прайм · стиль"}
    result=[]
    for key,name in choices.items():
        p=next(p for p in catalog if p[0]==name)
        if p[1]!=4:raise ValueError("unexpected classic mode")
        for mode in (4,8,10,2):
            result.append((key,mode,*p[2:]))
    # Exploratory gentler alternatives, not production defaults.
    for key in ("bass","vader"):
        p=next(p for p in result if p[0]==key and p[1]==8)
        result.append((key+"_gentle",8,p[2]*.75,p[3]*.75,p[4],p[5]))
    # Isolate the new dry presence filter against the old FX7 at identical
    # pitch/formant, and assess Spectre against its uncolored pitch path.
    for key,name,control in (("geralt","Геральт · стиль",7),("spectre","Призрак",0)):
        p=next(p for p in catalog if p[0]==name)
        result.append((key,4,*p[2:]))
        result.append((key+"_control",4,*p[2:-1],control))
    return result

def render(renderer,src,dst,samples,condition):
    key,mode,pitch,formant,mix,effect=condition
    delay=int(subprocess.check_output([renderer,str(mode),str(pitch),str(formant),str(mix),str(src),str(dst),str(effect)],text=True).strip())
    data=np.fromfile(dst,dtype="<i2")
    if len(data)!=src.stat().st_size//2 or not 0<=delay<=RATE//2:raise ValueError("bad renderer contract")
    pcm=data[delay:delay+samples]
    if len(pcm)!=samples or not np.any(pcm) or np.max(np.abs(pcm.astype(np.int32)))>32114:raise ValueError("invalid PCM")
    return pcm.astype(np.float32)/32768,delay

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--renderer",required=True);p.add_argument("--asr",required=True);p.add_argument("--report",required=True)
    a=p.parse_args();conditions=presets();SetLogLevel(-1);model=Model(a.asr)
    rows=[];groups={};seen_rows=0
    with tempfile.TemporaryDirectory() as d:
        tmp=Path(d);parquet=tmp/"test.parquet";source_hash=download(parquet)
        for index,row,expected,raw in select_rows(parquet):
            seen_rows+=1
            if seen_rows>256:break
            gender=str(row.get('gender','unknown'))
            if groups.get(gender,0)>=12:continue
            truth=norm(expected)
            if len(truth)<5:continue
            source=tmp/"source.audio";source.write_bytes(raw);wav=tmp/"source.wav"
            subprocess.run(["ffmpeg","-v","error","-y","-i",str(source),"-ac","1","-ar",str(RATE),"-c:a","pcm_s16le",str(wav)],check=True)
            x,sr=audio(wav)
            if sr!=RATE or not 3*RATE<=len(x)<=15*RATE:continue
            n=len(truth)
            record={"row":index,"id":row["id"],"expected":expected,"source_sha256":hashlib.sha256(raw).hexdigest(),
                    "reference_words":n,"gender":gender,"conditions":[]}
            # Fixed headroom for every condition. Baseline ASR uses the same level.
            pcm=np.rint(x*.8*32768).astype("<i2")
            x=pcm.astype(np.float32)/32768
            original=recognize(model,x,RATE);errors=edit(truth,norm(original))
            record.update(baseline_transcript=original,baseline_errors=errors,baseline_wer=errors/n,eligible=errors/n<=.25)
            src=tmp/"source.pcm";dst=tmp/"result.pcm"
            np.pad(pcm,(0,RATE//2+(-len(pcm))%FRAME)).astype("<i2").tofile(src)
            for condition in conditions:
                key,mode,*_=condition
                y,delay=render(a.renderer,src,dst,len(pcm),condition)
                if delay!={4:2400,8:2400,10:4320,2:6720}[mode]:raise ValueError("unexpected mode delay")
                transcript=recognize(model,y,RATE);m=acoustic(y,RATE)
                count=edit(truth,norm(transcript))
                record["conditions"].append({"voice":key,"mode":mode,"transcript":transcript,"word_errors":count,
                    "wer":count/n,"delta_wer":(count-errors)/n,"f0_median_hz":m["f0_median_hz"],
                    "voiced_fraction":m["voiced_fraction"],"rms_dbfs":m["rms_dbfs"],"declared_delay_ms":delay/48})
            rows.append(record);groups[gender]=groups.get(gender,0)+1
            print("CLASSIC HUMAN ROW "+json.dumps(record,ensure_ascii=False),flush=True)
            if len(rows)==24:break
    reliable=[r for r in rows if r["eligible"]];aggregate=[]
    total=sum(r["reference_words"] for r in reliable);base=sum(r["baseline_errors"] for r in reliable)
    for key,mode,*_ in conditions:
        selected=[c for r in reliable for c in r["conditions"] if c["voice"]==key and c["mode"]==mode]
        if len(selected)!=len(reliable):raise ValueError("unpaired evaluation")
        after=sum(c["word_errors"] for c in selected)
        aggregate.append({"voice":key,"mode":mode,"eligible_clips":len(reliable),"reference_words":total,
            "baseline_wer":base/total if total else None,"converted_wer":after/total if total else None,
            "delta_wer":(after-base)/total if total else None})
    # Paired utterance bootstrap, resampling whole clips, not individual words.
    # Exploratory uncertainty only: repeated speakers may not be independent.
    rng=np.random.default_rng(20261205)
    comparisons=[]
    if reliable:
        draws=rng.integers(0,len(reliable),size=(4000,len(reliable)))
        words=np.array([r["reference_words"] for r in reliable])
        for voice in ("bass","light","robot","vader","optimus"):
            for mode in (8,10,2):
                delta=np.array([next(c["word_errors"] for c in r["conditions"] if c["voice"]==voice and c["mode"]==mode)
                    -next(c["word_errors"] for c in r["conditions"] if c["voice"]==voice and c["mode"]==4) for r in reliable])
                estimates=delta[draws].sum(axis=1)/words[draws].sum(axis=1)
                comparisons.append({"voice":voice,"mode":mode,"reference_mode":4,
                    "delta_wer":float(delta.sum()/words.sum()),
                    "exploratory_ci95":[float(v) for v in np.percentile(estimates,[2.5,97.5])],
                    "clips_better":int((delta<0).sum()),"clips_worse":int((delta>0).sum()),
                    "clips_equal":int((delta==0).sum())})
    effect_comparisons=[]
    if reliable:
        for voice in ("geralt","spectre"):
            delta=np.array([next(c["word_errors"] for c in r["conditions"] if c["voice"]==voice)-next(c["word_errors"] for c in r["conditions"] if c["voice"]==voice+"_control") for r in reliable])
            estimates=delta[draws].sum(axis=1)/words[draws].sum(axis=1)
            effect_comparisons.append({"voice":voice,"control":voice+"_control","delta_wer":float(delta.sum()/words.sum()),"exploratory_ci95":[float(v) for v in np.percentile(estimates,[2.5,97.5])],"clips_better":int((delta<0).sum()),"clips_worse":int((delta>0).sum()),"clips_equal":int((delta==0).sum())})
    report={"dataset":"google/fleurs","license":"CC BY 4.0","split":"ru_ru/test","revision":REVISION,"source":URL,
            "parquet_sha256":source_hash,"gender_counts":groups,"rows":rows,"aggregate":aggregate,"paired_comparisons":comparisons,"effect_comparisons":effect_comparisons,
            "note":"Exploratory 24 public human utterances, maximum 12 per recorded gender label; gentle alternatives use 75% of the original pitch/formant shift; bass gentle is now a production preset. Fast, F0, Balanced and Studio are compared on identical clips and parameter settings; bootstrap intervals are exploratory and not corrected for multiple comparisons; Vosk word-error rate is a proxy for intelligibility, not character resemblance or listening quality. Eligibility is fixed on the paired source before conversion. Preset parameters are read from production Windows catalog. No audio or personal data saved in artifact."}
    out=Path(a.report);out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
    print("CLASSIC HUMAN AGGREGATE "+json.dumps(aggregate,ensure_ascii=False),flush=True)
    print("CLASSIC HUMAN PAIRED "+json.dumps(comparisons,ensure_ascii=False),flush=True)
    print("CHARACTER EFFECT PAIRED "+json.dumps(effect_comparisons,ensure_ascii=False),flush=True)
    if len(rows)!=24 or len(reliable)<12:raise SystemExit("Insufficient reliable human-speech baseline")
if __name__=="__main__":main()
