"""Build the bundled gallery from synthetic eSpeak NG references, actual OpenVoice previews.
No personal voices, no internet inference. Run only on a trusted build machine."""
import argparse
import hashlib
import itertools
import json
from pathlib import Path
import subprocess
import tempfile
import numpy as np
from voice_converter import VoiceConverter,read_wav,write_wav,spectrogram,RATE
from voice_gallery import VOICES,available

def cosine(a,b):
    return float(np.sum(a*b)/max(1e-9,np.linalg.norm(a)*np.linalg.norm(b)))

EXTENDED_PHRASES=(
    "Сегодня утром мы отправились в город на автобусе.",
    "На столе лежат три книги, синяя ручка и тетрадь.",
    "Сначала проверим звук, а затем прочитаем несколько новых слов.",
)
def extended_reference(voice,pitch,speed):
    parts=[]
    with tempfile.TemporaryDirectory(prefix="vox-ref-") as folder:
        for i,phrase in enumerate(EXTENDED_PHRASES):
            path=Path(folder)/f"{i}.wav"
            subprocess.run(["espeak-ng","-v",voice,"-p",str(pitch),"-s",str(speed),"-a","75","-w",str(path),phrase],check=True)
            parts.append(read_wav(path))
    gap=np.zeros(RATE//10,np.float32)
    signal=np.concatenate([parts[0],gap,parts[1],gap,parts[2]])
    if len(signal)>20*RATE:signal=np.concatenate([parts[0],gap,parts[1]])
    if not 3*RATE<=len(signal)<=20*RATE:raise ValueError("Extended reference duration")
    return signal

def generate(models,source,output):
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    model=VoiceConverter(models);x=read_wav(source)
    source_se=model.embed(spectrogram(x))
    refs=[];converted=[];metrics=[]
    for key,label,voice,pitch,speed in VOICES:
        path=output/(key+"-reference.wav")
        subprocess.run(["espeak-ng","-v",voice,"-p",str(pitch),"-s",str(speed),"-a","75","-w",str(path),
                        "Это синтетический образец голоса. Проверим разные интонации и тембр речи."],check=True)
        reference=read_wav(path)
        # Normalize container format for reliable playback and cross-platform input.
        peak=float(np.max(np.abs(reference)))
        if peak>.95:reference=reference*(.95/peak)
        write_wav(path,reference)
        reference=read_wav(path)
        ref_se=model.embed(spectrogram(reference))
        z,stats=model.convert(x,reference,seed=0,match_volume=True)
        if z.shape!=x.shape or not np.isfinite(z).all() or np.max(np.abs(z))>.981:
            raise AssertionError("Invalid voice output "+key)
        if np.sqrt(np.mean((z-x)**2))<.001:raise AssertionError("Unchanged audio "+key)
        preview=output/(key+"-preview.wav");write_wav(preview,z)
        if read_wav(preview).shape!=x.shape:raise AssertionError("Preview roundtrip "+key)
        extended=output/(key+"-reference-extended.wav")
        write_wav(extended,extended_reference(voice,pitch,speed))
        extended_audio=read_wav(extended)
        model.reference_mode="robust"
        try:robust,robust_stats=model.convert(x,extended_audio,seed=0,match_volume=True)
        finally:model.reference_mode="whole"
        if robust.shape!=x.shape or not np.isfinite(robust).all() or np.max(np.abs(robust))>.981 or np.sqrt(np.mean(robust*robust))<.001:
            raise AssertionError("Invalid extended preview "+key)
        robust_path=output/(key+"-preview-extended.wav");write_wav(robust_path,robust)
        refs.append(ref_se);converted.append(z)
        metrics.append({"id":key,"name":label,"source_target_cosine":cosine(source_se,ref_se),
                        "converted_target_cosine":cosine(model.embed(spectrogram(z)),ref_se),
                        "seconds":stats["seconds"],"inference_seconds":stats["inference_seconds"],
                        "reference_sha256":hashlib.sha256(path.read_bytes()).hexdigest(),
                        "preview_sha256":hashlib.sha256(preview.read_bytes()).hexdigest(),
                        "extended_reference_sha256":hashlib.sha256(extended.read_bytes()).hexdigest(),
                        "extended_preview_sha256":hashlib.sha256(robust_path.read_bytes()).hexdigest(),
                        "extended_seconds":len(extended_audio)/RATE,"reference_diagnostics":robust_stats["reference_diagnostics"]})
    pairs=[]
    for i,j in itertools.combinations(range(len(VOICES)),2):
        delta=float(np.sqrt(np.mean((converted[i]-converted[j])**2)))
        if not np.isfinite(delta) or delta<.001:raise AssertionError("Duplicate converted voices")
        pairs.append({"a":VOICES[i][0],"b":VOICES[j][0],"reference_cosine":cosine(refs[i],refs[j]),"output_rms_difference":delta})
    if len(available(output))!=len(VOICES):raise AssertionError("Incomplete gallery")
    result={"voices":metrics,"pairs":pairs,"note":"Synthetic reference voices and internal embedding diagnostics; not a naturalness or independent similarity test."}
    (output/"gallery-report.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    (output/"README.txt").write_text("Synthetic eSpeak NG references generated for VoxForge. Previews are real OpenVoice V2 conversions of the same synthetic source utterance. Each voice also has an experimental longer reference containing multiple distinct phrases, and a robust-mode preview. Original previews remain. Labels are descriptive, not calibrated gender or speaker identities. No recorded real-person samples. Experimental; listen before selecting.\n",encoding="utf-8")
    print("GALLERY PASS",json.dumps({"voices":len(metrics),"pairs":len(pairs),"min_pair_rms":min(p["output_rms_difference"] for p in pairs),"metrics":metrics},ensure_ascii=False))
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--models",required=True);p.add_argument("--source",required=True);p.add_argument("--output",required=True)
    a=p.parse_args();generate(a.models,a.source,a.output)
