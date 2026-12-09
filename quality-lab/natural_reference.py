"""Prepare one optional natural-synthesis reference; exact prior QA fixtures only."""
import argparse, hashlib, json, wave
from pathlib import Path
import numpy as np

RATE=22050
REVISION='664c651454f055ed34bd83f09e024ffbc0da09ac'
MODEL_SHA='f073356ebc4bd0f80c5af58df2953a5988bd5bdab1eb38635ce960b071fbefcb'
ARTIFACT=16275366804
PINS={
 'PIPER_MODEL_CARD.txt':'56440cd6a7f0789669f53989b1c0ea244e335c2533fdb1fa8bac60e57205908e',
 'quality-piper.json':'af40ed367b2946f58b6eb2f0631f0a0f4cd0b7d4d8bc6d17e691d42961491dbf',
 'source-0.wav':'5aa4b49180c9562e11f814ddb6122f9412380e1230e0c652acc01f74acbe59bf',
 'source-1.wav':'acf2bf9b94cd59396db2561e1c3efcfbcec4ef216c701ac06493f6212ff96be2',
 'source-2.wav':'04996a09a6223313c5d90347eb5f53cc70d612d660f90286a3419b417f3b5a95',
}

def sha(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def read_pcm(path):
    with wave.open(str(path),'rb') as f:
        if (f.getnchannels(),f.getsampwidth(),f.getframerate())!=(1,2,RATE) or not RATE<=f.getnframes()<=20*RATE:
            raise ValueError('Invalid PCM fixture')
        n=f.getnframes();data=f.readframes(n)
    if len(data)!=2*n:raise ValueError('Truncated PCM')
    x=np.frombuffer(data,dtype='<i2').astype(np.float32)/32768
    if np.sqrt(np.mean(x*x))<.008 or np.mean(np.abs(x)>=32760/32768)>.001:
        raise ValueError('Quiet or clipped fixture')
    return x

def write_pcm(path,x):
    if x.ndim!=1 or not RATE<=len(x)<=20*RATE or not np.isfinite(x).all() or np.max(np.abs(x))>.981:
        raise ValueError('Invalid output')
    with wave.open(str(path),'wb') as f:
        f.setparams((1,2,RATE,0,'NONE','not compressed'))
        f.writeframes(np.rint(x*32767).astype('<i2').tobytes())

def build(source,output):
    source=Path(source);output=Path(output)
    for name,pin in PINS.items():
        p=source/name
        if p.is_symlink() or not p.is_file() or p.stat().st_size>500_000 or sha(p)!=pin:raise ValueError('Fixture integrity: '+name)
    card=(source/'PIPER_MODEL_CARD.txt').read_text(encoding='utf-8')
    meta=json.loads((source/'quality-piper.json').read_text(encoding='utf-8'))
    if '* License: CC0' not in card or meta['piper_revision']!=REVISION or meta['piper_sha256']!=MODEL_SHA:
        raise ValueError('Unexpected license or model')
    x,y,test=[read_pcm(source/f'source-{i}.wav') for i in range(3)]
    # Peak headroom and 100 ms gap, no pitch shift, compression or artificial speaker claim.
    ref=np.concatenate((x,np.zeros(RATE//10,np.float32),y))
    ref*=min(1.,.90/float(np.max(np.abs(ref))))
    test*=min(1.,.90/float(np.max(np.abs(test))))
    output.mkdir(parents=True,exist_ok=False)
    write_pcm(output/'Narrator-reference.wav',ref)
    write_pcm(output/'Narrator-heldout.wav',test)
    (output/'PIPER_MODEL_CARD.txt').write_text(card,encoding='utf-8')
    report={'scope':'Optional synthetic reference candidate, not a quality-approved stock replacement',
            'source_artifact':ARTIFACT,'source_run':48288195390,'model_revision':REVISION,'model_sha256':MODEL_SHA,
            'dataset_license':'CC0','model_source':'https://huggingface.co/rhasspy/piper-voices/tree/'+REVISION+'/ru/ru_RU/dmitri/medium',
            'input_sha256':PINS,'reference_seconds':len(ref)/RATE,'heldout_seconds':len(test)/RATE,
            'reference_peak':float(np.max(np.abs(ref))),'reference_rms':float(np.sqrt(np.mean(ref*ref))),
            'reference_sha256':sha(output/'Narrator-reference.wav'),'heldout_sha256':sha(output/'Narrator-heldout.wav')}
    (output/'manifest.json').write_text(json.dumps(report,indent=2,allow_nan=False),encoding='utf-8')
    (output/'README.txt').write_text('Neural Studio: select Narrator-reference.wav as a custom synthetic voice reference. Compare the same input with the bundled Narrator. The heldout WAV is evaluation-only, not part of the reference. Candidate only; naturalness and conversion quality are not yet verified. Piper Dmitri dataset: CC0 (see MODEL_CARD); no Piper model weights included.\n',encoding='utf-8')
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('source',type=Path);p.add_argument('output',type=Path)
    a=p.parse_args();print(json.dumps(build(a.source,a.output),indent=2))
