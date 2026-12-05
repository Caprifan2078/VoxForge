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

MODES={4:"fixed",6:"adaptive",8:"tracked"}

def contour(samples):
    snd=parselmouth.Sound(np.asarray(samples,dtype=np.float64)/32768,sampling_frequency=RATE)
    pitch=snd.to_pitch(time_step=.01,pitch_floor=55,pitch_ceiling=700)
    return pitch.xs(),pitch.selected_array["frequency"]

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
    report={"note":"Independent Praat pitch estimator; synthetic Russian speech. Paired source-voiced frames; common mask across all modes, plus coverage per mode. F0 accuracy is not formant quality or identity.","rows":[]}
    with tempfile.TemporaryDirectory() as tmp:
        src=pathlib.Path(tmp)/"source.pcm";dst=pathlib.Path(tmp)/"result.pcm"
        for index,path in enumerate(a.speech):
            signal=read_wav(path)
            if not RATE<=len(signal)<=RATE*60:raise ValueError("speech duration outside 1–60 seconds")
            signal=array.array("h",(round(v*.55) for v in signal))
            n=len(signal);times,base=contour(signal)
            mask=(base>0)&(times>.1)&(times<n/RATE-.1)
            if int(mask.sum())<30:raise ValueError("too few baseline voiced frames")
            padded=array.array("h",signal);padded.extend([0]*(RATE//2));padded.extend([0]*((-len(padded))%FRAME))
            if sys.byteorder!="little":padded.byteswap()
            src.write_bytes(padded.tobytes());write_wav(root/f"source_{index}.wav",signal)
            for shift in (-5,5):
                outputs={};delays={}
                for mode,name in MODES.items():
                    delay=int(subprocess.check_output([a.renderer,str(mode),str(shift),"0","0",str(src),str(dst)],text=True).strip())
                    data=array.array("h");data.frombytes(dst.read_bytes())
                    if sys.byteorder!="little":data.byteswap()
                    aligned=data[delay:delay+n]
                    if not 0<=delay<=RATE//2 or len(data)!=len(padded) or len(aligned)!=n or not any(aligned):raise ValueError("invalid aligned render")
                    if max(abs(x) for x in aligned)>32114:raise ValueError("clipping bound")
                    t,f0=contour(aligned)
                    if len(t)!=len(times) or not np.allclose(t,times,rtol=0,atol=1e-8):raise ValueError("pitch frame alignment")
                    outputs[name]=f0;delays[name]=delay
                    write_wav(root/f"source_{index}_{shift:+d}_{name}.wav",aligned)
                if len(set(delays.values()))!=1:raise ValueError("modes have different declared delay")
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
    (root/"pitch.json").write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
    print("SPEECH PITCH QA "+json.dumps(report,ensure_ascii=False,allow_nan=False))
if __name__=="__main__":main()
