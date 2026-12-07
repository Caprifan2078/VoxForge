"""Explicit synthetic end-to-end probe for a future VoxForge virtual endpoint.
No default device, no physical microphone, no audio file or telemetry. Requires
an already installed lab driver. Device labels are hints, not authentication.
"""
import argparse
import json
import threading
import numpy as np

RATE=48000
BLOCK=480
LEAD=RATE//2
MARK=RATE//2
TOTAL=RATE*5//2
MAX_LAG=RATE//2


def signal():
    rng=np.random.default_rng(742)
    marker=np.empty((MARK,2),dtype=np.int16)
    kernel=np.hanning(17);kernel/=kernel.sum()
    for ch in range(2):
        x=np.convolve(rng.standard_normal(MARK),kernel,mode='same')
        marker[:,ch]=np.rint(x/max(abs(x))*2800).astype(np.int16)
    out=np.zeros((TOTAL,2),dtype=np.int16)
    out[LEAD:LEAD+MARK]=marker
    return out


def correlate(x,ref):
    x=x.astype(np.float64);ref=ref.astype(np.float64)
    size=1<<(len(x)+len(ref)-1).bit_length()
    dot=np.fft.irfft(np.fft.rfft(x,size)*np.conj(np.fft.rfft(ref,size)),size)[LEAD:LEAD+MAX_LAG+1]
    c=np.r_[0.,np.cumsum(x*x)]
    energy=c[LEAD+MARK:LEAD+MAX_LAG+MARK+1]-c[LEAD:LEAD+MAX_LAG+1]
    ref_energy=float(ref@ref)
    denom=np.sqrt(np.maximum(0.,energy)*ref_energy)
    corr=np.divide(dot,denom,out=np.zeros_like(dot),where=denom>1.)
    k=int(np.argmax(abs(corr)))
    return float(corr[k]),k,float(dot[k]/ref_energy)


def evaluate(recorded):
    if not isinstance(recorded,np.ndarray) or recorded.shape!=(TOTAL,2) or recorded.dtype!=np.int16:
        raise ValueError('Expected exact stereo PCM16 probe length')
    ref=signal()[LEAD:LEAD+MARK]
    channels=[]
    for ch in range(2):
        corr,lag,gain=correlate(recorded[:,ch],ref[:,ch])
        cross,_,_=correlate(recorded[:,ch],ref[:,1-ch])
        channels.append({'correlation':corr,'cross_correlation':abs(cross),'lag_ms':lag*1000/RATE,'gain':gain})
    # Refuse unexpected prior audio and clipping, not only incorrect marker.
    before=int(np.max(np.abs(recorded[:LEAD-2*BLOCK].astype(np.int32))))
    peak=int(np.max(np.abs(recorded.astype(np.int32))))
    ok=(before<=128 and peak<32767 and
        all(c['correlation']>=.75 and c['cross_correlation']<.30 and .05<=c['gain']<=2 for c in channels) and
        abs(channels[0]['lag_ms']-channels[1]['lag_ms'])<=2)
    return {'pass':bool(ok),'channels':channels,'leading_peak':before,'peak':peak,
            'measurement':'callback-aligned synthetic route; not physical microphone latency'}


def catalog(audio):
    hosts=audio.query_hostapis();rows=[]
    for i,d in enumerate(audio.query_devices()):
        host=str(hosts[d['hostapi']]['name']);name=str(d['name'])
        if 'wasapi' not in host.casefold() or 'voxforge' not in name.casefold():continue
        rows.append((i,name,host,int(d['max_input_channels']),int(d['max_output_channels'])))
    return rows


def select(rows,inp,out):
    def get(index):
        found=[r for r in rows if r[0]==index]
        if len(found)!=1:raise ValueError('Lab endpoint absent or ambiguous')
        return found[0]
    a,b=get(inp),get(out)
    if inp==out or a[2]!=b[2] or a[3]<2 or b[4]<2 or 'voxforge lab microphone' not in a[1].casefold() or 'voxforge lab input' not in b[1].casefold():
        raise ValueError('Only distinct explicitly named VoxForge lab capture/render endpoints are accepted')
    return a,b


def run(audio,inp,out):
    selected=select(catalog(audio),inp,out)
    audio.check_input_settings(device=inp,channels=2,dtype='int16',samplerate=RATE)
    audio.check_output_settings(device=out,channels=2,dtype='int16',samplerate=RATE)
    if select(catalog(audio),inp,out)!=selected:raise RuntimeError('Endpoint changed before opening')
    payload=signal().astype('<i2').tobytes();recorded=bytearray(len(payload))
    done=threading.Event();position=0;fault=[]
    silence=bytes(BLOCK*4)
    def callback(indata,outdata,frames,timing,status):
        nonlocal position
        if frames!=BLOCK or len(indata)!=BLOCK*4 or len(outdata)!=BLOCK*4 or status:
            outdata[:]=bytes(len(outdata));fault.append('Audio block size or xrun');done.set();raise audio.CallbackAbort
        if position+BLOCK*4>len(payload):
            outdata[:]=silence;fault.append('Unexpected callback after completion');done.set();raise audio.CallbackAbort
        end=position+BLOCK*4
        outdata[:]=payload[position:end];recorded[position:end]=indata;position=end
        if position==len(payload):raise audio.CallbackStop
    with audio.RawStream(device=(inp,out),channels=(2,2),dtype='int16',samplerate=RATE,blocksize=BLOCK,
                         latency='low',callback=callback,finished_callback=done.set):
        if not done.wait(8):raise TimeoutError('No completed virtual audio stream')
    if fault or position!=len(payload):raise RuntimeError(fault[0] if fault else 'Incomplete virtual audio stream')
    return evaluate(np.frombuffer(recorded,dtype='<i2').reshape(TOTAL,2))


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--list',action='store_true')
    p.add_argument('--input',type=int);p.add_argument('--output',type=int)
    p.add_argument('--confirm-virtual-only',action='store_true');args=p.parse_args()
    import sounddevice as sd
    if args.list:
        print(json.dumps(catalog(sd),ensure_ascii=False));return 0
    if args.input is None or args.output is None or not args.confirm_virtual_only:
        p.error('Explicit lab device indices and --confirm-virtual-only required; use --list first')
    report=run(sd,args.input,args.output);print(json.dumps(report,indent=2));return 0 if report['pass'] else 1

if __name__=='__main__':raise SystemExit(main())
