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
from source_stability import SourceStability, self_test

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
    class ExperimentConverter(VoiceConverter):
        smoother=None
        def source_embedding(self,spec):
            current=super().source_embedding(spec)
            return current if self.smoother is None else self.smoother.push(current)
    vc=ExperimentConverter(args.models,threads=2)
    rows=[]
    for i,sample in enumerate(samples):
        j=(i+1)%4
        x=sample["heldout"];ref=samples[j]["reference"][:15*RATE]
        vc.reference_embedding(ref)
        for label,c in (("fast",FAST),("rapid",RAPID),("short600",StreamConfig(300,60,240))):
            count=RATE*24//10//c.hop
            padded=np.pad(x[:count*c.hop+c.overlap],(c.context,0))
            assert len(padded)>=count*c.hop+c.overlap+c.context
            for method in ("baseline","smoothed"):
                vc.smoother=SourceStability(.35) if method=="smoothed" else None
                windows=[];times=[];silent_windows=0
                for k in range(count):
                    v=padded[k*c.hop:k*c.hop+c.window]
                    silent=float(np.sqrt(np.mean(v[c.context:]*v[c.context:])))<.003
                    silent_windows+=int(silent)
                    start=time.perf_counter()
                    if silent:
                        z=np.zeros(c.window,dtype=np.float32)
                        if vc.smoother is not None:vc.smoother.reset()
                    else:z=vc.convert(v,ref,seed=42+k,strength=1.)[0]
                    times.append(time.perf_counter()-start)
                    windows.append(z[c.context:].copy())
                wet,stats=join(windows,c.hop,c.overlap,RATE,"fixed")
                assert wet.shape==(count*c.hop,) and np.isfinite(wet).all() and np.max(np.abs(wet))<=.981
                e=embed(wet)
                rows.append({"pair":i,"profile":label,"method":method,"target_cosine":float(e@anchors[j]),
                    "source_cosine":float(e@anchors[i]),"p95_compute_ms":float(np.percentile(times,95))*1000,
                    "max_compute_ms":max(times)*1000,"silent_windows":silent_windows,
                    "output_rms":float(np.sqrt(np.mean(wet*wet))),**stats})
            vc.smoother=None
    summary=[]
    for name in ("fast","rapid","short600"):
        a=[r for r in rows if r["profile"]==name and r["method"]=="baseline"]
        b=[r for r in rows if r["profile"]==name and r["method"]=="smoothed"]
        assert [r["pair"] for r in a]==[r["pair"] for r in b]==list(range(4))
        summary.append({"profile":name,"pairs":4,
          "baseline_target_mean":float(np.mean([r["target_cosine"] for r in a])),
          "smoothed_target_mean":float(np.mean([r["target_cosine"] for r in b])),
          "paired_cosine_delta":float(np.mean([y["target_cosine"]-x["target_cosine"] for x,y in zip(a,b)])),
          "baseline_overlap_rms_ratio":float(np.mean([r["overlap_rms_ratio"] for r in a])),
          "smoothed_overlap_rms_ratio":float(np.mean([r["overlap_rms_ratio"] for r in b])),
          "baseline_max_boundary_jump":max(r["max_boundary_jump"] for r in a),
          "smoothed_max_boundary_jump":max(r["max_boundary_jump"] for r in b),
          "baseline_worst_compute_ms":max(r["max_compute_ms"] for r in a),
          "smoothed_worst_compute_ms":max(r["max_compute_ms"] for r in b)})
    report={"dataset":"openslr/librispeech_asr clean/test first shard, CC BY 4.0",
      "dataset_revision":"fed4943ea9bdc207dc01b65e0928dd100e18a2a1",
      "verifier":"WeSpeaker ResNet34 via sherpa-onnx (independent of OpenVoice)",
      "speakers":4,"pairs":4,"comparisons":len(rows),
      "baseline_same_mean":float(np.mean(same)),"baseline_different_mean":float(np.mean(different)),
      "baseline_same_top1":baseline_wins,"baseline_reliable":baseline_wins>=3,
      "summary":summary,"rows":rows,
      "limitations":"Experimental source embedding smoothing with reset on silent windows. Same four previously used English public speakers, same reference and seed, fixed overlap, 2.4-second intervals. No perceptual, Russian, intelligibility or physical latency validation. No recordings or embeddings exported."}
    Path(args.report).write_text(json.dumps(report,indent=2,allow_nan=False),encoding="utf-8")
    print("INDEPENDENT HUMAN QA",json.dumps({k:v for k,v in report.items() if k!="rows"}))
if __name__=="__main__":main()
