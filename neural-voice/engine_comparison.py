"""Paired, local engine comparison; no engine downloads or identity claims."""
import argparse
import json
import math
from pathlib import Path
import re
import wave

def summarize(rows, engines):
    eligible=[r for r in rows if r["baseline_errors"]/r["words"]<=.25]
    total=sum(r["words"] for r in eligible)
    baseline=sum(r["baseline_errors"] for r in eligible)
    result={}
    for engine in engines:
        errors=sum(r["outputs"][engine]["errors"] for r in eligible)
        result[engine]={"eligible":len(eligible),"excluded":len(rows)-len(eligible),
            "words":total,"baseline_wer":baseline/total if total else None,
            "wer":errors/total if total else None,
            "delta_wer":(errors-baseline)/total if total else None,
            "all_outputs":len(rows),"silent_outputs":sum(r["outputs"][engine]["silent"] for r in rows),
            "duration_mismatches":sum(r["outputs"][engine]["duration_mismatch"] for r in rows)}
    return result

def validate(data):
    if not isinstance(data,list) or not 1<=len(data)<=200:raise ValueError("Expected 1–200 paired cases")
    ids=set();engines=None
    for row in data:
        if not isinstance(row,dict) or not all(isinstance(row.get(k),str) and row[k].strip() for k in ("id","source","reference","text")):raise ValueError("Missing case metadata")
        if row["id"] in ids:raise ValueError("Duplicate case")
        ids.add(row["id"])
        outputs=row.get("outputs")
        if not isinstance(outputs,dict) or not 1<=len(outputs)<=12 or not all(isinstance(k,str) and k.strip() and isinstance(v,str) and v.strip() for k,v in outputs.items()):raise ValueError("Missing engine output")
        if engines is None:engines=set(outputs)
        if set(outputs)!=engines:raise ValueError("Every engine must use the same cases")
        if len(row["text"])>5000:raise ValueError("Transcript too long")
    return sorted(engines)

def safe_audio(path,audio):
    with wave.open(str(path),"rb") as w:
        if w.getnchannels()!=1 or w.getsampwidth()!=2 or not 8000<=w.getframerate()<=96000 or not 0<w.getnframes()<=w.getframerate()*120:raise ValueError("Expected mono PCM16 WAV, at most 120 seconds")
        n=w.getnframes()
    x,sr=audio(path)
    if len(x)!=n:raise ValueError("Truncated WAV")
    return x,sr

def evaluate(data,asr):
    from quality_eval import audio,acoustic,norm,edit,recognize
    from vosk import Model,SetLogLevel
    engines=validate(data);SetLogLevel(-1);model=Model(asr);rows=[]
    for case in data:
        truth=norm(case["text"])
        if not truth:raise ValueError("Expected Russian transcript")
        source,sr=safe_audio(case["source"],audio);ref,rr=safe_audio(case["reference"],audio)
        sm=acoustic(source,sr);rm=acoustic(ref,rr)
        baseline=recognize(model,source,sr)
        row={"id":case["id"],"words":len(truth),"baseline_errors":edit(truth,norm(baseline)),
             "baseline_transcript":baseline,"source":sm,"reference":rm,"outputs":{}}
        for engine,path in case["outputs"].items():
            x,rate=safe_audio(path,audio);m=acoustic(x,rate)
            transcript=recognize(model,x,rate)
            f0=m["f0_median_hz"];target=rm["f0_median_hz"]
            m.update({"transcript":transcript,"errors":edit(truth,norm(transcript)),
                      "silent":m["rms_dbfs"]<-60,
                      "duration_mismatch":abs(m["seconds"]-sm["seconds"])>max(.1,.05*sm["seconds"]),
                      "target_f0_distance_semitones":abs(12*math.log2(f0/target)) if f0 and target else None})
            row["outputs"][engine]=m
        rows.append(row)
    return {"engines":summarize(rows,engines),"cases":rows,
            "note":"Paired Russian ASR and acoustic diagnostics only. F0 distance does not establish identity. Independent speaker verification, blind human listening and measured device latency are separate requirements."}

def main():
    p=argparse.ArgumentParser();p.add_argument("--manifest",required=True);p.add_argument("--asr",required=True);p.add_argument("--report",required=True)
    a=p.parse_args();manifest=Path(a.manifest)
    if manifest.stat().st_size>1_000_000:raise ValueError("Manifest too large")
    data=json.loads(manifest.read_text(encoding="utf-8"))
    report=evaluate(data,a.asr)
    Path(a.report).write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
    print(json.dumps(report["engines"],ensure_ascii=False))
if __name__=="__main__":main()
