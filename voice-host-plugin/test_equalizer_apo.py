"""Offline interop with official Equalizer APO Benchmark, NOT system audio."""
import argparse
import hashlib
import json
import math
import re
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

def read_pcm(path):
    with wave.open(str(path),'rb') as w:
        return w.readframes(w.getnframes())

def rms(x):
    return float(np.sqrt(np.mean(x*x)))

def peak_freq(x,rate):
    spectrum=np.abs(np.fft.rfft(x*np.hanning(len(x))))
    return float(np.argmax(spectrum[1:])+1)*rate/len(x)

def write_speech(path, speech, rate, channels):
    # Existing CI-generated Russian eSpeak speech. No personal recordings.
    if rate!=48000 or channels!=1:raise ValueError("Speech fixture format")
    with wave.open(str(speech),"rb") as w:
        n,sr=w.getnframes(),w.getframerate()
        if w.getnchannels()!=1 or w.getsampwidth()!=2 or not 8000<=sr<=48000 or not sr<=n<=30*sr:
            raise ValueError("Invalid bounded speech fixture")
        x=np.frombuffer(w.readframes(n),dtype="<i2").astype(np.float64)/32768.
    # Only for the QA fixture, not a new DSP/resampling implementation.
    length=int(round(len(x)*rate/sr))
    y=np.interp(np.arange(length)*sr/rate,np.arange(len(x)),x)
    y=np.concatenate((np.zeros(rate//4),y,np.zeros(rate//2)))
    peak=float(np.max(np.abs(y)))
    if not .001<peak<=1:raise ValueError("Silent or invalid speech")
    y=y*.6/peak
    pcm=np.rint(y*32767).astype("<i2").reshape(-1,1)
    with wave.open(str(path),"wb") as w:
        w.setparams((1,2,rate,len(pcm),"NONE","not compressed"))
        w.writeframes(pcm.tobytes())
    return pcm

def run_case(root,exe,plugin,rate,channels,tag,params,guid=None,speech=None):
    src=root/(tag+"-input.wav")
    dst=root/(tag+"-output.wav")
    if speech is None:
        pcm=write_wav(src,rate,channels)
    else:
        pcm=write_speech(src,speech,rate,channels)
    conf=root/"config"/"config.txt"
    # Preserve exact LF/CRLF bytes. Windows text-mode translation would
    # turn an existing CRLF into CRCRLF and break Include/channel parsing.
    raw=params.encode("ascii")
    if not raw.endswith(b"\n"):raw+=b"\n"
    if b"\r\r\n" in raw:raise ValueError("Invalid doubled CR in fixture")
    conf.write_bytes(raw)
    cmd=[str(exe), "--nopause","-v","--batchsize","480","-i",str(src),"-o",str(dst)]
    if guid is not None:cmd.extend(["--guid",guid])
    result=subprocess.run(cmd,cwd=exe.parent,capture_output=True,timeout=60)
    log=(result.stdout+result.stderr).decode("utf-8",errors="replace")
    (root/(tag+".log")).write_text(log,encoding="utf-8")
    print(tag,"exit",result.returncode,log[-1500:])
    if tag.startswith("link-") and ("Error while reading configuration file" in log or "Invalid channel position" in log):
        raise ValueError("Managed configuration parse failed: "+tag)
    if result.returncode or not dst.is_file():
        raise ValueError("Benchmark execution failed")
    out=read_wav(dst,rate,channels,len(pcm))
    reference=pcm.astype(np.float64)/32768.
    middle=out[rate:2*rate,0]
    metrics={"tag":tag,"rms":rms(middle),"peak":float(np.max(np.abs(out))),
             "dominant_hz":peak_freq(middle,rate),
             "difference_rms":rms(out-reference),
             "right_peak":float(np.max(np.abs(out[:,1]))) if channels==2 else 0}
    timing=re.search(r"(\d+) samples processed in ([0-9.]+) seconds",log)
    if timing:
        metrics["processing_ms"]=float(timing.group(2))*1000
        metrics["cpu_one_core_percent"]=100*float(timing.group(2))*rate/len(pcm)
    print(json.dumps(metrics))
    return metrics

def main():
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path);p.add_argument("exe",type=Path);p.add_argument("plugins",type=Path)
    p.add_argument("--speech",type=Path,required=True)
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
        muted=run_case(root,exe,dll,22050,channels,kind+"-unsupported",command)
        for row in (lower,upper):
            assert .005<row["rms"]<.5 and row["peak"]<.99 and row["difference_rms"]>.015,row
            assert row["right_peak"]<.00015,row
        assert lower["dominant_hz"]<185 and upper["dominant_hz"]>200,(lower,upper)
        assert muted["peak"]<.00015,muted
        results.extend((lower,upper,muted))
        for rate in (16000,24000,32000,44100,88200,96000):
            lo=run_case(root,exe,dll,rate,channels,f"{kind}-{rate}-bass",command)
            hi=run_case(root,exe,dll,rate,channels,f"{kind}-{rate}-high",command+" Pitch 0.75")
            for row in (lo,hi):
                assert .005<row["rms"]<.5 and row["peak"]<.99 and row["difference_rms"]>.015,row
                assert row["right_peak"]<.00015,row
            assert abs(lo["dominant_hz"]-lower["dominant_hz"])<=3,(rate,lo)
            assert abs(hi["dominant_hz"]-upper["dominant_hz"])<=3,(rate,hi)
            results.extend((lo,hi))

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
    # Exercise exact managed root syntax with a genuine Include. The
    # playback benchmark must ignore capture-only active and disabled
    # fragments. Only the test-only post-mix positive may change pitch.
    config=root/"config"
    fragment=config/"voxforge-mic.txt"
    original="# Existing user's preamp\nPreamp: -3 dB\nInclude: example.txt"
    (config/"example.txt").write_text("# Existing example\nPreamp: -1 dB\n",encoding="ascii")
    suffix="\r\n# BEGIN VOXFORGE MANAGED LINK\r\nDevice: all\r\nChannel: all\r\nInclude: voxforge-mic.txt\r\n# END VOXFORGE MANAGED LINK\r\n"
    # Keep these tests aligned with the controller's actual managed suffix.
    plain=run_case(root,exe,None,48000,1,"link-original",original,guid.upper())
    fragment.write_text(scoped("capture"),encoding="ascii")
    linked=run_case(root,exe,None,48000,1,"link-capture-excluded",original+suffix,guid.upper())
    fragment.write_text("# VoxForge Voice Preview - capture only\n"+"\n".join("# "+line for line in scoped("capture").splitlines()[1:])+"\n",encoding="ascii")
    disabled=run_case(root,exe,None,48000,1,"link-disabled",original+suffix,guid.upper())
    fragment.write_text(scoped("post-mix"),encoding="ascii")
    other=run_case(root,exe,None,48000,1,"link-wrong-guid",original+suffix,wrong)
    match_link=run_case(root,exe,None,48000,1,"link-test-positive",original+suffix,guid.upper())
    def bytes_of(tag):
        return (root/(tag+"-output.wav")).read_bytes()
    base=bytes_of("link-original")
    for tag in ("link-capture-excluded","link-disabled","link-wrong-guid"):
        assert bytes_of(tag)==base,tag
    assert abs(match_link["dominant_hz"]-143)<=2 and match_link["rms"]>.005,match_link
    assert bytes_of("link-test-positive")!=base
    results.extend((plain,linked,disabled,other,match_link))
    print("APO_MANAGED_LINK_PASS: original filters retained; disabled/playback/wrong GUID byte-identical")
    speech=a.speech.resolve(strict=True)
    dll=plugins/"VoxForgeMono-vst2.dll"
    command='VSTPlugin: Library "'+str(dll)+'"'
    speech_bass=run_case(root,exe,dll,48000,1,"russian-speech-bass",command,speech=speech)
    speech_high=run_case(root,exe,dll,48000,1,"russian-speech-high",command+" Pitch 0.75 Formant 0.25 Gain 0.65",speech=speech)
    for row in (speech_bass,speech_high):
        # Whole-wave checks avoid assuming speech is voiced in any one second.
        assert .015<row["peak"]<.99 and row["difference_rms"]>.005,row
    with wave.open(str(root/"russian-speech-bass-output.wav"),"rb") as a_w, wave.open(str(root/"russian-speech-high-output.wav"),"rb") as b_w:
        assert a_w.getnframes()==b_w.getnframes()
        ba=np.frombuffer(a_w.readframes(a_w.getnframes()),dtype="<i2").astype(np.float64)
        hi=np.frombuffer(b_w.readframes(b_w.getnframes()),dtype="<i2").astype(np.float64)
        assert rms((ba-hi)/32768.)>.005
    results.extend((speech_bass,speech_high))
    print("EQUALIZER_APO_RUSSIAN_SPEECH_PASS (synthetic eSpeak speech; listening quality not rated)")
    # All actual existing DSP effects exposed by the new controller.
    # Measure real speech outputs, not just acceptance of a parameter.
    base=np.frombuffer(read_pcm(root/"russian-speech-bass-output.wav"),dtype="<i2").astype(np.float64)/32768.
    for effect in range(1,13):
        tag=f"speech-effect-{effect:02d}"
        value=f"{effect/12:.8f}".rstrip("0").rstrip(".")
        row=run_case(root,exe,dll,48000,1,tag,command+" Effect "+value,speech=speech)
        actual=np.frombuffer(read_pcm(root/(tag+"-output.wav")),dtype="<i2").astype(np.float64)/32768.
        assert len(actual)==len(base)
        row["effect_difference_rms"]=rms(actual-base)
        assert .005<row["peak"]<.99 and row["effect_difference_rms"]>.002,row
        results.append(row)
    print("APO_EFFECTS_PASS: 12 additional effects on identical Russian speech")
    (root/"interop.json").write_text(json.dumps(results,indent=2),encoding="utf-8")
    print("EQUALIZER_APO_OFFLINE_INTEROP_PASS")
    from test_apo_soak import run_soaks
    run_soaks(root,exe,plugins)

if __name__=="__main__":main()
