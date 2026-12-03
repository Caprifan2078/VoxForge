"""Objective synthetic harmonic pitch-shift comparison, not a human listening score."""
import array, json, math, pathlib, subprocess, sys
renderer, target = sys.argv[1:]
out=pathlib.Path(target);out.mkdir(parents=True,exist_ok=True)
rate=48000
def rms(x):return math.sqrt(sum(v*v for v in x)/max(1,len(x)))
def power(x,hz):
    w=2*math.pi*hz/rate
    re=sum(v*math.cos(w*i) for i,v in enumerate(x))
    im=sum(v*math.sin(w*i) for i,v in enumerate(x))
    return math.hypot(re,im)*2/len(x)
def envelope(freq):
    return sum(a*math.exp(-.5*((freq-c)/b)**2) for c,b,a in [(600,130,1),(1350,180,.7),(2500,240,.42)])+.025
rows=[]
for f0 in (100,160,240,320):
    harmonics=[(f0*h,envelope(f0*h)/math.sqrt(h)) for h in range(1,1+4000//f0)]
    samples=[sum(a*math.sin(2*math.pi*freq*i/rate) for freq,a in harmonics) for i in range(rate*2)]
    scale=18000/max(abs(v) for v in samples)
    pcm=array.array('h',(round(v*scale) for v in samples));pcm.extend([0]*12000)
    src=out/'in.pcm';dst=out/'out.pcm';src.write_bytes(pcm.tobytes())
    for shift in (-5,5):
        dstf=f0*2**(shift/12)
        for mode in (4,6,8):
            delay=int(subprocess.check_output([renderer,str(mode),str(shift),'0','0',str(src),str(dst)],text=True))
            data=array.array('h');data.frombytes(dst.read_bytes())
            y=data[delay+rate//2:delay+rate//2+9600]
            assert len(y)==9600 and rms(y)>20
            # Compare fundamental vs original and normalized harmonic envelope, at shifted frequencies.
            hs=list(range(1,1+int(3800/dstf)))
            actual=[max(1,power(y,dstf*h)) for h in hs]
            ideal=[envelope(dstf*h)/math.sqrt(h) for h in hs]
            al=sum(math.log(a) for a in actual)/len(hs); il=sum(math.log(a) for a in ideal)/len(hs)
            error=math.sqrt(sum((20/math.log(10)*(math.log(a)-al-math.log(b)+il))**2 for a,b in zip(actual,ideal))/len(hs))
            rows.append(dict(input_hz=f0,pitch=shift,mode={4:'fixed',6:'adaptive',8:'tracked'}[mode],envelope_rmse_db=round(error,3),rms=round(rms(y),3),declared_delay_ms=delay/48))
src.unlink();dst.unlink()
(out/'adaptive.json').write_text(json.dumps(rows,indent=2))
for mode in ('fixed','adaptive','tracked'):
    selected=[r['envelope_rmse_db'] for r in rows if r['mode']==mode]
    print(mode,'mean synthetic harmonic envelope RMSE dB',round(sum(selected)/len(selected),3))
print('24 fixed/adaptive/tracked synthetic render cases completed; lower error is better for this fixture only')
