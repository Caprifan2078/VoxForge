"""Paired Praat pitch diagnostics for stock tuning; never a likeness or MOS score."""
import argparse,ast,hashlib,json
from pathlib import Path
import numpy as np
import parselmouth
from features import effective_preset,load_clip,RATE
from live import render_clip
from voice_quality import latest_retuned_pairs

def pitch(pcm):
    x=np.frombuffer(pcm,dtype="<i2").astype(np.float64)/32768.
    p=parselmouth.Sound(x,sampling_frequency=RATE).to_pitch(time_step=.01,pitch_floor=35,pitch_ceiling=850)
    return p.xs(),p.selected_array["frequency"]

def measure(base,actual,mask,semitones):
    if not mask.any():raise ValueError("no aligned voiced frames")
    errors=np.abs(1200*np.log2(actual[mask]/(base[mask]*2**(semitones/12))))
    if not np.isfinite(errors).all():raise ValueError("nonfinite pitch errors")
    return {"frames":int(mask.sum()),"median_abs_cents":float(np.median(errors)),
            "gross_fraction":float(np.mean(errors>300))}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("lib");p.add_argument("source1",type=Path);p.add_argument("source2",type=Path);p.add_argument("report",type=Path)
    a=p.parse_args()
    tree=ast.parse(Path(__file__).with_name("app.py").read_text(encoding="utf-8"))
    catalog=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="PRESETS" for t in n.targets))
    pairs=latest_retuned_pairs(catalog)
    report={"scope":"Two synthetic Russian samples; pitch-tracker accuracy relative to intended shift, not likeness or naturalness. Target pitch changes intentionally.","pitch_floor_hz":35,"pitch_ceiling_hz":850,"profile":"fast","gain":.5,"rows":[]}
    for path in (a.source1,a.source2):
        pcm=load_clip(path);t,base=pitch(pcm);v=base>0
        if not v.any():raise ValueError("source has no voiced frames")
        digest=hashlib.sha256(pcm).hexdigest()
        for before,after in pairs:
            outputs=[];frequencies=[]
            for preset in (before,after):
                output=render_clip(a.lib,pcm,effective_preset(preset,"fast"),None,.5)
                if len(output)!=len(pcm):raise ValueError("duration drift")
                x=np.frombuffer(output,dtype="<i2").astype(np.float64)
                if not 1<=np.sqrt(np.mean(x*x))<=np.max(np.abs(x))<=16384:raise ValueError("invalid PCM")
                times,f=pitch(output)
                if len(times)!=len(t) or not np.allclose(times,t,rtol=0,atol=1e-8):raise ValueError("pitch frame mismatch")
                outputs.append(output);frequencies.append(f)
            if outputs[0]==outputs[1]:raise ValueError("identical retune PCM")
            old,new=frequencies
            common=v&(old>0)&(new>0)
            row={"source":path.name,"source_pcm_sha256":digest,"name":before[0],"before":before,"after":after,
                 "source_voiced_frames":int(v.sum()),"common_voiced_fraction":float(common.sum()/v.sum()),
                 "before_coverage":float((v&(old>0)).sum()/v.sum()),"after_coverage":float((v&(new>0)).sum()/v.sum()),
                 "before_common":measure(base,old,common,before[2]),"after_common":measure(base,new,common,after[2]),
                 "before_all":measure(base,old,v&(old>0),before[2]),"after_all":measure(base,new,v&(new>0),after[2])}
            report["rows"].append(row)
    if len(report["rows"])!=2*len(pairs):raise ValueError("incomplete pitch comparison")
    a.report.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print("VOICE_RETUNE_PITCH_QA",json.dumps(report,ensure_ascii=False))

if __name__=="__main__":main()
