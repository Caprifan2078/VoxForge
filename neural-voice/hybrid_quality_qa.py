"""Real paired OpenVoice hybrid experiment on public recorded Russian speech.
Independent WavLM/ECAPA verifier (not the OpenVoice encoder); synthetic targets.
No human WAV, embeddings or model weights are uploaded.
"""
import argparse,hashlib,json,math,subprocess,tempfile,time
from pathlib import Path
import numpy as np
import onnxruntime as ort
from scipy.signal import resample_poly
from vosk import Model,SetLogLevel
from human_speech_qa import download,select_rows,REVISION,URL,EXPECTED_SIZE,EXPECTED_SHA256
from quality_eval import norm,edit,recognize
from voice_converter import VoiceConverter,read_wav,RATE,MIX_METHODS,mix_rendered_by_method,write_wav
from meanvc2_onnx_smoke import REVISION as SPEAKER_REVISION,FILES,environment

SPEAKER_NAME="speaker/speaker.int8.onnx"
STRENGTH=.65
WET=.75
START=512
END=768
PER_GENDER=4

def valid_file(p,size,sha):
    if not p.is_file() or p.stat().st_size!=size:return False
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()==sha

def cosine(a,b):
    return float(np.clip(np.dot(a,b),-1.,1.))

class Verifier:
    def __init__(self,path):
        size,sha=FILES[SPEAKER_NAME]
        if not valid_file(path,size,sha):raise ValueError("Independent speaker model checksum mismatch")
        options=ort.SessionOptions();options.intra_op_num_threads=2;options.inter_op_num_threads=1
        self.session=ort.InferenceSession(str(path),options,providers=["CPUExecutionProvider"])
        if {v.name for v in self.session.get_inputs()}!={"wav"} or "embedding" not in {v.name for v in self.session.get_outputs()}:
            raise ValueError("Unexpected speaker verifier contract")
    def embed(self,x):
        if x.ndim!=1 or not RATE<=len(x)<=20*RATE+1 or not np.isfinite(x).all():raise ValueError("Invalid speaker audio")
        pcm=resample_poly(x,320,441).astype(np.float32)
        z=self.session.run(["embedding"],{"wav":pcm[None,:]})[0]
        if z.shape!=(1,256) or not np.isfinite(z).all():raise ValueError("Bad speaker embedding")
        z=z.reshape(-1).astype(np.float64);n=np.linalg.norm(z)
        if not n>1e-8:raise ValueError("Empty speaker embedding")
        return z/n

def variants(x,y):
    yield "model_only",y
    for method in MIX_METHODS:yield method,mix_rendered_by_method(x,y,WET,method)

def main():
    p=argparse.ArgumentParser()
    for k in ("models","gallery","asr","speaker","dataset","report","preview"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args()
    a.dataset.parent.mkdir(parents=True,exist_ok=True)
    if not valid_file(a.dataset,EXPECTED_SIZE,EXPECTED_SHA256):download(a.dataset)
    if not valid_file(a.dataset,EXPECTED_SIZE,EXPECTED_SHA256):raise ValueError("Dataset checksum mismatch")
    converter=VoiceConverter(a.models,threads=2);converter.speech_mode=True
    verifier=Verifier(a.speaker)
    SetLogLevel(-1);asr=Model(str(a.asr))
    refs={k:read_wav(a.gallery/(k+"-reference.wav")) for k in ("warm","soft_f")}
    embeddings={k:verifier.embed(v) for k,v in refs.items()}
    keys=tuple(refs)
    report={"scope":"OpenVoice .65 embedding strength, fixed .75 nominal wet for three methods. Public FLEURS Russian; synthetic references. Independent speaker encoder is a proxy, not human likeness or naturalness. No LIVE.",
            "dataset_revision":REVISION,"dataset_url":URL,"dataset_sha256":EXPECTED_SHA256,
            "speaker_revision":SPEAKER_REVISION,"speaker_sha256":FILES[SPEAKER_NAME][1],
            "speaker_license":"Microsoft UniSpeech WavLM-Large ECAPA-TDNN derivative, CC BY-SA 3.0; kiarina export",
            "environment":environment(),"strength":STRENGTH,"wet_mix":WET,"row_range":[START,END],
            "target_pair_cosine":cosine(embeddings[keys[0]],embeddings[keys[1]]),"rows":[],"screened":[]}
    counts={"0":0,"1":0}
    with tempfile.TemporaryDirectory() as tmp:
        raw_path=Path(tmp)/"source.audio";wav_path=Path(tmp)/"source.wav"
        for index,row,expected,raw in select_rows(a.dataset):
            if index<START:continue
            if index>=END or min(counts.values())==PER_GENDER:break
            gender=str(row.get("gender"))
            if gender not in counts or counts[gender]>=PER_GENDER:continue
            truth=norm(expected)
            if not 5<=len(truth)<=35:continue
            raw_path.write_bytes(raw)
            subprocess.run(["ffmpeg","-v","error","-y","-i",str(raw_path),"-t","15.02","-ar",str(RATE),"-ac","1","-c:a","pcm_s16le",str(wav_path)],check=True)
            try:x=read_wav(wav_path)
            except ValueError:continue
            if not 3*RATE<=len(x)<=15*RATE:continue
            base=edit(truth,norm(recognize(asr,x,RATE)));eligible=base<=.25*len(truth)
            report["screened"].append({"row":index,"id":row["id"],"gender":gender,"words":len(truth),"baseline_errors":base,"eligible":eligible})
            if not eligible:continue
            counts[gender]+=1;source_embedding=verifier.embed(x)
            rec={"row":index,"id":row["id"],"gender":gender,"words":len(truth),"baseline_errors":base,"source_sha256":hashlib.sha256(raw).hexdigest(),"conditions":[]}
            for i,key in enumerate(keys):
                target=embeddings[key];other=embeddings[keys[1-i]]
                base_cos=cosine(source_embedding,target)
                y,_=converter.convert(x,refs[key],seed=42,strength=STRENGTH,match_volume=True)
                for method,z in variants(x,y):
                    if z.shape!=x.shape or not np.isfinite(z).all() or np.max(np.abs(z))>.981 or np.sqrt(np.mean(z*z))<.001:
                        raise ValueError("Invalid conversion output")
                    e=verifier.embed(z)
                    target_cos=cosine(e,target);wrong_cos=cosine(e,other)
                    rec["conditions"].append({"target":key,"method":method,"word_errors":edit(truth,norm(recognize(asr,z,RATE))),
                         "source_target_cosine":base_cos,"target_cosine":target_cos,"target_gain":target_cos-base_cos,
                         "source_cosine":cosine(e,source_embedding),"target_margin":target_cos-wrong_cos})
            report["rows"].append(rec)
            print("HYBRID_QA_ROW",index,gender,len(truth),flush=True)
    words=sum(r["words"] for r in report["rows"])
    methods=("model_only",)+MIX_METHODS
    expected={(k,m) for k in keys for m in methods}
    report["complete"]=counts=={"0":PER_GENDER,"1":PER_GENDER} and all(len(r["conditions"])==len(expected) and {(c["target"],c["method"]) for c in r["conditions"]}==expected for r in report["rows"])
    report["words"]=words;report["counts"]=counts;report["aggregate"]=[]
    for key in keys:
        for method in methods:
            items=[c for r in report["rows"] for c in r["conditions"] if c["target"]==key and c["method"]==method]
            errs=sum(c["word_errors"] for c in items)
            entry={"target":key,"method":method,"clips":len(items),"wer":errs/words if words else None,"word_errors":errs}
            for k in ("target_cosine","target_gain","source_cosine","target_margin"):entry["mean_"+k]=float(np.mean([c[k] for c in items])) if items else None
            report["aggregate"].append(entry)
    # A conservative screen, not proof of quality. Do not select defaults from
    # a failed or incomplete experiment, or from the synthetic targets alone.
    by={(r["target"],r["method"]):r for r in report["aggregate"]}
    report["screen_pass"]=report["complete"] and report["target_pair_cosine"]<.98 and all(
        by[key,"speech_detail_hybrid"]["wer"]<=by[key,"waveform"]["wer"]+.03 and
        by[key,"speech_detail_hybrid"]["mean_target_cosine"]>=by[key,"waveform"]["mean_target_cosine"]-.02 and
        by[key,"speech_detail_hybrid"]["mean_target_gain"]>0 for key in keys)
    a.report.parent.mkdir(parents=True,exist_ok=True)
    a.report.write_text(json.dumps(report,indent=2,allow_nan=False),encoding="utf-8")
    print("HYBRID_QUALITY_QA",json.dumps({k:report[k] for k in ("counts","words","aggregate","target_pair_cosine","complete","screen_pass")},allow_nan=False),flush=True)
    if not report["complete"]:raise SystemExit("Incomplete paired quality evaluation")
    # Only built-in synthetic speech is rendered into downloadable previews.
    fixture=read_wav(a.gallery/"narrator-reference.wav")
    a.preview.mkdir(parents=True,exist_ok=False)
    write_wav(a.preview/"source.wav",fixture)
    for key in keys:
        y,_=converter.convert(fixture,refs[key],seed=42,strength=STRENGTH,match_volume=True)
        for method,z in variants(fixture,y):write_wav(a.preview/(key+"-"+method+".wav"),z)

if __name__=="__main__":main()
