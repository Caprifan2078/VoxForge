"""Run overlapping windows through actual ONNX model and preserve an audition WAV."""
import argparse,json,time
from pathlib import Path
import numpy as np
from voice_converter import VoiceConverter,read_wav,write_wav,spectrogram,RATE
from streaming import Stitcher,HOP,OVERLAP,WINDOW
def main():
    p=argparse.ArgumentParser()
    for k in ("models","source","reference","output","report"):p.add_argument("--"+k,required=True)
    a=p.parse_args();model=VoiceConverter(a.models);x=read_wav(a.source);ref=read_wav(a.reference)
    src=np.tile(x,4)[:HOP*8+OVERLAP]
    model.reference_embedding(ref)
    stitch=Stitcher(lambda v,i:model.convert(v,ref,seed=i)[0])
    times=[];pieces=[]
    for i in range(8):
        t=time.perf_counter();z=stitch.push(src[i*HOP:i*HOP+WINDOW]);times.append(time.perf_counter()-t);pieces.append(z)
    wet=np.concatenate(pieces);assert wet.shape==(HOP*8,) and np.isfinite(wet).all() and np.max(np.abs(wet))<=.981
    assert float(np.sqrt(np.mean((wet-src[:len(wet)])**2)))>.001
    write_wav(a.output,wet)
    target=model.embed(spectrogram(ref));converted=model.embed(spectrogram(wet))
    similarity=float(np.sum(target*converted)/max(1e-9,np.linalg.norm(target)*np.linalg.norm(converted)))
    seams=[float(abs(wet[i*HOP]-wet[i*HOP-1])) for i in range(1,8)]
    report={"hops":8,"window_seconds":1.2,"hop_seconds":1.0,"overlap_seconds":.2,"startup_buffer_seconds":2.2,
            "p95_compute_seconds":float(np.percentile(times,95)),"max_compute_seconds":max(times),"all_under_hop":max(times)<1,
            "target_cosine":similarity,"max_boundary_jump":max(seams),
            "note":"Actual offline model + fixed overlap crossfade. Startup buffering excludes compute and device latency. No physical I/O or perceptual validation."}
    Path(a.report).write_text(json.dumps(report,indent=2));print("NEURAL STITCH PASS",json.dumps(report))
if __name__=="__main__":main()
