"""Experimental offline MeanVC2 batch conversion, separate from the production app.
Requires pinned trusted host code and local verified models; never downloads or records.
Only use reference voices you have permission to use."""
import argparse,json,os,sys,tempfile,time
from pathlib import Path
import math
from speech_conditioning import condition_speech
from meanvc2_onnx_smoke import verify,encode,render,read_wav,write_wav,peak_safe,RATE,environment,host_quality

def batch(models,host,reference,sources,output,consent=False,threads=2,steps=3,*,prepare_speech=False):
    if type(prepare_speech)!=bool:raise ValueError("Invalid speech preparation flag")
    if consent is not True:raise ValueError("Reference voice permission required")
    if type(threads)!=int or not 1<=threads<=4 or type(steps)!=int or not 1<=steps<=3:raise ValueError("Invalid compute profile")
    if not 1<=len(sources)<=16:raise ValueError("Choose 1–16 WAV recordings")
    output=Path(output).resolve(strict=True)
    if not output.is_dir():raise ValueError("Output directory required")
    sources=[Path(p).resolve(strict=True) for p in sources]
    if len(set(sources))!=len(sources):raise ValueError("Duplicate input")
    suffix="-meanvc2-level.wav" if prepare_speech else "-meanvc2.wav"
    dest=[output/(p.stem+suffix) for p in sources]
    if len({str(p).casefold() for p in dest})!=len(dest) or any(p.exists() or p.is_symlink() for p in dest):raise ValueError("Output exists or names collide")
    host=Path(host).resolve(strict=True)
    if not (host/"onnx_stream.py").is_file():raise ValueError("Trusted pinned upstream host required")
    models=Path(models).resolve(strict=True);verify(models)
    reference=Path(reference).resolve(strict=True)
    ref=read_wav(reference,20)
    # Validate all inputs before expensive model initialization. Keep a bounded batch.
    audio=[read_wav(p,30) for p in sources]
    sys.path.insert(0,str(host))
    try:
        from onnx_stream import OnnxStreamingVC
    finally:
        sys.path.remove(str(host))
    host_environment=environment();quality=host_quality(host_environment)
    print(quality["warning"],file=sys.stderr)
    start=time.perf_counter();speaker_load,embeddings=encode(models,[ref])
    vc=OnnxStreamingVC(models,suffix={g:".int8" for g in ("asr","dit","vocos")},threads=threads,steps=steps)
    vc.set_target(embeddings[0][0]);prepared=time.perf_counter()-start
    # Encoder is no longer needed. Only in-memory conditioning survives until exit.
    rows=[];published=[]
    try:
        with tempfile.TemporaryDirectory(prefix=".vox-meanvc2-",dir=output) as d:
            tmp=Path(d)
            for i,(p,x) in enumerate(zip(sources,audio)):
                start_input=time.perf_counter()
                prepared_x,input_gain=condition_speech(x,RATE) if prepare_speech else (x,1.)
                input_seconds=time.perf_counter()-start_input
                y,metrics=render(vc,prepared_x)
                metrics.update(input_gain_db=20*math.log10(input_gain),input_preparation_seconds=input_seconds)
                y,gain=peak_safe(y);path=tmp/f"{i}.wav";write_wav(path,y)
                metrics.update(input=p.name,output=dest[i].name,peak_gain=gain)
                rows.append(metrics)
            # Exclusive publish, never overwrite a user file, even on a race.
            for i,p in enumerate(dest):
                os.link(tmp/f"{i}.wav",p);published.append(p)
    except Exception:
        # Keep already published valid outputs rather than deleting a path
        # that could have been replaced by another process.
        raise RuntimeError(f"Batch failed; {len(published)} valid outputs published") from sys.exc_info()[1]
    return {"engine":"MeanVC2 INT8","reference_encodes":1,"target_preparations":1,
            "preparation_seconds":prepared,"speaker_load_seconds":speaker_load,
            "steps":steps,"threads":threads,"prepare_speech":prepare_speech,"host_quality":quality,
            "environment":host_environment,"files":rows,"note":"Offline experimental conversion. No LIVE or identity-quality claim."}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ("models","host","reference","output"):p.add_argument("--"+key,type=Path,required=True)
    p.add_argument("--sources",type=Path,nargs="+",required=True)
    p.add_argument("--consent",action="store_true")
    p.add_argument("--prepare-speech",action="store_true",help="Experimental bounded input gain; no dry mix")
    p.add_argument("--threads",type=int,default=2);p.add_argument("--steps",type=int,default=3)
    print(json.dumps(batch(**vars(p.parse_args())),ensure_ascii=False,allow_nan=False))
if __name__=="__main__":main()
