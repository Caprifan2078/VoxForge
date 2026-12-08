"""Offline interop with official Equalizer APO Benchmark, NOT system audio."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import wave
import numpy as np

def write_wav(path, rate, channels):
    t=np.arange(rate*3)/rate
    left=.18*np.sin(2*np.pi*190*t)+.06*np.sin(2*np.pi*380*t)
    left[:rate//4]=0
    left[-rate//4:]=0
    samples=left[:,None] if channels==1 else np.column_stack((left,np.zeros_like(left)))
    pcm=np.rint(samples*32767).astype("<i2")
    with wave.open(str(path),"wb") as w:
        w.setparams((channels,2,rate,len(pcm),"NONE","not compressed"))
        w.writeframes(pcm.tobytes())
    return pcm

def read_wav(path, rate, channels, frames):
    with wave.open(str(path),"rb") as w:
        if (w.getframerate(),w.getnchannels(),w.getsampwidth(),w.getnframes())!=(rate,channels,2,frames):
            raise ValueError("Unexpected output WAV format")
        return np.frombuffer(w.readframes(frames),dtype="<i2").reshape(-1,channels).astype(np.float64)/32768.

def rms(x):
    return float(np.sqrt(np.mean(x*x)))

def peak_freq(x,rate):
    spectrum=np.abs(np.fft.rfft(x*np.hanning(len(x))))
    return float(np.argmax(spectrum[1:])+1)*rate/len(x)

def run_case(root,exe,plugin,rate,channels,tag,params,guid=None):
    src=root/(tag+"-input.wav")
    dst=root/(tag+"-output.wav")
    pcm=write_wav(src,rate,channels)
    conf=root/"config"/"config.txt"
    conf.write_text(params+"\n",encoding="ascii")
    cmd=[str(exe), "--nopause","-v","--batchsize","480","-i",str(src),"-o",str(dst)]
    if guid is not None:cmd.extend(["--guid",guid])
    result=subprocess.run(cmd,cwd=exe.parent,capture_output=True,timeout=60)
    log=(result.stdout+result.stderr).decode("utf-8",errors="replace")
    (root/(tag+".log")).write_text(log,encoding="utf-8")
    print(tag,"exit",result.returncode,log[-1500:])
    if result.returncode or not dst.is_file():
        raise ValueError("Benchmark execution failed")
    out=read_wav(dst,rate,channels,len(pcm))
    reference=pcm.astype(np.float64)/32768.
    middle=out[rate:2*rate,0]
    metrics={"tag":tag,"rms":rms(middle),"peak":float(np.max(np.abs(out))),
             "dominant_hz":peak_freq(middle,rate),
             "difference_rms":rms(out-reference),
             "right_peak":float(np.max(np.abs(out[:,1]))) if channels==2 else 0}
    print(json.dumps(metrics))
    return metrics

def main():
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path);p.add_argument("exe",type=Path);p.add_argument("plugins",type=Path)
    a=p.parse_args()
    root,exe,plugins=[x.resolve(strict=True) for x in (a.root,a.exe,a.plugins)]
    if os.name!="nt" or os.getenv("GITHUB_ACTIONS")!="true":
        raise RuntimeError("Only disposable Windows CI")
    results=[]
    baseline=run_case(root,exe,None,48000,1,"baseline","# No filters")
    assert baseline["difference_rms"]<.00015 and abs(baseline["dominant_hz"]-190)<2,baseline
    results.append(baseline)
    for channels,kind in ((1,"Mono"),(2,"Stereo")):
        dll=plugins/("VoxForge"+kind+"-vst2.dll")
        if not dll.is_file():raise ValueError("Plugin missing")
        # Absolute library paths; parameters are normalized per host ABI.
        command='VSTPlugin: Library "'+str(dll)+'"'
        lower=run_case(root,exe,dll,48000,channels,kind+"-bass",command)
        upper=run_case(root,exe,dll,48000,channels,kind+"-high",command+" Pitch 0.75")
        muted=run_case(root,exe,dll,44100,channels,kind+"-unsupported",command)
        for row in (lower,upper):
            assert .005<row["rms"]<.5 and row["peak"]<.99 and row["difference_rms"]>.015,row
            assert row["right_peak"]<.00015,row
        assert lower["dominant_hz"]<185 and upper["dominant_hz"]>200,(lower,upper)
        assert muted["peak"]<.00015,muted
        results.extend((lower,upper,muted))
    # Reproduce the setup helper's exact condition and relative plugin path.
    # Benchmark is a playback/post-mix stage, so the real capture guard must
    # never affect it even with the correct GUID. A test-only post-mix guard
    # establishes that the matching expression and normalized parameters work.
    guid="{12345678-abcd-4321-abcd-1234567890ab}"
    wrong="{22345678-abcd-4321-abcd-1234567890ab}"
    def scoped(stage):
        return ('# VoxForge Voice Preview - capture only\n'
                'If: stage == "'+stage+'" and tolower(deviceGuid) == "'+guid+'"\n'
                '  VSTPlugin: Library "VoxForgeMono-vst2.dll" Pitch 0.29166667 Formant 0.25 Gain 0.65 Effect 0\n'
                'EndIf:\n')
    capture=run_case(root,exe,None,48000,1,"guard-capture-on-playback",scoped("capture"),guid.upper())
    mismatch=run_case(root,exe,None,48000,1,"guard-other-device",scoped("post-mix"),wrong)
    match=run_case(root,exe,None,48000,1,"guard-matching-test-device",scoped("post-mix"),guid.upper())
    assert capture["difference_rms"]<.00015 and mismatch["difference_rms"]<.00015,(capture,mismatch)
    assert match["difference_rms"]>.015 and abs(match["dominant_hz"]-143)<2,match
    results.extend((capture,mismatch,match))
    print("EQUALIZER_APO_SCOPE_GUARD_PASS (capture excluded from playback; exact GUID match)")
    (root/"interop.json").write_text(json.dumps(results,indent=2),encoding="utf-8")
    print("EQUALIZER_APO_OFFLINE_INTEROP_PASS")

if __name__=="__main__":main()
