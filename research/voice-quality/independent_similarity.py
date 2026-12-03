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
from streaming import Stitcher,StreamConfig,FAST,RAPID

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
            if len(ready)>=4:
                return [{"reference":np.concatenate(g["clips"])[:15*RATE],
                         "heldout":g["heldout"]} for g in ready[:4]]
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
    vc=VoiceConverter(args.models,threads=2)
    profiles=(("fast",FAST),("rapid",RAPID),("short600",StreamConfig(300,60,240)),("short500",StreamConfig(200,40,260)))
    rows=[]
    # 2.4 s is divisible by all four hops; retain exactly the same speech interval.
    count_samples=RATE*24//10
    for i,sample in enumerate(samples):
        j=(i+1)%4
        x=sample["heldout"];ref=samples[j]["reference"][:15*RATE]
        assert len(ref)==15*RATE
        vc.reference_embedding(ref)
        baseline=float(anchors[i]@anchors[j])
        for name,c in profiles:
            row={"pair":i,"profile":name,"context_ms":c.context_ms,"window_ms":c.hop_ms+c.overlap_ms+c.context_ms,
                 "hop_ms":c.hop_ms,"minimum_buffer_ms":2*c.hop_ms+c.overlap_ms}
            try:
                assert count_samples%c.hop==0 and len(x)>=count_samples+c.overlap
                padded=np.pad(x[:count_samples+c.overlap],(c.context,0))
                # Separate one real warm-up from measured converted blocks.
                vc.convert(padded[:c.window],ref,seed=42,strength=1.)
                stitch=Stitcher(lambda v,k:vc.convert(v,ref,seed=42+k,strength=1.)[0],c)
                times=[];pieces=[]
                for k in range(count_samples//c.hop):
                    t=time.perf_counter()
                    pieces.append(stitch.push(padded[k*c.hop:k*c.hop+c.window]))
                    times.append(time.perf_counter()-t)
                wet=np.concatenate(pieces)
                assert wet.shape==(count_samples,) and np.isfinite(wet).all()
                assert np.sqrt(np.mean(wet*wet))>.001
                e=embed(wet)
                row.update(status="ok",target_cosine=float(e@anchors[j]),source_cosine=float(e@anchors[i]),
                    baseline_cosine=baseline,p95_compute_ms=float(np.percentile(times,95))*1000,
                    max_compute_ms=max(times)*1000,eligible=max(times)<=c.hop_ms*.8/1000,
                    max_boundary_jump=max(float(abs(wet[k*c.hop]-wet[k*c.hop-1])) for k in range(1,len(pieces))))
            except Exception as exc:
                if name in ("fast","rapid"):raise
                row.update(status="rejected",error_type=type(exc).__name__)
            rows.append(row)
    summary=[]
    for name,c in profiles:
        group=[r for r in rows if r["profile"]==name]
        ok=[r for r in group if r["status"]=="ok"]
        summary.append({"profile":name,"pairs":len(group),"valid_pairs":len(ok),
          "eligible_pairs":sum(r["eligible"] for r in ok),
          "mean_target_cosine":float(np.mean([r["target_cosine"] for r in ok])) if ok else None,
          "worst_compute_ms":max((r["max_compute_ms"] for r in ok),default=None),
          "buffer_ms":2*c.hop_ms+c.overlap_ms})
    report={"dataset":"openslr/librispeech_asr clean/test first shard, CC BY 4.0",
      "dataset_revision":"fed4943ea9bdc207dc01b65e0928dd100e18a2a1",
      "verifier":"WeSpeaker ResNet34 via sherpa-onnx (independent of OpenVoice)",
      "speakers":4,"pairs":4,"comparisons":len(rows),
      "baseline_same_mean":float(np.mean(same)),"baseline_different_mean":float(np.mean(different)),
      "baseline_same_top1":baseline_wins,"baseline_reliable":baseline_wins>=3,
      "summary":summary,"rows":rows,
      "limitations":"Shorter model context experiment on previously used four English public speakers. Identical 2.4s speech intervals, fixed strength. Timing is offline compute and buffering lower bound, not physical latency. No intelligibility/naturalness claim. No audio or embeddings exported."}
    Path(args.report).write_text(json.dumps(report,indent=2,allow_nan=False),encoding="utf-8")
    print("INDEPENDENT HUMAN QA",json.dumps({k:v for k,v in report.items() if k!="rows"}))
if __name__=="__main__":main()
