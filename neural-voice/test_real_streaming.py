"""Run overlapping windows through actual ONNX model and preserve an audition WAV."""
import argparse,json,time
from pathlib import Path
import numpy as np
from voice_converter import VoiceConverter,read_wav,write_wav,spectrogram,RATE
from streaming import Stitcher,STABLE,FAST,RAPID,SHORT,CONTEXT_RAPID,LiveStrength
def main():
    p=argparse.ArgumentParser()
    for k in ("models","source","reference","output","report"):p.add_argument("--"+k,required=True)
    a=p.parse_args();model=VoiceConverter(a.models);x=read_wav(a.source);ref=read_wav(a.reference)
    model.reference_embedding(ref)
    reports=[]
    for name,c in (("stable",STABLE),("fast",FAST),("rapid",RAPID),("short600",SHORT),("context-rapid",CONTEXT_RAPID)):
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
    # Sustained actual ONNX conversion. No physical audio clock; report rather
    # than hide timing misses. Retain only bounded windows and aggregate data.
    c=SHORT
    count=200
    source=np.resize(x,c.hop*count+c.overlap).astype(np.float32)
    padded=np.pad(source,(c.context,0))
    control=LiveStrength(.65);amounts=[]
    def render(v,i):
        amount=control.advance();amounts.append(amount)
        return model.convert(v,ref,seed=i,strength=amount)[0]
    stitch=Stitcher(render,c);times=[];peaks=[];silent=0
    for i in range(count):
        if i%20==0:control.set((.65,.8,1.,.5)[(i//20)%4])
        t=time.perf_counter()
        z=stitch.push(padded[i*c.hop:i*c.hop+c.window])
        times.append(time.perf_counter()-t)
        assert z.shape==(c.hop,) and np.isfinite(z).all() and np.max(np.abs(z))<=.981
        peaks.append(float(np.max(np.abs(z))))
        if not np.any(z):silent+=1
    assert len(amounts)>0 and all(.01<=v<=1.0000001 for v in amounts)
    assert all(abs(a-b)<=.150000001 for a,b in zip(amounts,amounts[1:]))
    sustained={"audio_seconds":count*c.hop/RATE,"hops":count,"actual_model_calls":len(amounts),
        "p95_compute_ms":float(np.percentile(times,95))*1000,"p99_compute_ms":float(np.percentile(times,99))*1000,
        "max_compute_ms":max(times)*1000,"misses_240ms":sum(t>.24 for t in times),
        "misses_300ms":sum(t>.3 for t in times),"peak":max(peaks),"zero_output_hops":silent,
        "strength_min":min(amounts),"strength_max":max(amounts)}
    report={"sustained_short600":sustained,"profiles":reports,"note":"Actual offline model with fixed overlap and optional left context. Buffer lower bound excludes compute/device delay. No hardware I/O or perceptual validation."}
    Path(a.report).write_text(json.dumps(report,indent=2));print("NEURAL STITCH PASS",json.dumps(report))
if __name__=="__main__":main()
