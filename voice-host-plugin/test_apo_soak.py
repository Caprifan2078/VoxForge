"""Bounded offline long-stream checks through the real Equalizer APO Benchmark.

Use one continuous stream per format. Never open a microphone or archive
large temporary PCM. Each four-second cycle checks a stable voiced section,
a silent tail, channel isolation, and exact total frame count.
"""
import json
from pathlib import Path
import re
import subprocess
import wave
import numpy as np

def soak(root,exe,plugin,rate,channels,cycles=30):
    if not 1<=cycles<=60 or rate not in (44100,48000,96000) or channels not in (1,2):
        raise ValueError("Invalid bounded soak geometry")
    tag=f"soak-{rate}-{channels}"
    src=root/(tag+".wav")
    dst=root/(tag+"-processed.wav")
    t=np.arange(4*rate)/rate
    x=.18*np.sin(2*np.pi*190*t)+.06*np.sin(2*np.pi*380*t)
    x[rate*5//2:]=0
    x[:rate//100]*=np.linspace(0,1,rate//100)
    tail=rate*5//2
    x[tail-rate//100:tail]*=np.linspace(1,0,rate//100)
    y=x[:,None] if channels==1 else np.column_stack((x,np.zeros_like(x)))
    pcm=np.rint(y*32767).astype("<i2").tobytes()
    config=root/"config"/"config.txt"
    try:
        with wave.open(str(src),"wb") as w:
            w.setparams((channels,2,rate,cycles*4*rate,"NONE","not compressed"))
            for _ in range(cycles):w.writeframesraw(pcm)
        config.write_text('VSTPlugin: Library "'+str(plugin)+'"\n',encoding="ascii")
        proc=subprocess.run([str(exe),"--nopause","-v","--batchsize","480","-i",str(src),"-o",str(dst)],
            cwd=exe.parent,capture_output=True,timeout=120)
        log=(proc.stdout+proc.stderr).decode("utf-8",errors="replace")
        (root/(tag+".log")).write_text(log,encoding="utf-8")
        if proc.returncode or not dst.is_file():raise RuntimeError("Long stream host failed")
        levels=[];silences=[];leak=0.;peak=0.;freqs=[]
        with wave.open(str(dst),"rb") as w:
            assert (w.getframerate(),w.getnchannels(),w.getsampwidth(),w.getnframes())==(rate,channels,2,cycles*4*rate)
            for i in range(cycles):
                data=np.frombuffer(w.readframes(4*rate),dtype="<i2").reshape(-1,channels).astype(np.float64)/32768.
                assert len(data)==4*rate
                peak=max(peak,float(np.max(np.abs(data))))
                if channels==2:leak=max(leak,float(np.max(np.abs(data[:,1]))))
                steady=data[rate:2*rate,0]
                level=float(np.sqrt(np.mean(steady**2)))
                silent=float(np.sqrt(np.mean(data[rate*7//2:,0]**2)))
                freq=float(np.argmax(np.abs(np.fft.rfft(steady*np.hanning(rate)))[1:])+1)
                levels.append(level);silences.append(silent);freqs.append(freq)
                assert .005<level<.5 and abs(freq-143)<=3,(tag,i,level,freq)
                # The input has been silent for >1s, well past DSP/FIR tails.
                assert silent<.002,(tag,i,silent)
        assert peak<.99 and leak<.00015 and max(levels)/min(levels)<1.12,(tag,peak,leak,levels)
        timing=re.search(r"(\d+) samples processed in ([0-9.]+) seconds",log)
        result={"tag":tag,"duration_s":cycles*4,"frames":cycles*4*rate,
                "cycles":cycles,"min_voiced_rms":min(levels),"max_voiced_rms":max(levels),
                "max_silent_rms":max(silences),"max_right_leak":leak,
                "peak":peak,"frequency_min":min(freqs),"frequency_max":max(freqs)}
        if timing:
            result["processing_ms"]=float(timing.group(2))*1000
            result["cpu_one_core_percent"]=100*float(timing.group(2))/(cycles*4)
        print("APO_SOAK_PASS",json.dumps(result),flush=True)
        return result
    finally:
        # Only private QA files created by this routine; no large PCM uploads.
        for path in (src,dst):
            if path.exists():path.unlink()

def run_soaks(root,exe,plugins):
    results=[]
    for rate,channels in ((44100,2),(48000,1),(96000,2)):
        kind="Mono" if channels==1 else "Stereo"
        results.append(soak(root,exe,plugins/("VoxForge"+kind+"-vst2.dll"),rate,channels))
    (root/"soak.json").write_text(json.dumps(results,indent=2),encoding="utf-8")
