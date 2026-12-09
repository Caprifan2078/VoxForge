"""Paired actual MeanVC2 vs OpenVoice inference on pinned public Russian speech.
Synthetic targets; no model training, no human audio in uploaded artifacts."""
import argparse,hashlib,json,sys,tempfile,time,subprocess
from pathlib import Path
import numpy as np
import onnxruntime as ort
from scipy.signal import resample_poly
from vosk import Model,SetLogLevel
from human_speech_qa import download,select_rows,REVISION,URL
from quality_eval import norm,edit,recognize,acoustic
from voice_converter import VoiceConverter,RATE as OPEN_RATE,read_wav as open_read
from speech_conditioning import condition_speech
from meanvc2_onnx_smoke import verify,encode,render,read_wav,peak_safe,RATE,fingerprint,environment,host_quality

GRAPHS=("asr","dit","vocos")
# Single-factor ablation: hold the remaining conversion graphs at INT8.
# The shared speaker encoder remains INT8 in every condition.
PRECISION_VARIANTS={
    "meanvc2":{g:".int8" for g in GRAPHS},
    "meanvc2_fp32":{g:"" for g in GRAPHS},
    **{"meanvc2_"+part+"_fp32":{g:"" if g==part else ".int8" for g in GRAPHS}
       for part in GRAPHS},
}
# ORT's documented non-VNNI x64 quantization precision mode. Test the
# setting independently on speaker encoder and streaming graphs; do not
# silently change the production engine or assume a VNNI runner exercises it.
PRECISION_KEY="session.x64quantprecision"
AVX2_VARIANTS={
    "meanvc2":(False,False),
    "meanvc2_encoder_precise":(True,False),
    "meanvc2_stream_precise":(False,True),
    "meanvc2_both_precise":(True,True),
}

def precise_options():
    so=ort.SessionOptions()
    so.intra_op_num_threads=2
    so.inter_op_num_threads=1
    so.execution_mode=ort.ExecutionMode.ORT_SEQUENTIAL
    so.graph_optimization_level=ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    so.add_session_config_entry(PRECISION_KEY,"1")
    return so

def encode_precise(root,references):
    session=ort.InferenceSession(str(root/"speaker/speaker.int8.onnx"),precise_options(),
                                 providers=["CPUExecutionProvider"])
    rows=[]
    for x in references:
        start=time.perf_counter()
        z=session.run(["embedding"],{"wav":x[None,:]})[0]
        if z.shape!=(1,256) or not np.isfinite(z).all() or np.linalg.norm(z)<1e-8:
            raise ValueError("Bad protected embedding")
        rows.append((z,time.perf_counter()-start))
    return rows

def create_precise_stream(cls,root):
    # Reuse the pinned upstream streaming methods unchanged. Mirror its
    # constructor only to inject ORT options before the five sessions load.
    # No global monkeypatch, no graph rewriting, no extra model downloads.
    class PreciseStream(cls):
        def __init__(self):
            so=precise_options()
            started=time.perf_counter()
            self.s={n:ort.InferenceSession(str(root/f"{n}{'.int8' if n in GRAPHS else ''}.onnx"),
                                          so,providers=["CPUExecutionProvider"])
                    for n in ("fbank","asr","gtm","dit","vocos")}
            self.load_seconds=time.perf_counter()-started
            self.steps=3
            self.noise_fn=None
            self.rng=np.random.default_rng(0)
            self.record=False
            self.spk=None
            self.reset()
    return PreciseStream()

def main():
    p=argparse.ArgumentParser()
    for key in ("models","host","openvoice","asr","output"):p.add_argument("--"+key,type=Path,required=True)
    p.add_argument("--references",type=Path,nargs=2,required=True)
    p.add_argument("--ablation",choices=("avx2","precision","input-level","stream-level","speaker-precision"),default="avx2",
                   help="Compare quantization precision or bounded input-level conditioning")
    a=p.parse_args();verify(a.models,fp32=True,speaker_fp32=a.ablation=="speaker-precision")
    sys.path.insert(0,str(a.host.resolve()))
    from onnx_stream import OnnxStreamingVC
    refs=[read_wav(f,20) for f in a.references];openrefs=[open_read(f) for f in a.references]
    _,embeddings=encode(a.models,refs)
    protected=None;float_embeddings=None;float_load=None
    fresh_experiment=a.ablation in ("input-level","stream-level","speaker-precision")
    level_experiment=a.ablation in ("input-level","stream-level")
    if a.ablation=="speaker-precision":
        float_load,float_embeddings=encode(a.models,refs,speaker_fp32=True)
        baseline=OnnxStreamingVC(a.models,suffix=PRECISION_VARIANTS["meanvc2"],threads=2,steps=3)
        precise=create_precise_stream(OnnxStreamingVC,a.models)
        conditions={"meanvc2":(baseline,embeddings),
                    "meanvc2_speaker_fp32":(baseline,float_embeddings),
                    "meanvc2_stream_precise":(precise,embeddings),
                    "meanvc2_speaker_fp32_stream_precise":(precise,float_embeddings)}
    elif level_experiment:
        baseline=OnnxStreamingVC(a.models,suffix=PRECISION_VARIANTS["meanvc2"],threads=2,steps=3)
        names=("meanvc2","meanvc2_level","meanvc2_causal","meanvc2_slow") if a.ablation=="stream-level" else ("meanvc2","meanvc2_level")
        conditions={name:(baseline,embeddings) for name in names}
    elif a.ablation=="precision":
        converters={name:OnnxStreamingVC(a.models,suffix=suffix,threads=2,steps=3)
                    for name,suffix in PRECISION_VARIANTS.items()}
        conditions={name:(vc,embeddings) for name,vc in converters.items()}
    else:
        protected=encode_precise(a.models,refs)
        baseline=OnnxStreamingVC(a.models,suffix=PRECISION_VARIANTS["meanvc2"],threads=2,steps=3)
        precise=create_precise_stream(OnnxStreamingVC,a.models)
        fp32=OnnxStreamingVC(a.models,suffix="",threads=2,steps=3)
        conditions={name:(precise if stream else baseline,protected if encoder else embeddings)
                    for name,(encoder,stream) in AVX2_VARIANTS.items()}
        conditions["meanvc2_fp32"]=(fp32,embeddings)
    engines=(*conditions,"openvoice_full","openvoice_clarity")
    ov=VoiceConverter(a.openvoice,threads=2);SetLogLevel(-1);asr=Model(str(a.asr))
    rows=[];groups={}
    with tempfile.TemporaryDirectory() as d:
        tmp=Path(d);source_hash=download(tmp/"test.parquet")
        for idx,row,text,raw in select_rows(tmp/"test.parquet"):
            if fresh_experiment:
                if idx<256:continue
                if idx>=512:break
            elif idx>256:break
            gender=str(row.get("gender","unknown"))
            if gender not in ("0","1") or groups.get(gender,0)>=(6 if fresh_experiment else 4):continue
            truth=norm(text)
            if len(truth)<5:continue
            src=tmp/"input.audio";src.write_bytes(raw);wav=tmp/"input.wav"
            subprocess.run(["ffmpeg","-v","error","-y","-i",str(src),"-ac","1","-ar",str(RATE),"-c:a","pcm_s16le",str(wav)],check=True)
            try:x=read_wav(wav,15)
            except ValueError:continue
            ox=open_read(wav);baseline=recognize(asr,x,RATE);errors=edit(truth,norm(baseline))
            if fresh_experiment and errors/len(truth)>.25:continue
            rec={"row":idx,"id":row["id"],"gender":gender,"source_sha256":hashlib.sha256(raw).hexdigest(),
                 "words":len(truth),"baseline_errors":errors,"eligible":errors/len(truth)<=.25,"conditions":[],
                 "decoded_pcm_sha256":fingerprint(x)}
            for i,(embedding,_) in enumerate(embeddings):
                variants=[]
                # Rotate execution order so one precision is not always first
                # or last on the shared CI CPU. Each render resets model state.
                order=list(conditions)
                offset=(len(rows)*2+i)%len(order)
                for name in order[offset:]+order[:offset]:
                    converter,targets=conditions[name]
                    conditioned,input_gain=condition_speech(x,RATE) if name=="meanvc2_level" else (x,1.)
                    y,timing=render(converter,conditioned,targets[i][0],causal_gain=name=="meanvc2_causal",slow_gain=name=="meanvc2_slow")
                    # No output normalization beyond the existing peak guard: isolate input gain.
                    timing["input_gain_db"]=None if name in ("meanvc2_causal","meanvc2_slow") else float(20*np.log10(input_gain))
                    y,gain=peak_safe(y)
                    variants.append((name,y,RATE,timing,float(gain)))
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
            if len(rows)==(12 if fresh_experiment else 8):break
    reliable=[r for r in rows if r["eligible"]];total=sum(r["words"] for r in reliable)
    base=sum(r["baseline_errors"] for r in reliable)
    aggregate=[]
    for target in (1,2):
        for engine in engines:
            items=[c for r in reliable for c in r["conditions"] if c["target"]==target and c["engine"]==engine]
            if len(items)!=len(reliable) or any(sum(c["target"]==target and c["engine"]==engine for c in r["conditions"])!=1 for r in reliable):raise ValueError("Unpaired conditions")
            errs=sum(c["word_errors"] for c in items)
            item={"engine":engine,"target":target,"eligible":len(reliable),"words":total,
                 "baseline_wer":base/total if total else None,"wer":errs/total if total else None,
                 "delta_wer":(errs-base)/total if total else None}
            if engine in conditions and items:
                item.update(p95_chunk_ms_worst=max(c["timing"]["p95_ms"] for c in items),
                    max_chunk_ms=max(c["timing"]["max_ms"] for c in items),
                    deadline_misses=sum(c["timing"]["deadline_misses"] for c in items),
                    chunks=sum(c["timing"]["chunks"] for c in items))
            aggregate.append(item)
    # Paired deltas relative to the all-INT8 conversion baseline.
    precision=[]
    for target in (1,2):
        for engine in conditions:
            if engine=="meanvc2":continue
            deltas=[next(c["word_errors"] for c in r["conditions"] if c["target"]==target and c["engine"]==engine)-next(c["word_errors"] for c in r["conditions"] if c["target"]==target and c["engine"]=="meanvc2") for r in reliable]
            precision.append({"target":target,"engine":engine,"minus_int8_wer":sum(deltas)/total if total else None,"clips_better":sum(v<0 for v in deltas),"clips_worse":sum(v>0 for v in deltas),"clips_equal":sum(v==0 for v in deltas)})
    report={"dataset":"google/fleurs ru_ru/test","license":"CC BY 4.0","revision":REVISION,"source":URL,"sha256":source_hash,
            "rows":rows,"aggregate":aggregate,"precision_ablation":precision,
            "ablation":a.ablation,"input_level_experiment":{"target_active_rms":.075,"max_gain_db":12,"row_range":[256,512],"per_gender":6,"causal_block_ms":160 if a.ablation=="stream-level" else None,"slow_max_boost_db":6 if a.ablation=="stream-level" else None} if level_experiment else None,"precision_variants":PRECISION_VARIANTS if a.ablation=="precision" else None,
            "avx2_options":AVX2_VARIANTS if a.ablation=="avx2" else None,
            "avx2_precision_key":PRECISION_KEY if protected is not None else None,
            "synthetic_embedding_delta":[{"target":i+1,"max_abs":float(np.max(np.abs(base[0]-alt[0]))),
                "default_sha256":fingerprint(base[0]),"precise_sha256":fingerprint(alt[0])}
                for i,(base,alt) in enumerate(zip(embeddings,protected))] if protected is not None else None,
            "synthetic_reference_pcm_sha256":[fingerprint(r) for r in refs],
            "synthetic_embedding_sha256":[fingerprint(e[0]) for e in embeddings],"environment":environment(),"note":"Public speech clips, two synthetic reference voices, same original utterance and target across engines. Input-level ablation uses 12 baseline-screened rows and changes only bounded input gain; stream-level repeats those same rows and adds causal 160 ms block gain without whole-utterance lookahead. The model and reference remain fixed; timing for causal includes preparation. ASR measures intelligibility only; full and clarity are not matched identity strengths. Depending on ablation, variants isolate one FP32 conversion graph or ORT x64 quantization precision mode in the speaker encoder and/or streaming graphs. All share seed, steps and input PCM; FP32 control uses baseline INT8 speaker encoder. A VNNI runner may show no effect. Rotated run order reduces timing order bias. Not a held-out test or device latency measurement. No personal audio, embeddings or model weights exported."}
    report["host_quality"]=host_quality(report["environment"])
    if float_embeddings is not None:
        report["speaker_precision"]={"fp32_load_seconds":float_load,
            "row_range":[256,512],"per_gender":6,"stream_precision_key":PRECISION_KEY,
            "fp32_reference_seconds":[e[1] for e in float_embeddings],
            "fp32_embedding_sha256":[fingerprint(e[0]) for e in float_embeddings],
            "int8_embedding_sha256":[fingerprint(e[0]) for e in embeddings],
            "embedding_max_abs_delta":[float(np.max(np.abs(a[0]-b[0]))) for a,b in zip(embeddings,float_embeddings)],
            "note":"One-time FP32 speaker encoding; streaming remains INT8. Factorial ORT streaming precision flag. No embedding payloads exported."}
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(report,indent=2,allow_nan=False),encoding="utf-8")
    print("MEANVC2 HUMAN AGGREGATE "+json.dumps(aggregate,allow_nan=False),flush=True)
    print("MEANVC2 PRECISION ABLATION "+json.dumps(precision,allow_nan=False),flush=True)
    if float_embeddings is not None:
        print("MEANVC2 SPEAKER PRECISION "+json.dumps(report["speaker_precision"],allow_nan=False),flush=True)
    if fresh_experiment:
        if len(reliable)!=12 or any(groups.get(g,0)!=6 for g in ("0","1")):raise SystemExit("Insufficient balanced fresh rows")
    elif len(rows)!=8 or len(reliable)<4:raise SystemExit("Insufficient eligible clips")
if __name__=="__main__":main()
