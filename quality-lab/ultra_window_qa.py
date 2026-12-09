"""Isolated Ultra window study. No production source changes or device capture."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time

ANCHOR = "stretch.configure(1,768,192,true);"
SEED_ANCHOR = "dsp(static_cast<voxlab::Mode>(mode))"
WINDOWS = {"ultra16":768, "ultra24":1152, "ultra32":1536}
HOP = 192
SEED = 1337


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError("Unexpected DSP source anchor: "+old)
    return source.replace(old,new,1)


def window_source(source, window):
    if window not in WINDOWS.values():
        raise ValueError("Unregistered window")
    return replace_once(source, ANCHOR, f"stretch.configure(1,{window},{HOP},true);")


def build_libraries(root, build, libs):
    """Build the same checked-out source with only the test window and seed changed."""
    processor=root/"android-lab/native/processor.cpp"
    api=root/"android-lab/native/desktop_api.cpp"
    original=processor.read_bytes()
    original_api=api.read_bytes()
    libs.mkdir(parents=True,exist_ok=False)
    result={}
    try:
        api.write_text(replace_once(original_api.decode("utf-8"), SEED_ANCHOR,
                      f"dsp(static_cast<voxlab::Mode>(mode),{SEED})"),encoding="utf-8")
        subprocess.run(["cmake","-S",str(processor.parent),"-B",str(build),"-DCMAKE_BUILD_TYPE=Release"],check=True)
        for label,window in WINDOWS.items():
            processor.write_text(window_source(original.decode("utf-8"),window),encoding="utf-8")
            subprocess.run(["cmake","--build",str(build),"--target","voxdesktop","--parallel","2"],check=True)
            out=libs/(label+".so")
            shutil.copyfile(build/"voxdesktop.so",out)
            result[label]=out
    finally:
        processor.write_bytes(original)
        api.write_bytes(original_api)
    return result


def main():
    import numpy as np
    import wave
    root=Path(__file__).resolve().parents[1]
    sys.path.insert(0,str(root/"desktop-lab"))
    from features import load_clip,RATE
    from live import render_clip
    from native import Engine
    from voice_quality_pitch import pitch
    p=argparse.ArgumentParser()
    p.add_argument("--speech",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--build",type=Path,required=True)
    p.add_argument("--libs",type=Path,required=True)
    a=p.parse_args()
    a.output.mkdir(parents=True,exist_ok=False)
    libs=build_libraries(root,a.build,a.libs)
    choices={"fast":(libs["ultra16"],4),**{k:(v,12) for k,v in libs.items()}}
    report={"scope":"Seeded isolated native pitch/latency experiment on synthetic signals; not speech WER, MOS or device latency",
            "source_commit":subprocess.check_output(["git","rev-parse","HEAD"],cwd=root,text=True).strip(),
            "seed":SEED,"windows_samples":WINDOWS,"hop_samples":HOP,"choices":{},"rows":[]}
    for label,(lib,mode) in choices.items():
        with Engine(lib,mode) as eng:
            delay=eng.delay_ms
        report["choices"][label]={"delay_ms":delay,"sha256":hashlib.sha256(lib.read_bytes()).hexdigest()}
    sources={}
    for filename in ("test-voice.wav","test-voice-female.wav"):
        sources[Path(filename).stem]=load_clip(a.speech/filename)
    # A harmonic-rich periodic source reveals octave errors, unlike a lone 440 Hz sine.
    t=np.arange(RATE*2)/RATE
    for hz in (80,120,160,220):
        x=sum(np.sin(2*np.pi*hz*k*t)/k for k in range(1,7))
        x=x/np.max(np.abs(x))*.32
        fade=np.minimum(1,np.minimum(t/.04,(2-t)/.04))
        sources[f"harmonic-{hz}"]=np.rint(x*fade*32767).astype("<i2").tobytes()
    for name,pcm in sources.items():
        ts,base=pitch(pcm);v=base>0
        if not v.any():raise ValueError("No reference pitch: "+name)
        for shift in (-5,10):
            formant=2.5 if shift>0 else -2.5
            for label,(lib,mode) in choices.items():
                started=time.perf_counter()
                out=render_clip(lib,pcm,("QA",mode,shift,formant,0,0),gain=.5)
                elapsed=time.perf_counter()-started
                if len(out)!=len(pcm):raise ValueError("Duration drift")
                x=np.frombuffer(out,dtype="<i2").astype(np.float64)
                if not 1<=np.sqrt(np.mean(x*x))<=np.max(np.abs(x))<=16384:
                    raise ValueError("Silent/clipped render")
                times,f=pitch(out)
                if times.shape!=ts.shape or not np.allclose(times,ts,rtol=0,atol=1e-8):
                    raise ValueError("Pitch alignment")
                common=v&(f>0)
                errs=np.abs(1200*np.log2(f[common]/(base[common]*2**(shift/12))))
                report["rows"].append({"source":name,"shift":shift,"variant":label,
                    "coverage":float(common.sum()/v.sum()),
                    "median_abs_cents":float(np.median(errs)) if common.any() else None,
                    "gross_fraction":float(np.mean(errs>300)) if common.any() else None,
                    "offline_rtf":elapsed/(len(pcm)/2/RATE)})
                if name.startswith("test-voice"):
                    with wave.open(str(a.output/f"{name}-{shift}-{label}.wav"),"wb") as w:
                        w.setparams((1,2,RATE,0,"NONE",""));w.writeframes(out)
    expected={(name,shift,label) for name in sources for shift in (-5,10) for label in choices}
    actual=[(r["source"],r["shift"],r["variant"]) for r in report["rows"]]
    if len(actual)!=len(expected) or set(actual)!=expected:raise ValueError("Incomplete matrix")
    report["summary"]=[]
    for label in choices:
        rows=[r for r in report["rows"] if r["variant"]==label]
        valid=[r for r in rows if r["median_abs_cents"] is not None]
        good=sum(r["median_abs_cents"] is not None and r["median_abs_cents"]<=100 and r["coverage"]>=.7 for r in rows)
        report["summary"].append({"variant":label,"delay_ms":report["choices"][label]["delay_ms"],
            "cases":len(rows),"good_pitch_cases":good,"median_case_error_cents":float(np.median([r["median_abs_cents"] for r in valid])) if valid else None,
            "worst_coverage":min(r["coverage"] for r in rows),"p95_offline_rtf":float(np.percentile([r["offline_rtf"] for r in rows],95))})
    (a.output/"report.json").write_text(json.dumps(report,indent=2,allow_nan=False),encoding="utf-8")
    print("ULTRA_WINDOW_QA",json.dumps(report["summary"],allow_nan=False),flush=True)


if __name__=="__main__":
    main()
