"""Run overlapping windows through actual ONNX model and preserve an audition WAV."""
import argparse,json,time
from pathlib import Path
import numpy as np
from voice_converter import VoiceConverter,read_wav,write_wav,spectrogram,RATE
from streaming import Stitcher,STABLE,FAST,RAPID,SHORT
def main():
    p=argparse.ArgumentParser()
    for k in ("models","source","reference","output","report"):p.add_argument("--"+k,required=True)
    a=p.parse_args();model=VoiceConverter(a.models);x=read_wav(a.source);ref=read_wav(a.reference)
    model.reference_embedding(ref)
    reports=[]
    for name,c in (("stable",STABLE),("fast",FAST),("rapid",RAPID),("short600",SHORT)):
        count=round(8*RATE/c.hop)
        src=np.tile(x,5)[:c.hop*count+c.overlap]
        padded=np.pad(src,(c.context,0))
        stitch=Stitcher(lambda v,i:model.convert(v,ref,seed=i)[0],c)
        times=[];pieces=[]
        for i in range(count):
            t=time.perf_counter();z=stitch.push(padded[i*c.hop:i*c.hop+c.window]);times.append(time.perf_counter()-t);pieces.append(z)
        wet=np.concatenate(pieces);assert wet.shape==(c.hop*count,) and np.isfinite(wet).all() and np.max(np.abs(wet))<=.981
        assert float(np.sqrt(np.mean((wet-src[:len(wet)])**2)))>.001
        out=Path(a.output) if name=="stable" else Path(a.output).with_name("streaming-"+name+".wav")
        write_wav(out,wet)
        target=model.embed(spectrogram(ref));converted=model.embed(spectrogram(wet))
        similarity=float(np.sum(target*converted)/max(1e-9,np.linalg.norm(target)*np.linalg.norm(converted)))
        seams=[float(abs(wet[i*c.hop]-wet[i*c.hop-1])) for i in range(1,count)]
        reports.append({"profile":name,"hops":count,"window_seconds":c.window/RATE,"hop_seconds":c.hop/RATE,"overlap_seconds":c.overlap/RATE,"context_seconds":c.context/RATE,"startup_buffer_seconds":(2*c.hop+c.overlap)/RATE,
                "p95_compute_seconds":float(np.percentile(times,95)),"max_compute_seconds":max(times),"all_under_hop":max(times)<c.hop/RATE,"eligible_with_20_percent_margin":max(times)<=c.hop/RATE*.8,
                "target_cosine":similarity,"max_boundary_jump":max(seams)})
    report={"profiles":reports,"note":"Actual offline model with fixed overlap and optional left context. Buffer lower bound excludes compute/device delay. No hardware I/O or perceptual validation."}
    Path(a.report).write_text(json.dumps(report,indent=2));print("NEURAL STITCH PASS",json.dumps(report))
if __name__=="__main__":main()
