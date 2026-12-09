"""Compare the stock Narrator to a pinned neural-TTS reference.
Different target identities: cross-target cosine is diagnostic, not a likeness ranking.
Only synthetic audio is exported.
"""
import argparse,hashlib,json,sys,tempfile,subprocess,time
from random import Random
from natural_reference_stats import paired_stats
from natural_reference_selection import START,END,PER_GENDER,PRIOR_ROWS,raw_rows,confirmation_rows
from pathlib import Path
import numpy as np
from natural_reference import build,sha,PINS
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"neural-voice"))
from voice_converter import VoiceConverter,read_wav,write_wav,RATE
from voice_gallery import VOICES
from hybrid_quality_qa import Verifier,valid_file,cosine
from human_speech_qa import download,select_rows,REVISION,URL,EXPECTED_SIZE,EXPECTED_SHA256
from quality_eval import norm,edit,recognize
from vosk import Model,SetLogLevel

METHODS=("stock","piper_whole","piper_robust")
STRENGTH=.65
def evaluate(a):
    a.output.mkdir(parents=True,exist_ok=False)
    pack=a.output/"reference-pack"
    manifest=build(a.piper,pack)
    a.dataset.parent.mkdir(parents=True,exist_ok=True)
    if not valid_file(a.dataset,EXPECTED_SIZE,EXPECTED_SHA256):download(a.dataset)
    if not valid_file(a.dataset,EXPECTED_SIZE,EXPECTED_SHA256):raise ValueError("Dataset checksum mismatch")
    converter=VoiceConverter(a.models,threads=2);converter.speech_mode=True
    verifier=Verifier(a.speaker)
    SetLogLevel(-1);asr=Model(str(a.asr))
    gallery_manifest={r["id"]:r for r in json.loads((a.gallery/"gallery-report.json").read_text(encoding="utf-8"))["voices"]}
    stock_path=a.gallery/"narrator-reference.wav"
    if sha(stock_path)!=gallery_manifest["narrator"]["reference_sha256"]:raise ValueError("Stock reference mismatch")
    refs={"stock":read_wav(stock_path),"piper_whole":read_wav(pack/"Narrator-reference.wav")}
    refs["piper_robust"]=refs["piper_whole"]
    piper_target=verifier.embed(read_wav(pack/"Narrator-heldout.wav"))
    report={"scope":"Paired Russian recorded speech, same model and strength. Different stock and Piper target voices. Not human MOS, naturalness or impersonation test.",
        "dataset_revision":REVISION,"dataset_sha256":EXPECTED_SHA256,"dataset_license":"CC BY 4.0","row_range":[START,END],
        "strength":STRENGTH,"reference_manifest":manifest,"rows":[],"screened":[],
        "confirmation":{"primary":"piper_whole","exploratory":"piper_robust","pilot_row_range":[640,768],
                        "excluded_prior_rows":sorted(PRIOR_ROWS),"other_experiments_may_share_corpus":True,
                        "speaker_disjointness_verified":False,"production_approval":False}}
    def convert(x,method):
        converter.reference_mode="robust" if method=="piper_robust" else "whole"
        y,stats=converter.convert(x,refs[method],seed=42,strength=STRENGTH,match_volume=True)
        if y.shape!=x.shape or not np.isfinite(y).all() or np.max(np.abs(y))>.981 or np.sqrt(np.mean(y*y))<.001:
            raise ValueError("Invalid rendered audio")
        return y,stats
    counts={"0":0,"1":0}
    with tempfile.TemporaryDirectory(prefix="vox-piper-qa-") as tmp:
        tmp=Path(tmp);test=tmp/"stock-eval.wav"
        _,_,voice,pitch,speed=next(v for v in VOICES if v[0]=="narrator")
        subprocess.run(["espeak-ng","-v",voice,"-p",str(pitch),"-s",str(speed),"-a","75","-w",str(test),
            "На столе лежат три книги, синяя ручка и тетрадь."],check=True)
        stock_target=verifier.embed(read_wav(test))
        report["reference_target_cosine"]={"stock":cosine(verifier.embed(refs["stock"]),stock_target),
            "piper":cosine(verifier.embed(refs["piper_whole"]),piper_target)}
        report["different_target_cosine"]=cosine(stock_target,piper_target)
        raw_file=tmp/"source.audio";wav_file=tmp/"source.wav"
        selected=[]
        for index,row,expected,raw in confirmation_rows(lambda:raw_rows(a.dataset)):
            if min(counts.values())==PER_GENDER:break
            raw_hash=hashlib.sha256(raw).hexdigest()
            gender=str(row.get("gender"))
            if gender not in counts or counts[gender]>=PER_GENDER:continue
            truth=norm(expected)
            if not 5<=len(truth)<=35:continue
            raw_file.write_bytes(raw)
            subprocess.run(["ffmpeg","-v","error","-y","-i",str(raw_file),"-t","15.02","-ar",str(RATE),"-ac","1","-c:a","pcm_s16le",str(wav_file)],check=True)
            try:x=read_wav(wav_file)
            except ValueError:continue
            if not 3*RATE<=len(x)<=15*RATE:continue
            base=edit(truth,norm(recognize(asr,x,RATE)));eligible=base<=.25*len(truth)
            report["screened"].append({"row":index,"id":row["id"],"gender":gender,"words":len(truth),"baseline_errors":base,"eligible":eligible})
            if not eligible:continue
            counts[gender]+=1
            selected.append((index,row["id"],gender,truth,base,raw_hash,x))
        # Confirm coverage before expensive model renders; retain the screen audit on failure.
        if min(counts.values())!=PER_GENDER:
            report["complete"]=False;report["counts"]=counts
            (a.output/"report.json").write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf-8")
            raise SystemExit("Insufficient independent source coverage: "+str(counts))
        for index,ident,gender,truth,base,raw_hash,x in selected:
            source=verifier.embed(x)
            rec={"row":index,"id":ident,"gender":gender,"words":len(truth),"baseline_errors":base,
                 "source_sha256":raw_hash,"conditions":[]}
            offset=len(report["rows"])%len(METHODS)
            for method in METHODS[offset:]+METHODS[:offset]:
                started=time.perf_counter()
                y,stats=convert(x,method)
                render_seconds=time.perf_counter()-started
                e=verifier.embed(y)
                target=stock_target if method=="stock" else piper_target
                other=piper_target if method=="stock" else stock_target
                similarity=cosine(e,target)
                rec["conditions"].append({"method":method,"word_errors":edit(truth,norm(recognize(asr,y,RATE))),
                    "target_cosine":similarity,"target_gain":similarity-cosine(source,target),
                    "target_margin":similarity-cosine(e,other),"source_cosine":cosine(e,source),
                    "render_seconds":render_seconds,"offline_rtf":render_seconds/(len(x)/RATE),
                    "reference_diagnostics":stats.get("reference_diagnostics")})
            report["rows"].append(rec)
            print("NATURAL_QA_ROW",index,gender,len(truth),flush=True)
    words=sum(r["words"] for r in report["rows"]);report["words"]=words;report["counts"]=counts
    report["complete"]=counts=={"0":PER_GENDER,"1":PER_GENDER} and all(len(r["conditions"])==len(METHODS) and {c["method"] for c in r["conditions"]}==set(METHODS) for r in report["rows"])
    report["aggregate"]=[]
    for method in METHODS:
        items=[c for r in report["rows"] for c in r["conditions"] if c["method"]==method]
        errs=sum(c["word_errors"] for c in items)
        entry={"method":method,"clips":len(items),"word_errors":errs,"wer":errs/words if words else None}
        for metric in ("target_cosine","target_gain","target_margin","source_cosine"):entry["mean_"+metric]=float(np.mean([c[metric] for c in items])) if items else None
        if items:
            entry["offline_rtf_p50"]=float(np.percentile([c["offline_rtf"] for c in items],50))
            entry["offline_rtf_p95"]=float(np.percentile([c["offline_rtf"] for c in items],95))
        report["aggregate"].append(entry)
    by={r["method"]:r for r in report["aggregate"]}
    report["candidate_screen"]={method:report["complete"] and by[method]["wer"]<=by["stock"]["wer"]+.03 and
        by[method]["mean_target_gain"]>0 and by[method]["mean_target_margin"]>0 for method in METHODS[1:]}
    report["paired"]={method:paired_stats(report["rows"],method) for method in METHODS[1:]} if report["rows"] else {}
    primary=report["paired"].get("piper_whole",{})
    report["confirmation"]["intelligibility_gate_pass"]=bool(report["complete"] and report["candidate_screen"]["piper_whole"] and
        primary["bootstrap_95_delta_wer"][1]<0 and primary["exact_two_sided_p"]<.05 and
        all(v["delta_wer"]<=.03 for v in primary["by_gender"].values()))
    # Same synthetic source, same model strength; do not export public human speech.
    x=read_wav(a.gallery/"soft_f-reference.wav");write_wav(a.output/"source.wav",x)
    for method in METHODS:
        y,_=convert(x,method);write_wav(a.output/(method+".wav"),y)
    # Blind audition files use synthetic source voices only; reveal key after rating.
    audition=a.output/"blind-audition";audition.mkdir()
    rng=Random(20261209);key={}
    for number,source_id in enumerate(("soft_f","warm"),1):
        folder=audition/f"sample-{number}";folder.mkdir()
        x=read_wav(a.gallery/(source_id+"-reference.wav"));write_wav(folder/"source.wav",x)
        order=list(METHODS);rng.shuffle(order)
        key[folder.name]={}
        for label,method in zip(("A","B","C"),order):
            y,_=convert(x,method);write_wav(folder/(label+".wav"),y)
            key[folder.name][label]=method
    (audition/"reveal-after-rating.json").write_text(json.dumps(key,indent=2),encoding="utf-8")
    (audition/"LISTEN.txt").write_text("Compare A/B/C for naturalness, intelligibility, artifacts and preferred voice. Rate before opening the reveal key. Synthetic sources only; not a MOS study.\n",encoding="utf-8")
    (a.output/"report.json").write_text(json.dumps(report,indent=2,ensure_ascii=False,allow_nan=False),encoding="utf-8")
    print("NATURAL_REFERENCE_QA",json.dumps({k:report[k] for k in ("words","counts","aggregate","complete","candidate_screen","paired","confirmation")},allow_nan=False),flush=True)
    if not report["complete"]:raise SystemExit("Incomplete paired evaluation")

if __name__=="__main__":
    p=argparse.ArgumentParser()
    for key in ("models","gallery","asr","speaker","dataset","piper","output"):p.add_argument("--"+key,type=Path,required=True)
    evaluate(p.parse_args())
