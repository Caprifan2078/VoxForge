"""Independent paired assessment of existing Neural voice reference preparation.
No human recordings or model weights are published. All listenable examples are synthetic.
"""
import argparse,hashlib,json,subprocess,sys,tempfile,time
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"neural-voice"))
from generate_gallery import extended_reference
from voice_gallery import VOICES
from voice_converter import VoiceConverter,read_wav,write_wav,RATE
from hybrid_quality_qa import Verifier,valid_file,cosine
from human_speech_qa import download,select_rows,REVISION,URL,EXPECTED_SIZE,EXPECTED_SHA256
from quality_eval import norm,edit,recognize
from vosk import Model,SetLogLevel

KEYS=("warm","soft_f")
METHODS=("short_whole","extended_whole","extended_robust")
STRENGTH=.65
START,END,PER_GENDER=576,768,3
EVAL_PHRASE="Вечером за окном зажглись фонари, и по улице медленно проехал трамвай."

def sha(path):
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()

def validate_audio(x,y):
    if y.shape!=x.shape or y.ndim!=1 or not np.isfinite(y).all() or np.max(np.abs(y))>.981 or np.sqrt(np.mean(y*y))<.001:
        raise ValueError("Invalid rendered audio")

def synthesize(path,voice,pitch,speed,phrase):
    subprocess.run(["espeak-ng","-v",voice,"-p",str(pitch),"-s",str(speed),"-a","75","-w",str(path),phrase],check=True)
    return read_wav(path)

def evaluate(a):
    a.dataset.parent.mkdir(parents=True,exist_ok=True)
    if not valid_file(a.dataset,EXPECTED_SIZE,EXPECTED_SHA256):download(a.dataset)
    if not valid_file(a.dataset,EXPECTED_SIZE,EXPECTED_SHA256):raise ValueError("Dataset checksum mismatch")
    report_file=a.gallery/"gallery-report.json"
    manifest={r["id"]:r for r in json.loads(report_file.read_text(encoding="utf-8"))["voices"]}
    if not set(KEYS)<=set(manifest):raise ValueError("Reference gallery missing targets")
    a.output.mkdir(parents=True,exist_ok=False)
    m=VoiceConverter(a.models,threads=2);m.speech_mode=True
    verifier=Verifier(a.speaker)
    SetLogLevel(-1);asr=Model(str(a.asr))
    refs={};target={};config={k:(v,p,s) for k,_,v,p,s in VOICES if k in KEYS}
    report={"scope":"OpenVoice .65 strength, speech preparation on, no source mix. Different synthetic evaluation phrase, independent WavLM verifier and public Russian speech. Not listening or human identity validation.",
        "dataset_revision":REVISION,"dataset_url":URL,"dataset_sha256":EXPECTED_SHA256,"dataset_license":"CC BY 4.0",
        "model_artifact_run":48288195390,"short_gallery_report_sha256":sha(report_file),
        "strength":STRENGTH,"row_range":[START,END],"per_gender":PER_GENDER,"reference_metadata":{},"rows":[],"screened":[],"contamination":[]}
    with tempfile.TemporaryDirectory(prefix="vox-reference-qa-") as tmp:
        tmp=Path(tmp)
        for key in KEYS:
            short=a.gallery/(key+"-reference.wav")
            if sha(short)!=manifest[key]["reference_sha256"]:raise ValueError("Short reference checksum mismatch")
            voice,pitch,speed=config[key]
            extended=a.output/(key+"-reference-extended.wav")
            write_wav(extended,extended_reference(voice,pitch,speed))
            eval_path=tmp/(key+"-eval.wav")
            different=synthesize(eval_path,voice,pitch,speed,EVAL_PHRASE)
            refs[key]={"short":read_wav(short),"extended":read_wav(extended)}
            target[key]=verifier.embed(different)
            report["reference_metadata"][key]={"short_seconds":len(refs[key]["short"])/RATE,
                "extended_seconds":len(refs[key]["extended"])/RATE,"short_sha256":sha(short),
                "extended_sha256":sha(extended),"different_phrase_sha256":sha(eval_path),
                "short_same_configuration_cosine":cosine(verifier.embed(refs[key]["short"]),target[key]),
                "extended_same_configuration_cosine":cosine(verifier.embed(refs[key]["extended"]),target[key])}
        report["target_pair_cosine"]=cosine(target[KEYS[0]],target[KEYS[1]])
        counts={"0":0,"1":0}
        raw_file=tmp/"input.audio";wav_file=tmp/"input.wav"
        for index,row,expected,raw in select_rows(a.dataset):
            if index<START:continue
            if index>=END or min(counts.values())==PER_GENDER:break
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
            counts[gender]+=1;source_embedding=verifier.embed(x)
            rec={"row":index,"id":row["id"],"gender":gender,"words":len(truth),"baseline_errors":base,
                "source_sha256":hashlib.sha256(raw).hexdigest(),"conditions":[]}
            for i,key in enumerate(KEYS):
                other=KEYS[1-i]
                # Rotate methods to avoid assigning warm-up cost to a single candidate.
                order=METHODS[(len(report["rows"])+i)%3:]+METHODS[:(len(report["rows"])+i)%3]
                for method in order:
                    m.reference_mode="robust" if method=="extended_robust" else "whole"
                    ref=refs[key]["short" if method=="short_whole" else "extended"]
                    start=time.perf_counter();z,stats=m.convert(x,ref,seed=42,strength=STRENGTH,match_volume=True)
                    elapsed=time.perf_counter()-start;validate_audio(x,z)
                    e=verifier.embed(z);target_cos=cosine(e,target[key])
                    rec["conditions"].append({"target":key,"method":method,"word_errors":edit(truth,norm(recognize(asr,z,RATE))),
                        "target_cosine":target_cos,"target_gain":target_cos-cosine(source_embedding,target[key]),
                        "target_margin":target_cos-cosine(e,target[other]),"source_cosine":cosine(e,source_embedding),
                        "seconds":len(x)/RATE,"model_seconds":elapsed,"reference_diagnostics":stats.get("reference_diagnostics")})
            report["rows"].append(rec)
            print("REFERENCE_QA_ROW",index,gender,len(truth),flush=True)
        words=sum(r["words"] for r in report["rows"])
        expected={(key,method) for key in KEYS for method in METHODS}
        report["counts"]=counts;report["words"]=words
        report["complete"]=counts=={"0":PER_GENDER,"1":PER_GENDER} and all(
            len(r["conditions"])==len(expected) and {(c["target"],c["method"]) for c in r["conditions"]}==expected for r in report["rows"])
        report["aggregate"]=[]
        for key in KEYS:
            for method in METHODS:
                items=[c for r in report["rows"] for c in r["conditions"] if c["target"]==key and c["method"]==method]
                errs=sum(c["word_errors"] for c in items)
                result={"target":key,"method":method,"clips":len(items),"word_errors":errs,"wer":errs/words if words else None}
                for metric in ("target_cosine","target_gain","target_margin","source_cosine","model_seconds"):
                    result["mean_"+metric]=float(np.mean([c[metric] for c in items])) if items else None
                report["aggregate"].append(result)
        by={(r["target"],r["method"]):r for r in report["aggregate"]}
        report["screen_pass"]=report["complete"] and report["target_pair_cosine"]<.98 and all(
            by[key,"extended_robust"]["wer"]<=by[key,"short_whole"]["wer"]+.03 and
            by[key,"extended_robust"]["mean_target_cosine"]>=by[key,"short_whole"]["mean_target_cosine"]-.02 and
            by[key,"extended_robust"]["mean_target_gain"]>0 for key in KEYS)
        # Stress exact same target configuration with one outlier reference segment,
        # plus silence. Only synthetic source audio leaves the temporary directory.
        source=read_wav(a.gallery/"narrator-reference.wav");write_wav(a.output/"source.wav",source)
        for i,key in enumerate(KEYS):
            other=KEYS[1-i]
            clean=refs[key]["extended"]
            contaminated=clean.copy()
            n=min(3*RATE,len(clean)//4,len(refs[other]["extended"]))
            contaminated[:n]=refs[other]["extended"][:n]
            contaminated[-RATE:]=0
            for method in METHODS:
                m.reference_mode="robust" if method=="extended_robust" else "whole"
                ref=refs[key]["short" if method=="short_whole" else "extended"]
                z,_=m.convert(source,ref,seed=42,strength=STRENGTH,match_volume=True)
                validate_audio(source,z);write_wav(a.output/(key+"-"+method+".wav"),z)
            for mode in ("whole","robust"):
                m.reference_mode=mode
                result={"target":key,"mode":mode,"outlier_seconds":n/RATE,"silence_seconds":1.}
                try:z,stats=m.convert(source,contaminated,seed=42,strength=STRENGTH,match_volume=True)
                except ValueError as e:
                    # Explicitly record rejected ambiguous/poor references, not a dry fallback.
                    result.update(rejected=True,error=str(e))
                else:
                    validate_audio(source,z);e=verifier.embed(z)
                    result.update(rejected=False,target_cosine=cosine(e,target[key]),wrong_target_cosine=cosine(e,target[other]),
                                  reference_diagnostics=stats.get("reference_diagnostics"))
                    write_wav(a.output/(key+"-contaminated-"+mode+".wav"),z)
                report["contamination"].append(result)
    (a.output/"report.json").write_text(json.dumps(report,indent=2,ensure_ascii=False,allow_nan=False),encoding="utf-8")
    print("REFERENCE_QUALITY_QA",json.dumps({k:report[k] for k in ("counts","words","aggregate","complete","screen_pass","contamination")},ensure_ascii=False,allow_nan=False),flush=True)
    if not report["complete"]:raise SystemExit("Incomplete paired reference evaluation")

if __name__=="__main__":
    p=argparse.ArgumentParser()
    for key in ("models","gallery","asr","speaker","dataset","output"):p.add_argument("--"+key,type=Path,required=True)
    evaluate(p.parse_args())
