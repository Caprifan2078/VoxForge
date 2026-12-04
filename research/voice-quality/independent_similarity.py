"""Diagnostic only: independent similarity on public LibriSpeech test speech.
No converted audio, speaker embeddings, transcripts or recordings are exported.
Fixed sample selection before inference; no identity or naturalness guarantee.
"""
import argparse
import io
import json
import sys
import time
from pathlib import Path
import numpy as np
import pyarrow.parquet as pq
import soundfile as sf
from scipy.signal import resample_poly
from math import gcd
import sherpa_onnx

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"neural-voice"))
from voice_converter import VoiceConverter,RATE,spectrogram
from streaming import FAST,RAPID,StreamConfig
from phase_join import join
from quiet_conditioning import condition,self_test

def decode(payload):
    if not isinstance(payload,bytes) or not 0<len(payload)<=4_000_000:
        raise ValueError("Unexpected audio payload")
    x,sr=sf.read(io.BytesIO(payload),dtype="float32",always_2d=True)
    if x.shape[1]!=1 or not 8000<=sr<=48000 or not np.isfinite(x).all():
        raise ValueError("Invalid public mono recording")
    if not 3*sr<=len(x)<=10*sr:return None
    d=gcd(sr,RATE)
    return resample_poly(x[:,0],RATE//d,sr//d).astype(np.float32)

def select(path):
    groups={}
    # Read the fixed initial shard in source order. No selection by model scores.
    for batch in pq.ParquetFile(path).iter_batches(batch_size=16,columns=["speaker_id","id","audio"]):
        for row in batch.to_pylist():
            k=row["speaker_id"]
            g=groups.setdefault(k,{"clips":[],"ids":[],"samples":0,"heldout":None})
            if g["heldout"] is not None:continue
            x=decode(row["audio"]["bytes"])
            if x is None:continue
            if g["samples"]<15*RATE:
                g["clips"].append(x);g["ids"].append(row["id"]);g["samples"]+=len(x)
            else:
                g["heldout"]=x;g["heldout_id"]=row["id"]
            ready=[v for v in groups.values() if v["heldout"] is not None]
            if len(ready)>=8:
                return [{"reference":np.concatenate(g["clips"])[:15*RATE],
                         "heldout":g["heldout"]} for g in ready[4:8]]
    raise RuntimeError("Not enough predetermined eligible speakers")

def main():
    p=argparse.ArgumentParser()
    for k in ("data","models","verifier","report"):p.add_argument("--"+k,required=True)
    args=p.parse_args()
    cfg=sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=args.verifier,num_threads=1,provider="cpu")
    if not cfg.validate():raise RuntimeError("Invalid verifier config")
    extractor=sherpa_onnx.SpeakerEmbeddingExtractor(cfg)
    def embed(x):
        samples=resample_poly(x,320,441).astype(np.float32)
        stream=extractor.create_stream()
        stream.accept_waveform(sample_rate=16000,waveform=np.ascontiguousarray(samples))
        stream.input_finished()
        if not extractor.is_ready(stream):raise ValueError("Verifier not ready")
        v=np.asarray(extractor.compute(stream),dtype=np.float64)
        n=float(np.linalg.norm(v))
        if v.ndim!=1 or not np.isfinite(v).all() or n<1e-8:raise ValueError("Bad embedding")
        return v/n
    samples=select(args.data)
    anchors=[embed(s["heldout"]) for s in samples]
    refs={n:[embed(s["reference"][:n*RATE]) for s in samples] for n in (5,15)}
    same=[float(anchors[i]@refs[15][i]) for i in range(4)]
    different=[float(anchors[i]@refs[15][j]) for i in range(4) for j in range(4) if i!=j]
    baseline_wins=sum(float(anchors[i]@refs[15][i])>max(float(anchors[i]@refs[15][j]) for j in range(4) if j!=i) for i in range(4))
    self_test()
    vc=VoiceConverter(args.models,threads=2)
    rows=[];failures=[]
    for i,sample in enumerate(samples):
        j=(i+1)%4
        x=sample["heldout"];ref=samples[j]["reference"][:15*RATE]
        vc.reference_embedding(ref)
        for label,c in (("fast",FAST),("rapid",RAPID),("short600",StreamConfig(300,60,240))):
            count=RATE*24//10//c.hop
            padded=np.pad(x[:count*c.hop+c.overlap],(c.context,0))
            assert len(padded)>=count*c.hop+c.overlap+c.context
            for method in ("baseline","conditioned"):
                windows=[];times=[];gains=[];failed=False
                for k in range(count):
                    v=padded[k*c.hop:k*c.hop+c.window]
                    rms=float(np.sqrt(np.mean(v[c.context:]**2)))
                    if rms<.003:z=np.zeros(c.window,dtype=np.float32);gain=1.
                    else:
                        u,gain=condition(v,c.context) if method=="conditioned" else (v,1.)
                        start=time.perf_counter()
                        try:z=vc.convert(u,ref,seed=42+k,strength=1.)[0]
                        except ValueError as exc:
                            if str(exc)!="Silent converted voice":raise
                            failures.append({"pair":i,"profile":label,"method":method,"window":k,"active_rms":rms,"gain":gain})
                            failed=True;continue
                        times.append(time.perf_counter()-start)
                    gains.append(gain)
                    windows.append(z[c.context:].copy())
                if failed:continue
                wet,stats=join(windows,c.hop,c.overlap,RATE,"fixed")
                assert wet.shape==(count*c.hop,) and np.isfinite(wet).all() and np.max(np.abs(wet))<=.981
                e=embed(wet)
                rows.append({"pair":i,"profile":label,"method":method,"target_cosine":float(e@anchors[j]),
                    "source_cosine":float(e@anchors[i]),"p95_compute_ms":float(np.percentile(times,95))*1000,
                    "max_compute_ms":max(times)*1000,"gain_max":max(gains),"boosted_windows":sum(g>1 for g in gains),
                    "output_rms":float(np.sqrt(np.mean(wet*wet))),**stats})
    summary=[]
    for name in ("fast","rapid","short600"):
        a={r["pair"]:r for r in rows if r["profile"]==name and r["method"]=="baseline"}
        b={r["pair"]:r for r in rows if r["profile"]==name and r["method"]=="conditioned"}
        paired=sorted(a.keys()&b.keys())
        summary.append({"profile":name,"baseline_valid":len(a),"conditioned_valid":len(b),"expected":4,
          "recovered_pairs":len(b.keys()-a.keys()),"regressed_pairs":len(a.keys()-b.keys()),
          "paired_cosine_delta":float(np.mean([b[k]["target_cosine"]-a[k]["target_cosine"] for k in paired])) if paired else None,
          "paired_rms_ratio":float(np.mean([b[k]["output_rms"]/max(a[k]["output_rms"],1e-9) for k in paired])) if paired else None,
          "baseline_worst_compute_ms":max((r["max_compute_ms"] for r in a.values()),default=None),
          "conditioned_worst_compute_ms":max((r["max_compute_ms"] for r in b.values()),default=None)})
    report={"dataset":"openslr/librispeech_asr clean/test first shard, CC BY 4.0",
      "dataset_revision":"fed4943ea9bdc207dc01b65e0928dd100e18a2a1",
      "verifier":"WeSpeaker ResNet34 via sherpa-onnx (independent of OpenVoice)",
      "speakers":4,"pairs":4,"comparisons":len(rows),
      "baseline_same_mean":float(np.mean(same)),"baseline_different_mean":float(np.mean(different)),
      "baseline_same_top1":baseline_wins,"baseline_reliable":baseline_wins>=3,
      "summary":summary,"rows":rows,"active_model_failures":failures,"quality_gate_pass":not any(f["method"]=="conditioned" for f in failures),
      "limitations":"Research only: bounded source gain before inference; four previously used public English speech pairs. Same reference, seed and fixed overlap. Failure recovery is not evidence of intelligibility or perceptual quality. No recordings or embeddings exported."}
    Path(args.report).write_text(json.dumps(report,indent=2,allow_nan=False),encoding="utf-8")
    print("INDEPENDENT HUMAN QA",json.dumps({k:v for k,v in report.items() if k!="rows"}))
    if any(f["method"]=="conditioned" for f in failures):raise RuntimeError("Conditioned model still loses active windows")
if __name__=="__main__":main()
