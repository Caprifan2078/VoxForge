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
import voice_converter as engine
import hashlib
import urllib.request
import tempfile
import os
import re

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

def fetch_fp16(dest):
    # Research-only trust bootstrap: official model card publishes 12 hex digits.
    # Record full LFS digests/revision, verify downloads, do not promote to production.
    repo="moonbox-dev/OpenVoiceV2-ONNX"
    prefixes={"ref_encoder.onnx":"50742432520f","converter.onnx":"22a79ab872d1"}
    dest=Path(dest);dest.mkdir(parents=True,exist_ok=True)
    with urllib.request.urlopen("https://huggingface.co/api/models/"+repo+"?blobs=true",timeout=60) as f:
        meta=json.load(f)
    if meta.get("id")!=repo:raise ValueError("Unexpected model repo")
    revision=meta["sha"]
    if not re.fullmatch(r"[a-f0-9]{40}",revision):raise ValueError("Invalid revision")
    siblings={f["rfilename"]:f for f in meta["siblings"]}
    pins={}
    for name,prefix in prefixes.items():
        member="fp16/"+name
        item=siblings[member];digest=item["lfs"]["sha256"];size=item["lfs"]["size"]
        if not re.fullmatch(r"[a-f0-9]{64}",digest) or not digest.startswith(prefix) or type(size)!=int or not 0<size<100_000_000:raise ValueError("Unexpected FP16 artifact")
        target=dest/name
        fd,tmp=tempfile.mkstemp(dir=dest,suffix=".part")
        try:
            h=hashlib.sha256();n=0
            with os.fdopen(fd,"wb") as out,urllib.request.urlopen(f"https://huggingface.co/{repo}/resolve/{revision}/{member}",timeout=120) as src:
                while chunk:=src.read(1024*1024):
                    n+=len(chunk)
                    if n>size:raise ValueError("Oversized FP16 model")
                    h.update(chunk);out.write(chunk)
            if n!=size or h.hexdigest()!=digest:raise ValueError("FP16 checksum failed")
            os.replace(tmp,target)
        finally:
            if os.path.exists(tmp):os.unlink(tmp)
        pins[name]=digest
    return {"repository":repo,"revision":revision,"files":pins,"trust":"Published 48-bit digest prefixes and full LFS metadata; exploratory only"}

def main():
    p=argparse.ArgumentParser()
    for k in ("data","models","fp16","verifier","report"):p.add_argument("--"+k,required=True)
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
    original_pins=dict(engine.MODELS)
    fp16=fetch_fp16(args.fp16)
    rows=[]
    for precision,folder,pins in (("int8",args.models,original_pins),("fp16",args.fp16,fp16["files"])):
        # Only this isolated process may substitute independently verified research graphs.
        engine.MODELS=pins
        try:
            vc=VoiceConverter(folder,threads=2)
            for i,sample in enumerate(samples):
                j=(i+1)%4
                x=sample["heldout"];ref=samples[j]["reference"][:15*RATE]
                vc.reference_embedding(ref)
                vc.convert(x,ref,seed=42,strength=1.)
                t=time.perf_counter()
                z,stats=vc.convert(x,ref,seed=42,strength=1.)
                elapsed=time.perf_counter()-t
                assert z.shape==x.shape and np.isfinite(z).all() and np.max(np.abs(z))<=.981
                e=embed(z)
                rows.append({"pair":i,"precision":precision,"status":"ok","target_cosine":float(e@anchors[j]),
                    "source_cosine":float(e@anchors[i]),"seconds":len(x)/RATE,"rtf":elapsed/(len(x)/RATE),
                    "peak":float(np.max(np.abs(z)))})
            del vc
        except Exception as exc:
            if precision=="int8":raise
            rows.append({"precision":precision,"status":"rejected","error_type":type(exc).__name__,"detail":str(exc)[:500]})
        finally:engine.MODELS=original_pins
    summary=[]
    for precision in ("int8","fp16"):
        ok=[r for r in rows if r["precision"]==precision and r["status"]=="ok"]
        summary.append({"precision":precision,"valid_pairs":len(ok),"mean_target_cosine":float(np.mean([r["target_cosine"] for r in ok])) if ok else None,
            "mean_rtf":float(np.mean([r["rtf"] for r in ok])) if ok else None})
    if len([r for r in rows if r["precision"]=="fp16" and r["status"]=="ok"])==4:
        a=[r for r in rows if r["precision"]=="int8"];b=[r for r in rows if r["precision"]=="fp16"]
        assert [r["pair"] for r in a]==[r["pair"] for r in b]
        summary.append({"paired_mean_delta":float(np.mean([y["target_cosine"]-x["target_cosine"] for x,y in zip(a,b)]))})
    report={"dataset":"openslr/librispeech_asr clean/test first shard, CC BY 4.0",
      "dataset_revision":"fed4943ea9bdc207dc01b65e0928dd100e18a2a1",
      "verifier":"WeSpeaker ResNet34 via sherpa-onnx (independent of OpenVoice)",
      "speakers":4,"pairs":4,"comparisons":sum(r["status"]=="ok" for r in rows),
      "baseline_same_mean":float(np.mean(same)),"baseline_different_mean":float(np.mean(different)),
      "baseline_same_top1":baseline_wins,"baseline_reliable":baseline_wins>=3,
      "summary":summary,"rows":rows,"fp16_provenance":fp16,
      "limitations":"Four additional English speakers from same public shard, selected before inference. Same utterances, seed, conditioning and CPU thread count. Full-utterance compute, not physical live latency. No naturalness/intelligibility, Russian or celebrity identity claim. FP16 metadata pins require independent review before promotion. No audio or embeddings exported."}
    Path(args.report).write_text(json.dumps(report,indent=2,allow_nan=False),encoding="utf-8")
    print("INDEPENDENT HUMAN QA",json.dumps({k:v for k,v in report.items() if k!="rows"}))
if __name__=="__main__":main()
