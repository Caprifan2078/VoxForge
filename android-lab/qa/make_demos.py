import array, pathlib, subprocess, sys, wave
renderer, source, output=sys.argv[1:]
dest=pathlib.Path(output);dest.mkdir(parents=True,exist_ok=True)
with wave.open(source,'rb') as w:
    assert (w.getframerate(),w.getnchannels(),w.getsampwidth())==(48000,1,2)
    raw=w.readframes(w.getnframes())
n=len(raw)//2
padded=raw+b'\0'*(2*((-n)%480+24000))
src=dest/'input.pcm';tmp=dest/'result.pcm';src.write_bytes(padded)
voices=[["original",0,0,0,0,0],["clear",1,0,0,100,0],["bass",5,-5,-3,75,0],["narrator",5,-2,-2,65,0],["giant",5,-9,-5,50,0],["hero",5,2,-1,65,0],["light",5,4,2,70,0],["cartoon",5,9,5,50,0],["goblin",5,6,-3,50,0],["robot",5,-2,-1,60,1],["radio",5,0,0,50,2],["digital",5,3,1,50,3]]
for name,mode,pitch,formant,mix,fx in voices:
    delay=int(subprocess.check_output([renderer,str(mode),str(pitch),str(formant),str(mix/100),str(src),str(tmp),str(fx)],text=True))
    data=tmp.read_bytes()[delay*2:(delay+n)*2]
    assert len(data)==n*2 and any(data),name
    with wave.open(str(dest/(name+'.wav')),'wb') as w:
        w.setparams((1,2,48000,0,'NONE','not compressed'));w.writeframes(data)
src.unlink();tmp.unlink()
print('Generated',len(voices),'actual DSP preview WAVs')
