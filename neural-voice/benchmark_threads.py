"""Paired CPU-only ONNX benchmark on the same host, not a microphone latency test."""
import argparse
import gc
import json
import os
from pathlib import Path
import time
import numpy as np
from voice_converter import VoiceConverter,read_wav,spectrogram,RATE
from streaming import FAST

def main():
    p=argparse.ArgumentParser()
    for k in ("models","source","reference","report"):p.add_argument("--"+k,required=True)
    a=p.parse_args()
    x=read_wav(a.source);ref=read_wav(a.reference)
    src=x[:FAST.window]
    # Benchmark separate warmed sessions sequentially to avoid competing thread pools.
    # A rotated order repeats the measurements and reduces first-run/thermal bias.
    configs=sorted({1,2,min(4,os.cpu_count() or 1)})
    rows={n:[] for n in configs};examples={}
    for order in (configs,list(reversed(configs))):
        for n in order:
            m=VoiceConverter(a.models,threads=n)
            m.reference_embedding(ref)
            m.convert(src,ref,seed=42,strength=.65)
            for _ in range(3):
                y,s=m.convert(src,ref,seed=42,strength=.65)
                assert y.shape==src.shape and np.isfinite(y).all() and np.max(np.abs(y))<=.981
                rows[n].append(s)
                if n not in examples:examples[n]=y.copy()
            del m;gc.collect()
    baseline=examples[configs[-1]]
    report=[]
    for n in configs:
        s=rows[n]
        row={"threads":n,"samples":len(s),"p95_ms":1000*float(np.percentile([q["inference_seconds"] for q in s],95)),
             "median_ms":1000*float(np.median([q["inference_seconds"] for q in s])),
             "median_decoder_ms":1000*float(np.median([q["decoder_seconds"] for q in s])),
             "median_embedding_ms":1000*float(np.median([q["embedding_seconds"] for q in s])),
             "median_spectrogram_ms":1000*float(np.median([q["spectrogram_seconds"] for q in s])),
             "waveform_rms_delta_vs_default":float(np.sqrt(np.mean((examples[n]-baseline)**2)))}
        report.append(row)
    result={"profiles":report,"logical_cpu_count":os.cpu_count(),"best_p95_threads":min(report,key=lambda q:q["p95_ms"])["threads"],
            "note":"Paired warm ONNX runs, one host and one 1-second window; not end-to-end delay or portable performance. Default remains unchanged."}
    Path(a.report).write_text(json.dumps(result,indent=2));print("CPU THREAD BENCHMARK",json.dumps(result))
if __name__=="__main__":main()
