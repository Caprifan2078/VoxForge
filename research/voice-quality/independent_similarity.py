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
from voice_converter import VoiceConverter,RATE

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
    rows=[]
    for i,s in enumerate(samples):
        j=(i+1)%4
        x=s["heldout"];target=samples[j]
        baseline=float(anchors[i]@anchors[j])
        for duration in (5,15):
            ref=target["reference"][:duration*RATE]
            for strength in (.65,.8,1.):
                t=time.perf_counter()
                z,stats=vc.convert(x,ref,seed=42,strength=strength)
                elapsed=time.perf_counter()-t
                if z.shape!=x.shape or not np.isfinite(z).all():raise ValueError("Invalid result")
                e=embed(z)
                target_cos=float(e@anchors[j]);source_cos=float(e@anchors[i])
                rows.append({"pair":i,"reference_seconds":duration,"strength":strength,
                  "source_target_cosine":baseline,"converted_target_cosine":target_cos,
                  "converted_source_cosine":source_cos,
                  "gain":target_cos-baseline,
                  "target_closer_than_source":target_cos>source_cos,
                  "compute_seconds":elapsed,"audio_seconds":len(x)/RATE,
                  "rtf":elapsed/(len(x)/RATE)})
    summary=[]
    for duration in (5,15):
        for strength in (.65,.8,1.):
            group=[r for r in rows if r["reference_seconds"]==duration and r["strength"]==strength]
            summary.append({"reference_seconds":duration,"strength":strength,"pairs":len(group),
              "mean_target_cosine":float(np.mean([r["converted_target_cosine"] for r in group])),
              "mean_gain":float(np.mean([r["gain"] for r in group])),
              "target_closer_count":sum(r["target_closer_than_source"] for r in group),
              "mean_rtf":float(np.mean([r["rtf"] for r in group]))})
    report={"dataset":"openslr/librispeech_asr clean/test first shard, CC BY 4.0",
      "dataset_revision":"fed4943ea9bdc207dc01b65e0928dd100e18a2a1",
      "verifier":"WeSpeaker ResNet34 via sherpa-onnx (independent of OpenVoice)",
      "speakers":4,"pairs":4,"comparisons":len(rows),
      "baseline_same_mean":float(np.mean(same)),"baseline_different_mean":float(np.mean(different)),
      "baseline_same_top1":baseline_wins,"baseline_reliable":baseline_wins>=3,
      "summary":summary,"rows":rows,
      "limitations":"English public read speech, small sample; embedding cosine is not percentage similarity or listening quality. Whole-utterance compute is not live device latency. No audio or identities exported."}
    Path(args.report).write_text(json.dumps(report,indent=2,allow_nan=False),encoding="utf-8")
    print("INDEPENDENT HUMAN QA",json.dumps({k:v for k,v in report.items() if k!="rows"}))
if __name__=="__main__":main()
