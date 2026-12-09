"""Experimental real MeanVC2 ONNX smoke, using pinned public upstream runtime.
Only synthetic test speech. No microphone, user data or model redistribution."""
import argparse,hashlib,json,math,sys,time,wave,platform,os
from pathlib import Path
import numpy as np
import onnxruntime as ort

REVISION="2db97430c6e315a819daa30e255e14615205a3d1"
FILES={
    "fbank.onnx":(908339,"ecbe193170abe98a8c0ba9299e8fe21b418145aca924e351c667b9257c3e28c8"),
    "asr.int8.onnx":(28655587,"553869e3159af4497582072e66f09c16032a3b98ac2bad5c195b7443627616be"),
    "gtm.onnx":(17441893,"f03ff1e9da3c373445f7518fa36fc99980fe4326447235fa89ea1923f57ee224"),
    "dit.int8.onnx":(13849138,"52ac682ed1790b196333d1dbf99fa2806b6c52076c85e438c9dede968572675a"),
    "vocos.int8.onnx":(12998461,"a0dbd4c83708f6e787ceebf1c1b0833398dbdea6af770887d27b19119bba2e16"),
    "speaker/speaker.int8.onnx":(387106790,"ccd31b45eb2162937b94921d6e64fdd2cf5bf77193ad6f738e85f06a914a95ca"),
}
FP32_FILES={
    "asr.onnx":(75781489,"27b03b3c64ef89d7d0b60e686b62f84ee5ef4f9ca943d1fab6def306721e33d9"),
    "dit.onnx":(53572968,"6e56208ad1de532ffac9c0fc622049049908096dabb1b9816e9ded45a505dce3"),
    "vocos.onnx":(36489112,"f5f08602215204d1da27df5f74939084f0a9f7709fa1a1c976e330fa0391c95d"),
}
SPEAKER_FP32_FILES={"speaker/speaker.onnx":(1296503955,"875256c7738f9d573fa215dc4c327dcf509cfc132918cc39beac5425fecb610b")}
RATE=16000
CHUNK=2560

def verify(root,fp32=False,*,speaker_fp32=False):
    expected={**FILES,**(FP32_FILES if fp32 else {}),**(SPEAKER_FP32_FILES if speaker_fp32 else {})}
    for name,(size,digest) in expected.items():
        path=root/name
        if not path.is_file() or path.stat().st_size!=size:raise ValueError("Missing or wrong size: "+name)
        with path.open("rb") as f:actual=hashlib.file_digest(f,"sha256").hexdigest()
        if actual!=digest:raise ValueError("Hash mismatch: "+name)

def fingerprint(x):
    return hashlib.sha256(np.ascontiguousarray(x,dtype="<f4").tobytes()).hexdigest()

def compare_arrays(expected,actual):
    """Report reproducibility, not a perceptual similarity measure."""
    a=np.asarray(expected,dtype=np.float32);b=np.asarray(actual,dtype=np.float32)
    if a.shape!=b.shape or not len(a) or not np.isfinite(a).all() or not np.isfinite(b).all():
        raise ValueError("Invalid reproducibility comparison")
    d=a.astype(np.float64)-b.astype(np.float64)
    return {"exact":bool(np.array_equal(a,b)),"allclose":bool(np.allclose(a,b,rtol=1e-5,atol=1e-6)),
            "max_abs":float(np.max(np.abs(d))),"rms_delta":float(np.sqrt(np.mean(d*d))),
            "expected_sha256":fingerprint(a),"actual_sha256":fingerprint(b)}

def environment():
    # Report architecture and CPU features, not machine names or identifiers.
    cpu_model=None;cpu_flags=[]
    try:
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("model name") and cpu_model is None:cpu_model=line.split(":",1)[1].strip()
            if line.startswith("flags") and not cpu_flags:cpu_flags=sorted(line.split(":",1)[1].split())
    except OSError:pass
    return {"machine":platform.machine(),"system":platform.system(),"cpu_model":cpu_model,
            "cpu_flags":cpu_flags,"logical_cpus":os.cpu_count(),"ort":ort.__version__,
            "numpy":np.__version__,"providers":ort.get_available_providers()}

def host_quality(environment_info):
    """Classify observed feature evidence, not compatibility or quality approval."""
    machine=str(environment_info.get("machine","")).lower()
    flags=set(environment_info.get("cpu_flags") or ())
    if machine not in ("x86_64","amd64","x64") or not flags:
        category="unknown"
        warning="CPU feature evidence unavailable; MeanVC2 quality is unverified on this host."
    elif flags.intersection(("avx512_vnni","avx_vnni","avxvnni")):
        category="vnni_reported"
        warning="VNNI reported; this is not a quality guarantee. Listen to the result."
    elif "avx2" in flags:
        category="avx2_without_reported_vnni"
        warning="MeanVC2 INT8 quality differed on a tested AVX2-only host. Compare with OpenVoice before use."
    else:
        category="other_x86"
        warning="Unverified x86 feature set; MeanVC2 quality requires listening."
    return {"category":category,"warning":warning,"quality_approved":False}


def read_wav(path,maximum):
    with wave.open(str(path),"rb") as w:
        n=w.getnframes()
        if (w.getframerate(),w.getnchannels(),w.getsampwidth())!=(RATE,1,2) or not 3*RATE<=n<=maximum*RATE:raise ValueError("Expected 16 kHz PCM16 mono")
        raw=w.readframes(n)
    if len(raw)!=2*n:raise ValueError("Truncated WAV")
    x=np.frombuffer(raw,dtype="<i2").astype(np.float32)/32768
    if np.sqrt(np.mean(x*x))<.003:raise ValueError("Silent source")
    return x

def peak_safe(x):
    if x.ndim!=1 or not np.isfinite(x).all() or not len(x):raise ValueError("Bad output")
    peak=float(np.max(np.abs(x)))
    gain=min(1.,.98/max(peak,1e-12))
    return np.asarray(x*gain,dtype=np.float32),gain

def write_wav(path,x):
    if x.ndim!=1 or not np.isfinite(x).all() or not len(x):raise ValueError("Bad output")
    x,_=peak_safe(x)
    with wave.open(str(path),"wb") as w:
        w.setparams((1,2,RATE,0,"NONE","not compressed"))
        w.writeframes(np.rint(x*32767).astype("<i2").tobytes())

def encode(root,references,*,speaker_fp32=False):
    if type(speaker_fp32)!=bool:raise ValueError("Invalid speaker precision flag")
    options=ort.SessionOptions();options.intra_op_num_threads=2;options.inter_op_num_threads=1
    started=time.perf_counter()
    filename="speaker/speaker.onnx" if speaker_fp32 else "speaker/speaker.int8.onnx"
    session=ort.InferenceSession(str(root/filename),options,providers=["CPUExecutionProvider"])
    load=time.perf_counter()-started;rows=[]
    for x in references:
        started=time.perf_counter();z=session.run(["embedding"],{"wav":x[None,:]})[0]
        if z.shape!=(1,256) or not np.isfinite(z).all() or np.linalg.norm(z)<1e-8:raise ValueError("Bad embedding")
        rows.append((z,time.perf_counter()-started))
    return load,rows

def render(vc,x,embedding=None,*,causal_gain=False,slow_gain=False):
    if type(causal_gain)!=bool or type(slow_gain)!=bool or (causal_gain and slow_gain):raise ValueError("Invalid gain flags")
    from meanvc2_gain import CausalSpeechGain, SlowSpeechGain
    conditioner=SlowSpeechGain() if slow_gain else CausalSpeechGain() if causal_gain else None
    gains=[];gain_times=[]
    if embedding is not None:vc.set_target(embedding)
    else:
        if vc.spk is None:raise ValueError("Prepare a target voice first")
        vc.reset()
    vc.rng=np.random.default_rng(42)
    pieces=[];times=[];first=None;fed=0
    n=len(x);padded=np.pad(x,(0,(-n)%CHUNK))
    for k in range(len(padded)//CHUNK+4):
        chunk=padded[k*CHUNK:(k+1)*CHUNK] if k*CHUNK<len(padded) else np.zeros(CHUNK,np.float32)
        start=time.perf_counter()
        if conditioner is not None:
            chunk,gain=conditioner.process(chunk)
            if k*CHUNK<len(padded):
                gains.append(20*math.log10(gain))
                gain_times.append((time.perf_counter()-start)*1000)
        y=vc.process(chunk);ms=(time.perf_counter()-start)*1000;fed+=CHUNK
        if not np.isfinite(y).all():raise ValueError("Nonfinite output")
        if k*CHUNK<len(padded):times.append(ms)
        if len(y):
            if first is None:first=fed/RATE*1000+ms
            pieces.append(y)
    if not pieces:raise ValueError("No converted audio")
    raw=np.concatenate(pieces)
    if len(raw)<n:raise ValueError("Insufficient output after flush")
    # Keep first n output samples; no assertion of sample-perfect alignment.
    y=raw[:n]
    if np.sqrt(np.mean(y*y))<.001:raise ValueError("Silent conversion")
    return y,{"input_seconds":n/RATE,"raw_output_seconds":len(raw)/RATE,"output_seconds":len(y)/RATE,
        "first_output_buffer_plus_compute_ms":first,"p50_ms":float(np.percentile(times,50)),
        "p95_ms":float(np.percentile(times,95)),"max_ms":max(times),"deadline_misses":sum(v>160 for v in times),
        "chunks":len(times),"peak":float(np.max(np.abs(y))),"rms":float(np.sqrt(np.mean(y*y))),
        "causal_gain":causal_gain,"slow_gain":slow_gain,"gain_db_range":[min(gains),max(gains)] if gains else None,
        "gain_p95_ms":float(np.percentile(gain_times,95)) if gain_times else None}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--models",type=Path,required=True);p.add_argument("--host",type=Path,required=True)
    p.add_argument("--source",type=Path,required=True);p.add_argument("--references",type=Path,nargs=2,required=True)
    p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    verify(a.models)
    sys.path.insert(0,str(a.host.resolve()))
    from onnx_stream import OnnxStreamingVC
    x=read_wav(a.source,30);refs=[read_wav(f,20) for f in a.references]
    speaker_load,encoded=encode(a.models,[refs[0],refs[1],refs[0]])
    embeddings=encoded[:2]
    repeat_delta=float(np.max(np.abs(encoded[0][0]-encoded[2][0])))
    if np.array_equal(embeddings[0][0],embeddings[1][0]):raise ValueError("Identical reference embeddings")
    vc=OnnxStreamingVC(a.models,suffix={g:".int8" for g in ("asr","dit","vocos")},threads=2,steps=3)
    a.output.mkdir(parents=True,exist_ok=True)
    ys=[];rows=[]
    for i,(embedding,seconds) in enumerate(embeddings):
        y,report=render(vc,x,embedding);ys.append(y)
        report.update(reference=i+1,embedding_seconds=seconds);rows.append(report)
        write_wav(a.output/f"voice-{i+1}.wav",y)
    delta=float(np.sqrt(np.mean((ys[0]-ys[1])**2)))
    if delta<.001:raise ValueError("Outputs do not respond to different reference embeddings")
    write_wav(a.output/"source.wav",x)
    # Synthetic reference only: distinguish speaker-encoder session variance
    # from conversion-session variance, while holding the input and seed fixed.
    _,independent=encode(a.models,[refs[0]])
    independent_embedding=independent[0][0]
    encoder_repro=compare_arrays(embeddings[0][0],independent_embedding)
    fresh=OnnxStreamingVC(a.models,suffix={g:".int8" for g in ("asr","dit","vocos")},threads=2,steps=3)
    # Reversed reference order on a separate session catches initialization or
    # target-order dependence that a single-session reset check cannot see.
    second_first,_=render(fresh,x,embeddings[1][0])
    first_second,_=render(fresh,x,embeddings[0][0])
    independent_first,_=render(fresh,x,independent_embedding)
    reproducibility={
        "independent_encoder":encoder_repro,
        "reference_2_new_session_first":compare_arrays(ys[1],second_first),
        "reference_1_new_session_second":compare_arrays(ys[0],first_second),
        "reference_1_independent_encoder":compare_arrays(ys[0],independent_first),
    }
    report={"revision":REVISION,"runtime":ort.__version__,"speaker_load_seconds":speaker_load,
            "stream_load_seconds":vc.load_seconds,"model_bytes":sum(size for size,_ in FILES.values()),
            "pair_rms_difference":delta,"rows":rows,
            "source_pcm_sha256":fingerprint(x),"reference_pcm_sha256":[fingerprint(r) for r in refs],
            "repeat_encoder_max_abs_error":repeat_delta,
            "synthetic_embedding_sha256":[fingerprint(e[0]) for e in embeddings],
            "raw_conversion_sha256":[fingerprint(y) for y in ys],
            "same_host_reproducibility":reproducibility,"environment":environment(),
            "note":"Real INT8 graph execution on CI CPU with synthetic Russian speech. Not perceptual voice similarity, Russian WER, phone latency or sustained realtime readiness. No model weights included in artifacts."}
    (a.output/"report.json").write_text(json.dumps(report,indent=2,allow_nan=False),encoding="utf-8")
    print("MEANVC2 REAL ONNX "+json.dumps(report,allow_nan=False),flush=True)
    if not all(item["allclose"] for item in reproducibility.values()):
        raise RuntimeError("MeanVC2 same-host independent session reproducibility failed; see report.json")
if __name__=="__main__":main()
