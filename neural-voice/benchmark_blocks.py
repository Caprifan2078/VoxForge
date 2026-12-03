"""Offline block-throughput experiment, not a live microphone latency test."""
import argparse,json,time
from pathlib import Path
import numpy as np
from voice_converter import VoiceConverter,read_wav,write_wav,RATE
def main():
    p=argparse.ArgumentParser()
    for key in ("models","source","reference","report"):p.add_argument("--"+key,required=True)
    a=p.parse_args();model=VoiceConverter(a.models);source=read_wav(a.source);ref=read_wav(a.reference)
    model.reference_embedding(ref)
    # Use a fixed reference across consecutive blocks, and keep source context.
    rows=[]
    for seconds in (1.,1.5,2.):
        n=round(RATE*seconds);x=np.tile(source,int(np.ceil(12*RATE/len(source))+1))
        times=[]
        for i in range(6):
            chunk=x[i*n:(i+1)*n]
            t=time.perf_counter();z,stats=model.convert(chunk,ref,seed=i);elapsed=time.perf_counter()-t
            assert z.shape==chunk.shape and np.isfinite(z).all() and stats["reference_cache_hit"]
            times.append(elapsed)
        rows.append({"block_seconds":seconds,"median_seconds":float(np.median(times)),"p95_seconds":float(np.percentile(times,95)),"max_seconds":max(times),"all_under_block_duration":max(times)<seconds,"rtf_p95":float(np.percentile(times,95)/seconds)})
    report={"blocks":rows,"note":"Sequential inference throughput only. Minimum block buffering is 1–2 seconds before processing; no hardware I/O, overlap stitching or network routing tested."}
    Path(a.report).write_text(json.dumps(report,indent=2));print("NEURAL BLOCK BENCHMARK",json.dumps(report))
if __name__=="__main__":main()
