"""Matched A/B diagnostics on real DSP, no claim of subjective quality."""
import argparse
import array
import json
import math
import pathlib
import subprocess
import sys
import tempfile
from speech_eval import RATE,FRAME,read_wav,write_wav,sisdr

def percentile(values,q):
    if not values:return 0
    data=sorted(values)
    return data[min(len(data)-1,math.ceil(len(data)*q)-1)]

def metrics(samples):
    if not samples or not any(samples):raise ValueError("silent result")
    peak=max(abs(x) for x in samples)
    if peak>32114:raise ValueError("PCM exceeded bound")
    # Adjacent PCM discontinuities at block boundaries, compared with
    # ordinary adjacent samples. Speech transients may also cause jumps.
    boundary=[abs(samples[i]-samples[i-1]) for i in range(FRAME,len(samples),FRAME)]
    inner=[abs(samples[i]-samples[i-1]) for i in range(1,len(samples)) if i%FRAME]
    # Per-block RMS drops around parameter changes are diagnostic only.
    rms=[math.sqrt(sum(x*x for x in samples[i:i+FRAME])/FRAME) for i in range(0,len(samples)-FRAME+1,FRAME)]
    return {"peak_pcm16":peak,"rms_dbfs":round(20*math.log10(max(1,math.sqrt(sum(x*x for x in samples)/len(samples)))/32768),3),
            "boundary_jump_p95":percentile(boundary,.95),"boundary_jump_max":max(boundary,default=0),
            "inner_jump_p95":percentile(inner,.95),
            "low_energy_blocks":sum(x<10 for x in rms),"samples":len(samples)}

def render(exe,source,out):
    delay=int(subprocess.check_output([exe,str(source),str(out)],text=True).strip())
    a=array.array("h");a.frombytes(out.read_bytes())
    if sys.byteorder!="little":a.byteswap()
    return delay,a

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("abrupt");parser.add_argument("smooth");parser.add_argument("speech");parser.add_argument("output")
    args=parser.parse_args();out=pathlib.Path(args.output);out.mkdir(parents=True,exist_ok=True)
    speech=read_wav(args.speech)
    if not FRAME<=len(speech)<=RATE*60:raise ValueError("invalid speech length")
    fixtures={"russian_speech":array.array("h",(round(x*.55) for x in speech)),
              "harmonic_tone":array.array("h",(round(7000*math.sin(2*math.pi*193*i/RATE)+2200*math.sin(2*math.pi*386*i/RATE)) for i in range(RATE*6)))}
    report={"note":"Synthetic Russian speech and harmonic tone. Switch every 300 ms, identical source/seed/effects. Adjacent jumps and RMS are diagnostic, not listening or intelligibility scores.","fixtures":{}}
    with tempfile.TemporaryDirectory() as d:
        src=pathlib.Path(d)/"input.pcm";dst=pathlib.Path(d)/"output.pcm"
        for name,signal in fixtures.items():
            n=len(signal);padded=array.array("h",signal)
            padded.extend([0]*(RATE//2));padded.extend([0]*((-len(padded))%FRAME))
            if sys.byteorder!="little":padded.byteswap()
            src.write_bytes(padded.tobytes());write_wav(out/(name+"_source.wav"),signal)
            rows={};audio={}
            for label,exe in (("abrupt",args.abrupt),("smooth",args.smooth)):
                delay,a=render(exe,src,dst)
                if not 0<=delay<=RATE//2 or len(a)!=len(padded):raise ValueError("render shape")
                aligned=a[delay:delay+n]
                if len(aligned)!=n:raise ValueError("alignment")
                rows[label]=metrics(aligned);rows[label]["declared_delay_ms"]=delay*1000/RATE
                audio[label]=aligned;write_wav(out/(name+"_"+label+".wav"),aligned)
            if rows["abrupt"]["declared_delay_ms"]!=rows["smooth"]["declared_delay_ms"]:raise ValueError("latency regression")
            if audio["abrupt"]==audio["smooth"]:raise ValueError("automation variants unexpectedly identical")
            report["fixtures"][name]=rows
    (out/"automation.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print("AUTOMATION AB "+json.dumps(report,ensure_ascii=False))

if __name__=="__main__":main()
