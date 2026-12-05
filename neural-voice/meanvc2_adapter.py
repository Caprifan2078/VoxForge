"""Optional MeanVC2 offline adapter. Use a trusted, manually installed upstream environment.
No downloads, microphone, shell commands or automatic activation by VoxForge.
"""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import wave
import json

def wav_info(path):
    path=Path(path)
    if not path.is_file() or path.stat().st_size>32*1024*1024:raise ValueError("Expected bounded WAV file")
    with wave.open(str(path),"rb") as w:
        sr,n,ch=w.getframerate(),w.getnframes(),w.getnchannels()
        if w.getsampwidth()!=2 or ch!=1 or not 8000<=sr<=96000 or not sr<=n<=120*sr:
            raise ValueError("Expected mono PCM16 WAV, 1–120 seconds")
        data=w.readframes(n)
        if len(data)!=2*n or not any(data):raise ValueError("Silent or truncated WAV")
    return n/sr

def convert(root,python,source,reference,output,model="120ms",steps=3,timeout=300,consent=False):
    if consent is not True:raise ValueError("Explicit reference voice permission required")
    if model not in ("40ms","120ms") or type(steps)!=int or not 1<=steps<=3:raise ValueError("Invalid MeanVC2 profile")
    if type(timeout)!=int or not 1<=timeout<=1800:raise ValueError("Invalid timeout")
    root=Path(root).resolve(strict=True);python=Path(python).resolve(strict=True)
    entry=root/"src"/"infer"/"infer_e2e.py"
    if not entry.is_file() or not python.is_file():raise ValueError("Trusted installed MeanVC2 checkout and Python executable required")
    source=Path(source).resolve(strict=True);reference=Path(reference).resolve(strict=True)
    output=Path(output).absolute()
    if output.suffix.lower()!=".wav" or output.exists() or output.is_symlink():raise ValueError("Choose a new WAV output")
    if not output.parent.is_dir():raise ValueError("Output directory missing")
    duration=wav_info(source);ref_duration=wav_info(reference)
    if not 1<=ref_duration<=20:raise ValueError("Reference must be 1–20 seconds")
    env=os.environ.copy()
    env.update(HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1",HF_DATASETS_OFFLINE="1")
    # These flags are best-effort offline hints, not an OS network sandbox.
    started=time.perf_counter()
    with tempfile.TemporaryDirectory(prefix=".vox-meanvc2-",dir=output.parent) as tmp:
        result=Path(tmp)/"converted.wav"
        argv=[str(python),str(entry),"--model",model,"--source-wav",str(source),"--target-wav",str(reference),"--output-wav",str(result),"--steps",str(steps)]
        subprocess.run(argv,cwd=root,env=env,check=True,timeout=timeout,stdin=subprocess.DEVNULL,shell=False)
        actual=wav_info(result)
        if abs(actual-duration)>max(.1,.05*duration):raise ValueError("Unexpected output duration")
        # Hard-link publishes exclusively: never replace an existing user file.
        os.link(result,output)
    elapsed=time.perf_counter()-started
    return {"engine":"MeanVC2","model":model,"steps":steps,"source_seconds":duration,"output_seconds":actual,"wall_seconds":elapsed,"wall_rtf":elapsed/duration,"note":"Includes Python/model startup; not realtime latency."}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ("root","python","source","reference","output"):p.add_argument("--"+key,required=True)
    p.add_argument("--model",choices=("40ms","120ms"),default="120ms")
    p.add_argument("--steps",type=int,choices=(1,2,3),default=3)
    p.add_argument("--timeout",type=int,default=300)
    p.add_argument("--consent",action="store_true",help="I have permission to use this reference voice")
    a=p.parse_args()
    print(json.dumps(convert(**vars(a)),ensure_ascii=False))
if __name__=="__main__":main()
