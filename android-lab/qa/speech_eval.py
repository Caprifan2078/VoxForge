"""Deterministic synthetic speech evaluation, not a human listening score."""
import argparse
import array
import json
import math
import pathlib
import random
import subprocess
import sys
import wave

RATE, FRAME = 48000, 480
def read_wav(path):
    with wave.open(str(path), "rb") as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (RATE, 1, 2)
        a = array.array("h")
        a.frombytes(w.readframes(w.getnframes()))
    if sys.byteorder != "little":
        a.byteswap()
    return a
def write_wav(path, samples):
    a = array.array("h", samples)
    if sys.byteorder != "little":
        a.byteswap()
    with wave.open(str(path), "wb") as w:
        w.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        w.writeframes(a.tobytes())
def sisdr(ref, estimate):
    dot = sum(x*y for x,y in zip(ref, estimate))
    power = sum(x*x for x in ref)
    alpha = dot / max(power, 1)
    target = alpha*alpha*power
    error = sum((y-alpha*x)**2 for x,y in zip(ref,estimate))
    return round(10*math.log10(max(target,1)/max(error,1)), 3)
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("renderer")
    parser.add_argument("input")
    parser.add_argument("output")
    args = parser.parse_args()
    out = pathlib.Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    ref = read_wav(args.input)
    if not ref or len(ref)>RATE*60:
        raise ValueError("expected 0–60 seconds of speech")
    rng = random.Random(72)
    # Headroom prevents clipping from contaminating the comparison.
    clean = [round(x*0.55) for x in ref]
    noisy = [round(x+rng.gauss(0,600)+350*math.sin(2*math.pi*120*i/RATE))
             for i,x in enumerate(clean)]
    noisy = [max(-32768,min(32767,x)) for x in noisy]
    write_wav(out/"01_clean.wav", clean)
    write_wav(out/"02_noisy.wav", noisy)
    padded = array.array("h",noisy+[0]*(RATE//2))
    padded.extend([0]*((-len(padded))%FRAME))
    if sys.byteorder!="little":
        padded.byteswap()
    raw = out/"input.pcm"
    raw.write_bytes(padded.tobytes())
    metrics = {"material":"espeak-ng synthesized Russian; deterministic Gaussian noise + 120 Hz hum",
               "input_si_sdr_db":sisdr(clean,noisy),"modes":{}}
    for name,mode,pitch,formants,mix in [
        ("03_noise_full",1,0,0,1),("04_noise_half",1,0,0,.5),
        ("05_pitch_fast",4,-5,0,1),("06_hybrid_fast",5,-5,-2,1),
        ("07_hybrid_studio",3,-5,-2,1)]:
        processed=out/"result.pcm"
        delay=int(subprocess.check_output([args.renderer,str(mode),str(pitch),str(formants),str(mix),str(raw),str(processed)],text=True).strip())
        data=array.array("h")
        data.frombytes(processed.read_bytes())
        if sys.byteorder!="little":data.byteswap()
        aligned=data[delay:delay+len(clean)]
        assert len(aligned)==len(clean) and any(aligned), name
        write_wav(out/(name+".wav"),aligned)
        row={"declared_delay_ms":delay/RATE*1000,"output_samples":len(aligned)}
        if pitch==0: row["si_sdr_db"]=sisdr(clean,aligned)
        metrics["modes"][name]=row
        processed.unlink()
    raw.unlink()
    (out/"metrics.json").write_text(json.dumps(metrics,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(metrics,ensure_ascii=False))
if __name__=="__main__":
    main()
