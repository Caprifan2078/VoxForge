"""Screen near-duplicate Classic presets using same-utterance acoustic features.
Distances are exploratory, not perceptual or speaker-identity measurements."""
import itertools,json,pathlib,subprocess,sys,tempfile
import numpy as np
import parselmouth
from speech_eval import RATE,FRAME,read_wav,write_wav
from voice_catalog_fixture import voices

def spectral_shape(x,sr):
    x=np.asarray(x,dtype=np.float64)
    size=round(sr*.04);hop=max(1,size//2)
    if len(x)<size:raise ValueError("short audio")
    frames=np.lib.stride_tricks.sliding_window_view(x,size)[::hop]
    energy=np.mean(frames**2,axis=1)
    active=frames[energy>max(1e-12,float(energy.max())*.01)]
    if not len(active):raise ValueError("silent audio")
    power=np.abs(np.fft.rfft(active*np.hanning(size),axis=1))**2
    hz=np.fft.rfftfreq(size,1/sr)
    edges=np.geomspace(125,8000,17)
    bands=np.array([power[:,(hz>=a)&(hz<b)].sum(axis=1) for a,b in zip(edges,edges[1:])]).T
    relative=bands/np.maximum(bands.sum(axis=1,keepdims=True),1e-20)
    db=10*np.log10(np.maximum(relative,1e-7))
    return np.median(db,axis=0)

def features(x,sr):
    x=np.asarray(x,dtype=np.float64)/32768
    pitch=parselmouth.Sound(x,sampling_frequency=sr).to_pitch(pitch_floor=35,pitch_ceiling=700).selected_array["frequency"]
    voiced=pitch[pitch>0]
    return {"f0_hz":float(np.median(voiced)) if len(voiced) else None,"voiced":float(len(voiced)/max(1,len(pitch))),"shape":spectral_shape(x,sr).tolist()}

def distance(a,b):
    return {"spectral_db_rms":float(np.sqrt(np.mean((np.array(a["shape"])-b["shape"])**2))),
            "pitch_semitones":float(abs(12*np.log2(a["f0_hz"]/b["f0_hz"]))) if a["f0_hz"] and b["f0_hz"] else None}

def main():
    renderer,source1,source2,output=sys.argv[1:]
    out=pathlib.Path(output);out.mkdir(parents=True,exist_ok=True)
    t=np.arange(RATE)/RATE;tone=np.sin(2*np.pi*440*t)
    assert np.max(np.abs(spectral_shape(tone,RATE)-spectral_shape(tone*.1,RATE)))<1e-8
    assert np.linalg.norm(spectral_shape(tone,RATE)-spectral_shape(np.sin(2*np.pi*1760*t),RATE))>10
    results=[];catalog=voices()
    for source in (source1,source2):
        pcm=np.rint(np.asarray(read_wav(source))*.55).astype("<i2")
        n=len(pcm);rows={}
        with tempfile.TemporaryDirectory() as d:
            src=pathlib.Path(d)/"input.pcm";dst=pathlib.Path(d)/"output.pcm"
            np.pad(pcm,(0,RATE//2+(-n)%FRAME)).astype("<i2").tofile(src)
            for name,mode,pitch,formant,mix,fx in catalog:
                delay=int(subprocess.check_output([renderer,str(mode),str(pitch),str(formant),str(mix/100),str(src),str(dst),str(fx)],text=True))
                raw=np.fromfile(dst,dtype="<i2");x=raw[delay:delay+n]
                if len(raw)!=src.stat().st_size//2 or len(x)!=n or not np.any(x) or not 0<=delay<=RATE//2:raise ValueError(name)
                rows[name]=features(x,RATE)
                if name in ("spectre","shrek","batman","geralt"):write_wav(out/f"source{len(results)}-{name}.wav",x)
        results.append(rows)
    pairs=[]
    for a,b in itertools.combinations(results[0],2):
        metrics=[distance(r[a],r[b]) for r in results]
        pitch=[m["pitch_semitones"] for m in metrics]
        pairs.append({"a":a,"b":b,"sources":metrics,"mean_spectral_db_rms":float(np.mean([m["spectral_db_rms"] for m in metrics])),
                      "mean_pitch_semitones":float(np.mean(pitch)) if all(p is not None for p in pitch) else None})
    closest=sorted(pairs,key=lambda p:p["mean_spectral_db_rms"])[:15]
    report={"note":"Two synthetic Russian utterances; gain-normalized log-band shape and independent pitch. Distances are not timbre identity, listening quality or proof of duplicates.","voices":results,"pairs":pairs,"closest_spectral_pairs":closest}
    (out/"distinctness.json").write_text(json.dumps(report,indent=2,allow_nan=False),encoding="utf-8")
    print("CLASSIC DISTINCTNESS "+json.dumps(closest,allow_nan=False))
    for a,b in (("spectre","shrek"),("batman","geralt")):
        print(f"TARGET PAIR {a} {b} "+json.dumps(next(p for p in pairs if p["a"]==a and p["b"]==b),allow_nan=False))
if __name__=="__main__":main()
