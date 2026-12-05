import array, pathlib, subprocess, sys, wave, re
renderer, source, output=sys.argv[1:]
dest=pathlib.Path(output);dest.mkdir(parents=True,exist_ok=True)
with wave.open(source,'rb') as w:
    assert (w.getframerate(),w.getnchannels(),w.getsampwidth())==(48000,1,2)
    raw=w.readframes(w.getnframes())
n=len(raw)//2
padded=raw+b'\0'*(2*((-n)%480+24000))
src=dest/'input.pcm';tmp=dest/'result.pcm';src.write_bytes(padded)
from voice_catalog_fixture import voices as read_voices
voices=read_voices()
for name,mode,pitch,formant,mix,fx in voices:
    delay=int(subprocess.check_output([renderer,str(mode),str(pitch),str(formant),str(mix/100),str(src),str(tmp),str(fx)],text=True))
    data=tmp.read_bytes()[delay*2:(delay+n)*2]
    assert len(data)==n*2 and any(data),name
    with wave.open(str(dest/(name+'.wav')),'wb') as w:
        w.setparams((1,2,48000,0,'NONE','not compressed'));w.writeframes(data)
assert len({(dest/(v[0]+'.wav')).read_bytes() for v in voices})==len(voices),'identical previews'
src.unlink();tmp.unlink()
print('Generated',len(voices),'actual DSP preview WAVs')
