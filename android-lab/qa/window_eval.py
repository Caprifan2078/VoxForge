"""Compare spectral windows, using independent measured F0 and compensated latency."""
import array,json,pathlib,subprocess,sys,tempfile
import numpy as np
from speech_eval import RATE,FRAME,read_wav,write_wav
from speech_pitch_eval import contour,summarize

def main():
    base,w60,w80,speech1,speech2,output=sys.argv[1:]
    out=pathlib.Path(output);out.mkdir(parents=True,exist_ok=True)
    variants=[("fast",base,4),("window2880",w60,4),("window3840",w80,4),("studio",base,2)]
    report={"note":"Synthetic speech only; common voiced frames and independent pitch estimator; not intelligibility or identity.","rows":[]}
    with tempfile.TemporaryDirectory() as tmp:
        src=pathlib.Path(tmp)/"input.pcm";dst=pathlib.Path(tmp)/"output.pcm"
        for index,path in enumerate((speech1,speech2)):
            x=array.array("h",(round(v*.55) for v in read_wav(path)));n=len(x)
            times,source=contour(x,35)
            padded=array.array("h",x);padded.extend([0]*(RATE//2+(-n)%FRAME))
            if sys.byteorder!="little":padded.byteswap()
            src.write_bytes(padded.tobytes())
            for shift in (-5,5):
                target=source*2**(shift/12)
                eligible=(source>0)&(target>=35)&(target<=700)&(times>.1)&(times<n/RATE-.1)
                rendered={};delays={}
                for name,exe,mode in variants:
                    delay=int(subprocess.check_output([exe,str(mode),str(shift),"0","0",str(src),str(dst)],text=True))
                    raw=np.fromfile(dst,dtype="<i2")
                    aligned=raw[delay:delay+n]
                    if not 0<=delay<=RATE//2 or len(raw)!=len(padded) or len(aligned)!=n or not np.any(aligned) or np.max(np.abs(aligned.astype(np.int32)))>32114:
                        raise ValueError("invalid render "+name)
                    t,y=contour(aligned,35)
                    if len(t)!=len(times) or not np.allclose(t,times,rtol=0,atol=1e-8):raise ValueError("pitch frame mismatch")
                    rendered[name]=y;delays[name]=delay
                    write_wav(out/f"source_{index}_{shift:+d}_{name}.wav",aligned)
                if not delays["fast"]<delays["window2880"]<delays["window3840"]<delays["studio"]:
                    raise ValueError("unexpected latency ordering")
                common=eligible.copy()
                for y in rendered.values():common&=y>0
                total=int(eligible.sum())
                if total<30:raise ValueError("too few source frames")
                for name,y in rendered.items():
                    err=1200*np.log2(y[common]/target[common])
                    report["rows"].append({"source":index,"shift":shift,"variant":name,"delay_ms":delays[name]/48,
                        "eligible_frames":total,"common_voiced_frames":int(common.sum()),
                        "matched_voiced_fraction":round(float((eligible&(y>0)).sum()/total),4),**summarize(err)})
    (out/"windows.json").write_text(json.dumps(report,indent=2,allow_nan=False),encoding="utf-8")
    print("WINDOW QA "+json.dumps(report,allow_nan=False))
if __name__=="__main__":main()
