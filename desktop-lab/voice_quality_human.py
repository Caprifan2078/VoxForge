"""Bounded paired Russian human-speech WER test for existing Classic voices.
Independent source eligibility, matched source/gain/engine, no training or likeness claim.
"""
import argparse, ast, hashlib, json, math, re, subprocess, tempfile, urllib.parse, urllib.request
from pathlib import Path
import numpy as np
import pyarrow.parquet as pq
from scipy.signal import resample_poly
from vosk import Model, KaldiRecognizer, SetLogLevel
from features import effective_preset, RATE
from live import render_clip
from voice_quality import latest_retuned_pairs

REVISION="8d6448449ef85cacf10301f85c215be519e08061"
URL=f"https://huggingface.co/datasets/google/fleurs/resolve/{REVISION}/ru_ru/test-00000-of-00001.parquet"
SIZE=564710562
SHA="1e5bbee150c05a219c6c318e95d765886d34b4d179e8ab06dbecdb2791ac9a5d"

def data_file(path):
    def valid(p):
        if not p.is_file() or p.stat().st_size!=SIZE:return False
        with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()==SHA
    if valid(path):return
    path.parent.mkdir(parents=True,exist_ok=True)
    part=path.with_suffix(".part")
    try:
        with urllib.request.urlopen(urllib.request.Request(URL,headers={"User-Agent":"VoxForge-QualityQA/1"}),timeout=90) as r:
            u=urllib.parse.urlparse(r.geturl());host=u.hostname or ""
            if u.scheme!="https" or not (host in ("huggingface.co","hf.co") or host.endswith((".huggingface.co",".hf.co"))):raise ValueError("unexpected data host")
            size=0
            with part.open("wb") as f:
                while block:=r.read(1024*1024):
                    size+=len(block)
                    if size>SIZE:raise ValueError("oversized data")
                    f.write(block)
        if not valid(part):raise ValueError("dataset checksum mismatch")
        part.replace(path)
    finally:part.unlink(missing_ok=True)

def norm(text):
    return re.findall(r"[а-яё]+",text.lower().replace("ё","е"))

def edit(a,b):
    previous=list(range(len(b)+1))
    for i,x in enumerate(a,1):
        row=[i]
        for j,y in enumerate(b,1):row.append(min(row[-1]+1,previous[j]+1,previous[j-1]+(x!=y)))
        previous=row
    return previous[-1]

def recognize(model,pcm):
    x=np.frombuffer(pcm,dtype="<i2").astype(np.float32)/32768
    y=resample_poly(x,1,3)
    # Downward-only peak leveling to avoid clipping in resampling. No boost or denoising.
    peak=float(np.max(np.abs(y)))
    if peak>.98:y*=.98/peak
    raw=np.rint(y*32767).astype("<i2").tobytes()
    asr=KaldiRecognizer(model,16000);parts=[]
    for i in range(0,len(raw),8000):
        if asr.AcceptWaveform(raw[i:i+8000]):parts.append(json.loads(asr.Result()).get("text",""))
    parts.append(json.loads(asr.FinalResult()).get("text",""))
    return " ".join(p for p in parts if p)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("lib");p.add_argument("asr");p.add_argument("dataset",type=Path);p.add_argument("report",type=Path)
    a=p.parse_args()
    data_file(a.dataset);SetLogLevel(-1);model=Model(a.asr)
    tree=ast.parse(Path(__file__).with_name("app.py").read_text(encoding="utf-8"))
    catalog=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="PRESETS" for t in n.targets))
    pairs=latest_retuned_pairs(catalog)
    report={"scope":"FLEURS Russian public recorded speech; ASR WER proxy only, not character likeness","revision":REVISION,"dataset_sha256":SHA,"selection":"Rows 512–767, first six eligible unique IDs per gender; source WER <= .25, 3–10s, >=5 words","profile":"fast","gain":.5,"clips":[],"screened":[]}
    seen=set();counts={"0":0,"1":0};index=-1
    with tempfile.TemporaryDirectory() as tmp:
        source=Path(tmp)/"source.audio"
        for batch in pq.ParquetFile(a.dataset).iter_batches(batch_size=8,columns=["id","audio","transcription","gender"]):
            for row in batch.to_pylist():
                index+=1
                if index<512:continue
                if index>=768 or min(counts.values())==6:break
                gender=str(row["gender"]);ident=str(row["id"])
                truth=norm(row["transcription"]);data=row["audio"]["bytes"]
                if gender not in counts or counts[gender]>=6 or ident in seen or not 5<=len(truth)<=35 or not data or len(data)>8_000_000:continue
                seen.add(ident);source.write_bytes(data)
                proc=subprocess.run(["ffmpeg","-v","error","-i",str(source),"-t","10.02","-ac","1","-ar",str(RATE),"-f","s16le","-"],stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True)
                pcm=proc.stdout
                if not 3*RATE*2<=len(pcm)<=10*RATE*2:continue
                original=recognize(model,pcm);errors=edit(truth,norm(original));eligible=errors<=.25*len(truth)
                report["screened"].append({"row":index,"id":ident,"gender":gender,"words":len(truth),"errors":errors,"eligible":eligible})
                if not eligible:continue
                counts[gender]+=1
                rec={"row":index,"id":ident,"gender":gender,"source_sha256":hashlib.sha256(data).hexdigest(),"words":len(truth),"baseline_errors":errors,"conditions":[]}
                for before,after in pairs:
                    condition={"name":before[0],"parameters_before":before,"parameters_after":after}
                    for label,v in (("before",before),("after",after)):
                        output=render_clip(a.lib,pcm,effective_preset(v,"fast"),None,.5)
                        if len(output)!=len(pcm):raise ValueError("duration drift")
                        x=np.frombuffer(output,dtype="<i2").astype(np.float32)
                        peak=int(np.max(np.abs(x)));rms=float(np.sqrt(np.mean(x*x)))
                        if not 1<=rms<=peak<=16384:raise ValueError("invalid render")
                        text=recognize(model,output)
                        condition[label]={"word_errors":edit(truth,norm(text)),"rms":rms,"peak":peak}
                    rec["conditions"].append(condition)
                report["clips"].append(rec)
                print("VOICE_RETUNE_CLIP",index,gender,len(truth),flush=True)
            if index>=768 or min(counts.values())==6:break
    words=sum(c["words"] for c in report["clips"])
    report["counts"]=counts;report["words"]=words
    report["aggregate"]=[]
    for before,_ in pairs:
        comparisons=[next(q for q in c["conditions"] if q["name"]==before[0]) for c in report["clips"]]
        old=sum(q["before"]["word_errors"] for q in comparisons);new=sum(q["after"]["word_errors"] for q in comparisons)
        report["aggregate"].append({"name":before[0],"before_errors":old,"after_errors":new,"before_wer":old/words if words else None,"after_wer":new/words if words else None,"clips_better":sum(q["after"]["word_errors"]<q["before"]["word_errors"] for q in comparisons),"clips_worse":sum(q["after"]["word_errors"]>q["before"]["word_errors"] for q in comparisons)})
    report["complete"]=counts=={"0":6,"1":6} and all(len(c["conditions"])==len(pairs) for c in report["clips"])
    # Do not silently accept a notable intelligibility regression. This is a conservative screening gate, not a significance claim.
    report["gate_pass"]=report["complete"] and all(q["after_errors"]<=q["before_errors"]+math.floor(.03*words) for q in report["aggregate"]) and sum(q["after_errors"] for q in report["aggregate"])<=sum(q["before_errors"] for q in report["aggregate"])
    a.report.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print("VOICE_RETUNE_HUMAN_QA",json.dumps({k:report[k] for k in ("counts","words","aggregate","complete","gate_pass")},ensure_ascii=False))
    if not report["gate_pass"]:raise SystemExit("Retune QA: insufficient coverage or WER regression; do not promote as quality release.")

if __name__=="__main__":main()
