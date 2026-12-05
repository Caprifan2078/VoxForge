"""Actual streaming stress test: 80 seconds of synthetic speech; not device latency."""
import argparse,json,sys,time,resource
from pathlib import Path
import numpy as np
from meanvc2_onnx_smoke import verify,encode,render,read_wav,RATE,CHUNK,peak_safe

def soak(vc,x):
    n=80*RATE
    pattern=np.concatenate((x,np.zeros(RATE//4,np.float32)))
    signal=np.tile(pattern,(n+len(pattern)-1)//len(pattern))[:n]
    vc.reset();vc.rng=np.random.default_rng(42)
    times=[];resets=0;last=vc.vc_offset;out_samples=0;max_cache=0
    peak=0.;energy=0.;rss_before=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    for start in range(0,n,CHUNK):
        t=time.perf_counter();y=vc.process(signal[start:start+CHUNK]);times.append((time.perf_counter()-t)*1000)
        if not np.isfinite(y).all():raise ValueError("Nonfinite stream output")
        if vc.vc_offset<last:resets+=1
        last=vc.vc_offset
        max_cache=max(max_cache,max((a.shape[2] for a in vc.kv),default=0))
        out_samples+=len(y)
        if len(y):peak=max(peak,float(np.max(np.abs(y))));energy+=float(np.sum(y.astype(np.float64)**2))
    if resets<1 or max_cache>128 or not .9*n<=out_samples<=n+CHUNK or energy<=1:raise ValueError("Bad long stream/cache reset")
    return {"input_seconds":80,"chunks":len(times),"output_seconds_before_flush":out_samples/RATE,
            "vc_offset_resets":resets,"max_kv_frames":max_cache,"p50_ms":float(np.percentile(times,50)),
            "p95_ms":float(np.percentile(times,95)),"max_ms":max(times),"deadline_misses":sum(v>160 for v in times),
            "raw_peak":peak,"peak_rss_before_mib":rss_before/1024,
            "peak_rss_after_mib":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024}

def main():
    p=argparse.ArgumentParser()
    for key in ("models","host","source","output"):p.add_argument("--"+key,type=Path,required=True)
    p.add_argument("--references",type=Path,nargs=2,required=True)
    a=p.parse_args();verify(a.models);sys.path.insert(0,str(a.host.resolve()))
    from onnx_stream import OnnxStreamingVC
    x=read_wav(a.source,30);_,embeddings=encode(a.models,[read_wav(r,20) for r in a.references])
    vc=OnnxStreamingVC(a.models,suffix={g:".int8" for g in ("asr","dit","vocos")},threads=2,steps=3)
    first,_=render(vc,x,embeddings[0][0]);again,_=render(vc,x)
    if not np.allclose(first,again,rtol=1e-5,atol=1e-6):raise ValueError("Prepared target reuse mismatch")
    result=soak(vc,x)
    after,_=render(vc,x)
    if not np.allclose(first,after,rtol=1e-5,atol=1e-6):raise ValueError("State leaked after long session")
    other,_=render(vc,x,embeddings[1][0]);back,_=render(vc,x,embeddings[0][0])
    if not np.allclose(first,back,rtol=1e-5,atol=1e-6) or np.sqrt(np.mean((first-other)**2))<.001:raise ValueError("Target switch state leak")
    result.update(prepared_reuse=True,reset_after_long=True,target_a_b_a=True,
                  note="Back-to-back CPU blocks, no microphone, no realtime playout or thermal test. Peak RSS includes previous encoder initialization.")
    a.output.write_text(json.dumps(result,indent=2,allow_nan=False),encoding="utf-8")
    print("MEANVC2 STREAM SOAK "+json.dumps(result,allow_nan=False),flush=True)
if __name__=="__main__":main()
