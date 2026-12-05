"""Paired actual MeanVC2 vs OpenVoice inference on pinned public Russian speech.
Synthetic targets; no model training, no human audio in uploaded artifacts."""
import argparse,hashlib,json,sys,tempfile,time,subprocess
from pathlib import Path
import numpy as np
from scipy.signal import resample_poly
from vosk import Model,SetLogLevel
from human_speech_qa import download,select_rows,REVISION,URL
from quality_eval import norm,edit,recognize,acoustic
from voice_converter import VoiceConverter,RATE as OPEN_RATE,read_wav as open_read
from meanvc2_onnx_smoke import verify,encode,render,read_wav,peak_safe,RATE,fingerprint,environment

def main():
    p=argparse.ArgumentParser()
    for key in ("models","host","openvoice","asr","output"):p.add_argument("--"+key,type=Path,required=True)
    p.add_argument("--references",type=Path,nargs=2,required=True)
    a=p.parse_args();verify(a.models,fp32=True)
    sys.path.insert(0,str(a.host.resolve()))
    from onnx_stream import OnnxStreamingVC
    refs=[read_wav(f,20) for f in a.references];openrefs=[open_read(f) for f in a.references]
    _,embeddings=encode(a.models,refs)
    vc=OnnxStreamingVC(a.models,suffix={g:".int8" for g in ("asr","dit","vocos")},threads=2,steps=3)
    vc_fp32=OnnxStreamingVC(a.models,suffix="",threads=2,steps=3)
    ov=VoiceConverter(a.openvoice,threads=2);SetLogLevel(-1);asr=Model(str(a.asr))
    rows=[];groups={}
    with tempfile.TemporaryDirectory() as d:
        tmp=Path(d);source_hash=download(tmp/"test.parquet")
        for idx,row,text,raw in select_rows(tmp/"test.parquet"):
            if idx>256:break
            gender=str(row.get("gender","unknown"))
            if groups.get(gender,0)>=4:continue
            truth=norm(text)
            if len(truth)<5:continue
            src=tmp/"input.audio";src.write_bytes(raw);wav=tmp/"input.wav"
            subprocess.run(["ffmpeg","-v","error","-y","-i",str(src),"-ac","1","-ar",str(RATE),"-c:a","pcm_s16le",str(wav)],check=True)
            try:x=read_wav(wav,15)
            except ValueError:continue
            ox=open_read(wav);baseline=recognize(asr,x,RATE);errors=edit(truth,norm(baseline))
            rec={"row":idx,"id":row["id"],"gender":gender,"source_sha256":hashlib.sha256(raw).hexdigest(),
                 "words":len(truth),"baseline_errors":errors,"eligible":errors/len(truth)<=.25,"conditions":[],
                 "decoded_pcm_sha256":fingerprint(x)}
            for i,(embedding,_) in enumerate(embeddings):
                y,timing=render(vc,x,embedding)
                y,gain=peak_safe(y)
                variants=[("meanvc2",y,RATE,timing,float(gain))]
                z,fp_timing=render(vc_fp32,x,embedding);z,fp_gain=peak_safe(z)
                variants.append(("meanvc2_fp32",z,RATE,fp_timing,float(fp_gain)))
                for name,strength,condition in (("openvoice_full",1.,False),("openvoice_clarity",.45,True)):
                    ov.speech_mode=condition
                    z,stats=ov.convert(ox,openrefs[i],seed=42,strength=strength,match_volume=True)
                    if len(z)!=len(ox):raise ValueError("OpenVoice duration mismatch")
                    variants.append((name,z,OPEN_RATE,{"rtf":stats["inference_seconds"]/stats["seconds"]},1.))
                for name,signal,sr,timing,gain in variants:
                    m=acoustic(signal,sr)
                    if not np.isfinite(signal).all() or abs(m["seconds"]-len(x)/RATE)>.01 or m["rms_dbfs"]< -60:raise ValueError("Bad conversion")
                    words=recognize(asr,signal,sr);count=edit(truth,norm(words))
                    rec["conditions"].append({"engine":name,"target":i+1,"word_errors":count,"wer":count/len(truth),
                        "f0_hz":m["f0_median_hz"],"voiced_fraction":m["voiced_fraction"],"rms_dbfs":m["rms_dbfs"],
                        "peak":m["peak"],"output_gain":gain,"timing":timing})
            rows.append(rec);groups[gender]=groups.get(gender,0)+1
            print("MEANVC2 PAIRED ROW "+json.dumps(rec,allow_nan=False),flush=True)
            if len(rows)==8:break
    reliable=[r for r in rows if r["eligible"]];total=sum(r["words"] for r in reliable)
    base=sum(r["baseline_errors"] for r in reliable)
    aggregate=[]
    for target in (1,2):
        for engine in ("meanvc2","meanvc2_fp32","openvoice_full","openvoice_clarity"):
            items=[c for r in reliable for c in r["conditions"] if c["target"]==target and c["engine"]==engine]
            if len(items)!=len(reliable):raise ValueError("Unpaired conditions")
            errs=sum(c["word_errors"] for c in items)
            aggregate.append({"engine":engine,"target":target,"eligible":len(reliable),"words":total,
                 "baseline_wer":base/total if total else None,"wer":errs/total if total else None,
                 "delta_wer":(errs-base)/total if total else None})
    # Paired error deltas for the precision ablation; same quantized speaker encoder.
    precision=[]
    for target in (1,2):
        deltas=[next(c["word_errors"] for c in r["conditions"] if c["target"]==target and c["engine"]=="meanvc2_fp32")-next(c["word_errors"] for c in r["conditions"] if c["target"]==target and c["engine"]=="meanvc2") for r in reliable]
        precision.append({"target":target,"fp32_minus_int8_wer":sum(deltas)/total if total else None,"clips_better":sum(v<0 for v in deltas),"clips_worse":sum(v>0 for v in deltas),"clips_equal":sum(v==0 for v in deltas)})
    report={"dataset":"google/fleurs ru_ru/test","license":"CC BY 4.0","revision":REVISION,"source":URL,"sha256":source_hash,
            "rows":rows,"aggregate":aggregate,"precision_ablation":precision,
            "synthetic_reference_pcm_sha256":[fingerprint(r) for r in refs],"environment":environment(),"note":"Eight public speech clips, two synthetic reference voices, same original utterance and target across engines. ASR measures intelligibility only; full and clarity are not matched identity strengths. MeanVC2 FP32 compares only conversion graphs; same INT8 speaker encoder, seed, steps and inputs. No personal audio, embeddings or model weights exported."}
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(report,indent=2,allow_nan=False),encoding="utf-8")
    print("MEANVC2 HUMAN AGGREGATE "+json.dumps(aggregate,allow_nan=False),flush=True)
    print("MEANVC2 PRECISION ABLATION "+json.dumps(precision,allow_nan=False),flush=True)
    if len(rows)!=8 or len(reliable)<4:raise SystemExit("Insufficient eligible clips")
if __name__=="__main__":main()
