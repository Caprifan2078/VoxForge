"""Research-only FP16 vs INT8 comparison, no product model installation.

Download only verified ONNX data (no remote Python, pickle, or executable).
The publisher's card lists SHA-256 prefixes; verify those against the full LFS
digests from HTTPS metadata, pin the resolved revision, and record full
digests for subsequent review. Do not ship the candidate on this basis.
"""
import argparse,gc,hashlib,json,re,sys,tempfile,time,urllib.request,urllib.parse,subprocess
from pathlib import Path
import numpy as np
from vosk import Model,SetLogLevel
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"neural-voice"))
import voice_converter as vc
from quality_eval import norm,edit,recognize,acoustic
from human_speech_qa import download,select_rows
from install_models import validate_license

REPO="moonbox-dev/OpenVoiceV2-ONNX"
PREFIXES={"ref_encoder.onnx":"50742432520f","converter.onnx":"22a79ab872d1"}
INT8=dict(vc.MODELS)
def allowed(url):
    u=urllib.parse.urlparse(url);host=u.hostname or ""
    return u.scheme=="https" and (host in ("huggingface.co","hf.co") or host.endswith((".huggingface.co",".hf.co")))
def fetch_fp16(directory):
    directory.mkdir()
    with urllib.request.urlopen(f"https://huggingface.co/api/models/{REPO}?blobs=true",timeout=60) as r:
        raw=r.read(2_000_001)
    if len(raw)>2_000_000:raise ValueError("Oversized metadata")
    meta=json.loads(raw)
    revision=meta["sha"]
    if meta.get("id")!=REPO or not re.fullmatch(r"[a-f0-9]{40}",revision):raise ValueError("Unexpected repository identity")
    card=meta.get("cardData") or {}
    if card.get("license")!="mit":raise ValueError("Unconfirmed MIT metadata")
    siblings={f["rfilename"]:f for f in meta["siblings"]}
    hashes={}
    for name,prefix in PREFIXES.items():
        remote="fp16/"+name
        item=siblings[remote];digest=item["lfs"]["sha256"];size=item.get("size") or item["lfs"]["size"]
        if not re.fullmatch(r"[a-f0-9]{64}",digest) or not digest.startswith(prefix) or type(size)!=int or not 0<size<100_000_000:raise ValueError("Unexpected published FP16 model")
        count=0;h=hashlib.sha256()
        with urllib.request.urlopen(f"https://huggingface.co/{REPO}/resolve/{revision}/{remote}",timeout=120) as r,(directory/name).open("wb") as w:
            if not allowed(r.geturl()):raise ValueError("Unexpected model redirect")
            while chunk:=r.read(1024*1024):
                count+=len(chunk)
                if count>size:raise ValueError("Oversized download")
                h.update(chunk);w.write(chunk)
        if count!=size or h.hexdigest()!=digest:raise ValueError("Model hash mismatch")
        hashes[name]=digest
    return {"repository":REPO,"revision":revision,"sha256":hashes,"license":"MIT","scope":"Research; pin full verified digests before any product integration"}

def main():
    p=argparse.ArgumentParser()
    for arg in ("models","gallery","asr","report"):p.add_argument("--"+arg,required=True)
    a=p.parse_args()
    SetLogLevel(-1);asr=Model(a.asr)
    references={key:vc.read_wav(Path(a.gallery)/(key+"-reference.wav")) for key in ("warm","soft_f")}
    out=Path(a.report);out.parent.mkdir(parents=True,exist_ok=True)
    report={"scope":"Paired CPU precision comparison; no physical LIVE or listening validation","rows":[]}
    try:
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);report["fp16"]=fetch_fp16(root/"fp16")
            report["fleurs_sha256"]=download(root/"fleurs.parquet")
            clips=[]
            for idx,row,truth,raw in select_rows(root/"fleurs.parquet"):
                src=root/"src.audio";src.write_bytes(raw);wav=root/"source.wav"
                subprocess.run(["ffmpeg","-v","error","-y","-i",str(src),"-ac","1","-ar",str(vc.RATE),"-c:a","pcm_s16le",str(wav)],check=True)
                try:x=vc.read_wav(wav)
                except ValueError:continue
                if not 3*vc.RATE<=len(x)<=15*vc.RATE:continue
                words=norm(truth);baseline=edit(words,norm(recognize(asr,x,vc.RATE)))
                clips.append((idx,row["id"],x,words,baseline))
                if len(clips)==4:break
            if len(clips)!=4:raise ValueError("Insufficient clips")
            for precision,directory,hashes in (("int8",Path(a.models),INT8),("fp16",root/"fp16",report["fp16"]["sha256"])):
                vc.MODELS=hashes
                start=time.perf_counter();model=vc.VoiceConverter(directory,threads=4)
                report[precision+"_load_seconds"]=time.perf_counter()-start
                for index,id,x,truth,baseline in clips:
                    for key,ref in references.items():
                        for strength in (.65,1.):
                            wet,stats=model.convert(x,ref,seed=0,strength=strength,match_volume=True)
                            if wet.shape!=x.shape or not np.isfinite(wet).all():raise ValueError("Invalid output")
                            m=acoustic(wet,vc.RATE)
                            if m["clipped_samples"] or m["voiced_fraction"]<=.05:raise ValueError("Unusable output")
                            predicted=recognize(asr,wet,vc.RATE);errors=edit(truth,norm(predicted))
                            row={"precision":precision,"clip":index,"id":id,"target":key,"strength":strength,
                                "reference_words":len(truth),"baseline_errors":baseline,"baseline_reliable":baseline/len(truth)<=.25,
                                "errors":errors,"wer":errors/len(truth),"rtf":stats["inference_seconds"]/stats["seconds"],"peak":m["peak"]}
                            report["rows"].append(row);print("PRECISION",json.dumps(row),flush=True)
                del model;gc.collect()
            aggregates=[]
            for key in references:
                for strength in (.65,1.):
                    eligible=[r for r in report["rows"] if r["target"]==key and r["strength"]==strength and r["baseline_reliable"]]
                    for precision in ("int8","fp16"):
                        rows=[r for r in eligible if r["precision"]==precision]
                        n=sum(r["reference_words"] for r in rows)
                        aggregates.append({"precision":precision,"target":key,"strength":strength,"words":n,"wer":sum(r["errors"] for r in rows)/n if n else None,"mean_rtf":float(np.mean([r["rtf"] for r in rows])) if rows else None})
            report["aggregates"]=aggregates
            if len(report["rows"])!=32:raise ValueError("Incomplete paired conditions")
            report["status"]="complete";print("PRECISION AB",json.dumps(aggregates),flush=True)
    except Exception as e:
        report["status"]="blocked";report["error"]=str(e);raise
    finally:
        vc.MODELS=INT8
        out.write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf-8")
if __name__=="__main__":main()
