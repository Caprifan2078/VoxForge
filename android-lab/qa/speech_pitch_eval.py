"""Independent Praat pitch diagnostics for paired synthetic speech.
Not a formant-preservation, speaker identity, intelligibility or listening test."""
import argparse
import array
import json
import pathlib
import subprocess
import sys
import tempfile
import numpy as np
import parselmouth
from speech_eval import RATE,FRAME,read_wav,write_wav

MODES={4:"fixed",6:"adaptive",8:"tracked",2:"studio"}

def contour(samples,floor=55):
    snd=parselmouth.Sound(np.asarray(samples,dtype=np.float64)/32768,sampling_frequency=RATE)
    pitch=snd.to_pitch(time_step=.01,pitch_floor=floor,pitch_ceiling=700)
    return pitch.xs(),pitch.selected_array["frequency"]

def sample_contour(samples,floor,times):
    # Nearest pitch frame, not interpolation across unvoiced intervals.
    t,y=contour(samples,floor)
    pos=np.searchsorted(t,times)
    hi=np.clip(pos,0,len(t)-1);lo=np.clip(pos-1,0,len(t)-1)
    closest=np.where(np.abs(t[lo]-times)<=np.abs(t[hi]-times),lo,hi)
    return np.where(np.abs(t[closest]-times)<=.0051,y[closest],0.)

def floor_control():
    t=np.arange(RATE*2)/RATE
    samples=np.rint(10000*np.sin(2*np.pi*42*t)).astype(np.int16)
    out={}
    for floor in (55,35):
        _,f0=contour(samples,floor)
        voiced=f0[f0>0]
        out[str(floor)]={"median_hz":float(np.median(voiced)) if len(voiced) else None,"voiced_fraction":float(len(voiced)/len(f0))}
    if out["35"]["median_hz"] is None or abs(out["35"]["median_hz"]-42)>1:raise ValueError("35 Hz estimator control failed")
    return out

def summarize(errors):
    if not len(errors):return {"median_abs_cents":None,"p90_abs_cents":None,"gross_error_fraction":None}
    a=np.abs(errors)
    return {"median_abs_cents":round(float(np.median(a)),2),"p90_abs_cents":round(float(np.percentile(a,90)),2),
            "gross_error_fraction":round(float(np.mean(a>600)),4)}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("renderer");parser.add_argument("output");parser.add_argument("speech",nargs="+")
    a=parser.parse_args()
    if not 1<=len(a.speech)<=8:raise ValueError("1–8 source recordings required")
    root=pathlib.Path(a.output);root.mkdir(parents=True,exist_ok=True)
    report={"note":"Independent Praat pitch estimator; synthetic Russian speech. Paired source-voiced frames; common mask across all modes, plus coverage per mode. F0 accuracy is not formant quality or identity. 35 Hz diagnostic uses nearest-frame alignment; it may introduce octave errors.","floor_control":floor_control(),"rows":[],"low_floor_rows":[]}
    with tempfile.TemporaryDirectory() as tmp:
        src=pathlib.Path(tmp)/"source.pcm";dst=pathlib.Path(tmp)/"result.pcm"
        for index,path in enumerate(a.speech):
            signal=read_wav(path)
            if not RATE<=len(signal)<=RATE*60:raise ValueError("speech duration outside 1–60 seconds")
            signal=array.array("h",(round(v*.55) for v in signal))
            n=len(signal);times,base=contour(signal)
            mask=(base>0)&(times>.1)&(times<n/RATE-.1)
            low_base=sample_contour(signal,35,times)
            if int(mask.sum())<30:raise ValueError("too few baseline voiced frames")
            padded=array.array("h",signal);padded.extend([0]*(RATE//2));padded.extend([0]*((-len(padded))%FRAME))
            if sys.byteorder!="little":padded.byteswap()
            src.write_bytes(padded.tobytes());write_wav(root/f"source_{index}.wav",signal)
            for shift in (-5,5):
                outputs={};low_outputs={};delays={}
                for mode,name in MODES.items():
                    delay=int(subprocess.check_output([a.renderer,str(mode),str(shift),"0","0",str(src),str(dst)],text=True).strip())
                    data=array.array("h");data.frombytes(dst.read_bytes())
                    if sys.byteorder!="little":data.byteswap()
                    aligned=data[delay:delay+n]
                    if not 0<=delay<=RATE//2 or len(data)!=len(padded) or len(aligned)!=n or not any(aligned):raise ValueError("invalid aligned render")
                    if max(abs(x) for x in aligned)>32114:raise ValueError("clipping bound")
                    t,f0=contour(aligned)
                    if len(t)!=len(times) or not np.allclose(t,times,rtol=0,atol=1e-8):raise ValueError("pitch frame alignment")
                    outputs[name]=f0;low_outputs[name]=sample_contour(aligned,35,times);delays[name]=delay
                    write_wav(root/f"source_{index}_{shift:+d}_{name}.wav",aligned)
                if len({delays[n] for n in ("fixed","adaptive","tracked")})!=1 or delays["studio"]<=delays["fixed"]:raise ValueError("unexpected algorithm delay")
                # A source F0 shift outside estimator range is excluded equally.
                target=base*2**(shift/12)
                eligible=mask&(target>=55)&(target<=700)
                common=eligible.copy()
                for y in outputs.values():common&=y>0
                total=int(eligible.sum());count=int(common.sum())
                if total<30:raise ValueError("too few eligible frames")
                for name,y in outputs.items():
                    matched=eligible&(y>0)
                    error=1200*np.log2(y[common]/target[common])
                    report["rows"].append({"source":index,"shift":shift,"mode":name,"eligible_frames":total,
                        "common_voiced_frames":count,"matched_voiced_fraction":round(float(matched.sum()/total),4),
                        "declared_delay_ms":delays[name]*1000/RATE,**summarize(error)})
                # Compare the same estimator range on input and output; also
                # isolate source frames whose two baseline estimators agree.
                low_target=low_base*2**(shift/12)
                low_eligible=(low_base>0)&(times>.1)&(times<n/RATE-.1)&(low_target>=35)&(low_target<=700)
                agree=(base>0)&(low_base>0)&(np.abs(1200*np.log2(np.maximum(low_base,1)/np.maximum(base,1)))<=50)
                for label,chosen in (("low_floor_all",low_eligible),("baseline_agreement",low_eligible&agree)):
                    low_common=chosen.copy()
                    for y in low_outputs.values():low_common&=y>0
                    total=int(chosen.sum());count=int(low_common.sum())
                    for name,y in low_outputs.items():
                        error=1200*np.log2(y[low_common]/low_target[low_common])
                        report["low_floor_rows"].append({"source":index,"shift":shift,"mode":name,"subset":label,
                            "eligible_frames":total,"common_voiced_frames":count,
                            "matched_voiced_fraction":round(float((chosen&(y>0)).sum()/total),4) if total else None,
                            "expected_below_55_frames":int((chosen&(low_target<55)).sum()),
                            "baseline_median_hz":float(np.median(low_base[chosen])) if total else None,
                            "target_median_hz":float(np.median(low_target[chosen])) if total else None,
                            **summarize(error)})
    (root/"pitch.json").write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
    print("SPEECH PITCH QA "+json.dumps(report,ensure_ascii=False,allow_nan=False))
if __name__=="__main__":main()
