"""Matched auditable synthetic-speech preview, not character likeness validation."""
import array, ast, json, math, sys, wave
from pathlib import Path
from features import character_variant_pair, effective_preset, load_clip, RATE
from live import render_clip
from voice_quality import retuned_pairs

def write_wav(path,pcm):
    with wave.open(str(path),"wb") as w:
        w.setparams((1,2,RATE,0,"NONE",""));w.writeframes(pcm)

def metrics(pcm):
    x=array.array("h",pcm)
    if not x:raise ValueError("empty render")
    rms=math.sqrt(sum(v*v for v in x)/len(x))
    peak=max(abs(v) for v in x)
    if not 1<=rms<=peak<=16384:raise ValueError("silent or clipped render")
    # Broad causal low-pass-difference bands; descriptive features, not perceptual scores.
    cuts=(150,300,600,1200,2400,4800)
    coeff=[1-math.exp(-2*math.pi*f/RATE) for f in cuts]
    energy=[0.]*(len(cuts)+1);lp=[0.]*len(cuts)
    for v in x:
        previous=0.
        for j,c in enumerate(coeff):
            lp[j]+=c*(v-lp[j]);energy[j]+=(lp[j]-previous)**2;previous=lp[j]
        energy[-1]+=(v-previous)**2
    total=sum(energy)
    return {"rms":round(rms,3),"peak":peak,"band_fraction":[round(v/total,6) for v in energy]}

def main():
    lib,out,*sources=sys.argv[1:]
    if len(sources)!=2:raise ValueError("need two fixed synthetic sources")
    out=Path(out);out.mkdir(exist_ok=False)
    tree=ast.parse(Path(__file__).with_name("app.py").read_text(encoding="utf-8"))
    catalog=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="PRESETS" for t in n.targets))
    variants=[p for p in catalog if p[0].endswith(" · проба")]
    if len(variants)!=5:raise ValueError("variant coverage")
    report={"scope":"Two eSpeak synthetic Russian sources; not identity, intelligibility or listening validation","profiles":["fast","balanced","ultra"],"master_gain":.5,"pairs":[]}
    for source_id,path in enumerate(sources):
        pcm=load_clip(path);write_wav(out/f"source-{source_id}.wav",pcm)
        for voice_id,v in enumerate(variants):
            a,b=character_variant_pair(v,catalog)
            for profile in report["profiles"]:
                effective=[effective_preset(p,profile) for p in (a,b)]
                outputs=[render_clip(lib,pcm,p,None,.5) for p in effective]
                if any(len(x)!=len(pcm) for x in outputs):raise ValueError("duration drift")
                if outputs[0]==outputs[1]:raise ValueError("identical variant output")
                results=[metrics(x) for x in outputs]
                stem=f"s{source_id}-v{voice_id}-{profile}"
                for label,data in zip(("original","variant"),outputs):write_wav(out/f"{stem}-{label}.wav",data)
                delta=sum(abs(x-y) for x,y in zip(results[0]["band_fraction"],results[1]["band_fraction"]))/2
                report["pairs"].append({"source":source_id,"name":a[0],"profile":profile,"parameters":effective,"files":[f"{stem}-original.wav",f"{stem}-variant.wav"],"metrics":results,"band_fraction_distance":round(delta,6)})
    if len(report["pairs"])!=30:raise ValueError("incomplete gallery")
    retunes=[]
    for source_id,path in enumerate(sources):
        pcm=load_clip(path)
        for voice_id,(before,after) in enumerate(retuned_pairs(catalog)):
            for profile in report["profiles"]:
                effective=[effective_preset(p,profile) for p in (before,after)]
                outputs=[render_clip(lib,pcm,p,None,.5) for p in effective]
                if any(len(x)!=len(pcm) for x in outputs) or outputs[0]==outputs[1]:raise ValueError("retune render invalid")
                measured=[metrics(x) for x in outputs]
                stem=f"retune-s{source_id}-v{voice_id}-{profile}"
                for label,data in zip(("before","after"),outputs):write_wav(out/f"{stem}-{label}.wav",data)
                retunes.append({"source":source_id,"name":before[0],"profile":profile,"parameters":effective,
                    "files":[f"{stem}-before.wav",f"{stem}-after.wav"],"metrics":measured,
                    "rms_change_db":round(20*math.log10(measured[1]["rms"]/measured[0]["rms"]),3)})
    if len(retunes)!=96:raise ValueError("incomplete retune comparison")
    report["retunes"]=retunes
    print("EXISTING_VOICE_RETUNE_QA pairs=96 renders=192",json.dumps(retunes,ensure_ascii=False))
    (out/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    (out/"README.txt").write_text("Compare original and variant at the same playback volume. Synthetic Russian inputs only. No voice-cloning or subjective-quality claim. See report.json for names, settings, file pairs and original-preset retunes.\n",encoding="utf-8")
    print("CHARACTER_GALLERY_PASS pairs=30 renders=60 sources=2 profiles=3")

if __name__=="__main__":main()
