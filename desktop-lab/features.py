"""Local custom presets and bounded soundboard. No audio devices or third-party imports."""
import array
from collections import deque
from virtual_mic_route import lab_name, lab_pair, confirm_lab_route, virtual_audio_name
import json
import math
import os
from pathlib import Path
import tempfile
import wave

FRAME=480
RATE=48000
MAX_CLIP=RATE*10
MAX_PRESETS=64

def validate_preset(p):
    if not isinstance(p,(list,tuple)) or len(p)!=6:raise ValueError("Invalid preset")
    name,mode,pitch,formant,mix,effect=p
    if not isinstance(name,str) or not name.strip() or len(name)>48 or any(ord(c)<32 for c in name):raise ValueError("Invalid name")
    if type(mode)!=int or not 0<=mode<=13 or type(effect)!=int or not 0<=effect<=14:raise ValueError("Invalid engine/effect")
    for x,lo,hi in ((pitch,-12,12),(formant,-6,6),(mix,0,1)):
        if type(x) not in (int,float) or not math.isfinite(x) or not lo<=x<=hi:raise ValueError("Invalid DSP parameter")
    return (name.strip(),mode,float(pitch),float(formant),float(mix),effect)

def preset_path():
    root=Path(os.environ.get("LOCALAPPDATA",Path.home()/".config"))/"VoxForge"
    return root/"presets.json"

def favorites_path():
    return preset_path().with_name("favorites.json")

def validate_favorites(values):
    if not isinstance(values,(list,set,tuple)) or len(values)>128:
        raise ValueError("Invalid favorites")
    if any(not isinstance(n,str) or not n.strip() or len(n)>48 or any(ord(c)<32 for c in n) for n in values):
        raise ValueError("Invalid favorite name")
    return {n.strip().casefold() for n in values}

def load_favorites(path):
    path=Path(path)
    if not path.exists():return set()
    if path.stat().st_size>32768:raise ValueError("Favorites file too large")
    data=json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data,list):raise ValueError("Invalid favorites list")
    return validate_favorites(data)

def save_favorites(path,values):
    values=validate_favorites(values);path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix=".favorite-",dir=path.parent)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:json.dump(sorted(values),f,ensure_ascii=False)
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def load_presets(path):
    path=Path(path)
    if not path.exists():return []
    if path.stat().st_size>65536:raise ValueError("Preset file too large")
    data=json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data,list) or len(data)>MAX_PRESETS:raise ValueError("Invalid preset list")
    result=[validate_preset(p) for p in data]
    if len({p[0].casefold() for p in result})!=len(result):raise ValueError("Duplicate preset names")
    return result

def save_presets(path,presets):
    path=Path(path)
    values=[validate_preset(p) for p in presets]
    if len(values)>MAX_PRESETS or len({p[0].casefold() for p in values})!=len(values):raise ValueError("Too many or duplicate presets")
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix=".preset-",dir=path.parent)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:
            json.dump(values,f,ensure_ascii=False,indent=2,allow_nan=False)
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

CLIP_RATES=(8000,11025,12000,16000,22050,24000,32000,44100,48000,88200,96000)

def resample_clip(samples,rate,*,cancel=lambda:False):
    """Bounded rational polyphase windowed-sinc resampling, offline only.
    PCM16 in native byte order; phase weights normalized for constant signals.
    48 kHz is a bit-exact bypass. Edge extension avoids a zero-padding click."""
    if type(rate) is not int or rate not in CLIP_RATES or not 0<len(samples)<=rate*10:
        raise ValueError("Invalid clip rate or duration")
    if cancel():raise InterruptedError("Загрузка WAV отменена")
    if rate==RATE:return samples
    divisor=math.gcd(rate,RATE);up=RATE//divisor;down=rate//divisor
    cutoff=.94*min(1.,RATE/rate)
    radius=math.ceil(16/min(1.,RATE/rate))
    phases=[]
    for phase in range(up):
        frac=phase/up;weights=[]
        for k in range(-radius+1,radius+1):
            t=k-frac
            w=.42+.5*math.cos(math.pi*t/radius)+.08*math.cos(2*math.pi*t/radius) if abs(t)<=radius else 0.
            z=cutoff*t
            sinc=math.sin(math.pi*z)/(math.pi*z) if z else 1.
            weights.append(cutoff*sinc*w)
        total=sum(weights);phases.append(tuple(w/total for w in weights))
    count=max(1,(len(samples)*up+down//2)//down)
    padded=array.array("h",[samples[0]])*(radius-1)+samples+array.array("h",[samples[-1]])*radius
    out=array.array("h")
    pos=0
    # Python 3.12 moves the dot product into C; older Python retains the same filter.
    dot=getattr(math,"sumprod",None)
    if dot is None:dot=lambda x,w:sum(v*k for v,k in zip(x,w))
    for i in range(count):
        if i%256==0 and cancel():raise InterruptedError("Загрузка WAV отменена")
        base,phase=divmod(pos,up)
        if base>=len(samples):base=len(samples)-1;phase=0
        value=round(dot(padded[base:base+2*radius],phases[phase]))
        out.append(max(-32768,min(32767,value)))
        pos+=down
    if cancel():raise InterruptedError("Загрузка WAV отменена")
    return out

def load_clip(path,*,cancel=lambda:False):
    if cancel():raise InterruptedError("Загрузка WAV отменена")
    with wave.open(str(path),"rb") as w:
        ch,n,rate=w.getnchannels(),w.getnframes(),w.getframerate()
        if w.getsampwidth()!=2 or ch not in (1,2) or rate not in CLIP_RATES or not 0<n<=rate*10:
            raise ValueError("WAV PCM16, common rates 8–96 kHz, mono/stereo, up to 10 seconds")
        data=w.readframes(n)
        if len(data)!=n*ch*2:raise ValueError("Truncated WAV")
    samples=array.array("h");samples.frombytes(data)
    if __import__("sys").byteorder!="little":samples.byteswap()
    if ch==2:samples=array.array("h",((samples[i]+samples[i+1])//2 for i in range(0,len(samples),2)))
    return resample_clip(samples,rate,cancel=cancel).tobytes()

class Soundboard:
    """UI publishes immutable bytes; only callback thread advances playback."""
    def __init__(self):
        self.command=(None,0.)
        self.active=None;self.position=0
        self.clip_gain=1.
    def play(self,clip,volume=.25):
        if not isinstance(clip,bytes) or not 0<len(clip)<=MAX_CLIP*2 or len(clip)%2:raise ValueError("Invalid clip")
        if type(volume) not in (int,float) or not math.isfinite(volume) or not 0<=volume<=.5:raise ValueError("Invalid volume")
        self.command=(clip,float(volume))
    def stop(self):self.command=(None,0.)
    def mix(self,dest,channels,master_gain=1.):
        command=self.command
        if command is not self.active:
            self.active=command;self.position=0;self.clip_gain=1.
        clip,volume=command
        if clip is None or self.position>=len(clip)//2:return
        if channels not in (1,2) or len(dest)!=FRAME*channels*2:raise ValueError("Invalid output buffer")
        if type(master_gain) not in (int,float) or not math.isfinite(master_gain) or not 0<=master_gain<=1:
            raise ValueError("Invalid master gain")
        volume*=master_gain
        source=memoryview(clip).cast("h")
        out=memoryview(dest).cast("h")
        count=min(FRAME,len(source)-self.position)
        # Compute a shared safe clip gain for the whole block. Only attenuate
        # the added sound, never the main voice or one stereo channel alone.
        # Attack is immediate; recovery is bounded to avoid sudden pumping.
        values=[]
        safe=1.
        for i in range(count):
            pos=self.position+i
            fade=min(1.,(pos+1)/240,(len(source)-pos)/240)
            value=round(source[pos]*volume*fade)
            values.append(value)
            if value:
                for c in range(channels):
                    base=out[i*channels+c]
                    available=32767-base if value>0 else base+32768
                    safe=min(safe,available/abs(value))
        start=min(self.clip_gain,safe)
        end=min(safe,start+0.1)
        for i,value in enumerate(values):
            added=round(value*(start+(end-start)*(i+1)/count))
            for c in range(channels):
                j=i*channels+c
                out[j]+=added
        self.clip_gain=end
        self.position+=count

def blend_pcm16(primary, secondary, percent):
    """Mix two equal-length PCM16 buffers with bounded convex weights."""
    if type(percent) is not int or not 0<=percent<=100:
        raise ValueError("Invalid blend percentage")
    a=memoryview(primary).cast("B").cast("h")
    b=memoryview(secondary).cast("B").cast("h")
    if len(a)!=len(b):raise ValueError("Mismatched audio buffers")
    for i in range(len(a)):
        a[i]=round((a[i]*(100-percent)+b[i]*percent)/100)

def ramp_blend_pcm16(primary, secondary, channels, start, end):
    """Frame-wise convex mix, identical weights on stereo channels."""
    if channels not in (1,2) or any(type(p) is not int or not 0<=p<=100 for p in (start,end)):
        raise ValueError("Invalid ramp")
    a=memoryview(primary).cast("B").cast("h")
    b=memoryview(secondary).cast("B").cast("h")
    if len(a)!=len(b) or len(a)%channels or not len(a):raise ValueError("Mismatched audio buffers")
    if start==end:
        blend_pcm16(primary,secondary,end);return
    frames=len(a)//channels
    for frame in range(frames):
        weight=start+(end-start)*(frame+1)/frames
        for c in range(channels):
            i=frame*channels+c
            a[i]=round((a[i]*(100-weight)+b[i]*weight)/100)

class MonitorBuffer:
    """Bounded single-producer/single-consumer PCM queue. CPython deque operations
    are atomic; only the monitor consumer changes the priming state. Never wait
    for the other audio callback. Independent device clocks may cause drops."""
    def __init__(self,source_channels,channels,capacity=6,prime=2):
        if source_channels not in (1,2) or channels not in (1,2) or not 1<=prime<=capacity<=20:
            raise ValueError("Invalid monitor configuration")
        self.source_channels=source_channels;self.channels=channels
        self.queue=deque(maxlen=capacity);self.prime=prime
        self.ready=False;self.underruns=0;self.overruns=0
        self.silence=bytes(FRAME*channels*2)
    def push(self,source):
        a=memoryview(source).cast("B").cast("h")
        if len(a)!=FRAME*self.source_channels:raise ValueError("Invalid monitor input")
        out=array.array("h")
        for i in range(0,len(a),self.source_channels):
            # Main DSP is dual mono. Average if a stereo soundboard changes this later.
            sample=a[i] if self.source_channels==1 else (a[i]+a[i+1])//2
            value=round(sample*.5)
            out.append(value)
            if self.channels==2:out.append(value)
        if len(self.queue)==self.queue.maxlen:self.overruns+=1
        self.queue.append(out.tobytes())
    def pull(self):
        if not self.ready:
            if len(self.queue)<self.prime:return self.silence
            self.ready=True
        try:return self.queue.popleft()
        except IndexError:
            self.underruns+=1;self.ready=False;return self.silence

def voice_matches(name,query):
    import re
    def normalize(s):
        return re.sub(r"[^\w]+"," ",s.casefold().replace("ё","е")).strip()
    aliases={
        "дарт вейдер":"darth vader star wars",
        "йода":"yoda star wars","бэтмен":"batman",
        "голлум":"gollum lord of the rings","оптимус прайм":"optimus prime transformers",
        "шрек":"shrek","губка боб":"spongebob sponge bob","миньон":"minion",
        "микки маус":"mickey mouse","наруто":"naruto","гоку":"goku",
        "годзе":"gojo","кратос":"kratos","геральт":"geralt witcher",
        "палач рока":"doom slayer","санс":"sans undertale","робот":"robot",
        "глубокий бас":"deep bass","гелий":"helium","эхо":"echo","малая комната":"reverb room"
    }
    value=normalize(name)
    for key,alias in aliases.items():
        if value==key or value.startswith(key+" "):value+=" "+alias;break
    return all(term in value for term in normalize(query).split())

def monitor_choices(rows,input_id,output_id,*,manual=False):
    """Recognized headphones by default. Manual candidates require explicit
    user confirmation; names alone cannot prove a physical headphone route."""
    import re
    source=next((x for x in rows if x[0]==input_id and x[4]>0),None)
    if source is None:return []
    return [r[0] for r in rows if r[0] not in (input_id,output_id) and r[2]==source[2] and r[5]>0
        and not virtual_audio_name(r[1])
        and (manual or any(k in r[1].casefold() for k in ("headphone","headset","наушник","гарнитур")))]

def device_catalog(devices,hosts,defaults=(-1,-1)):
    """Readable audio labels. Never select or open a device implicitly."""
    rows=[];inputs={};outputs={}
    for i,d in enumerate(devices):
        api=int(d["hostapi"])
        if not 0<=api<len(hosts):raise ValueError("Invalid host API")
        name=str(d["name"]);host=str(hosts[api]["name"])
        inc=int(d["max_input_channels"]);out=int(d["max_output_channels"])
        rows.append((i,name,api,host,inc,out))
        label=f"{name} · {host} · #{i}"
        if inc>0:inputs[("Системный · " if i==defaults[0] else "")+label]=i
        if out>0:outputs[("Системный · " if i==defaults[1] else "")+label]=i
    return rows,inputs,outputs

def cable_endpoint(name):
    import re
    m=re.match(r"^\s*(CABLE(?:-[A-D])?)\s+(Input|Output)(?:\s|\(|$)",name,re.I)
    return (m.group(1).upper(),m.group(2).lower()) if m else None

def physical_discord_source(row):
    import re
    return row[4]>0 and not virtual_audio_name(row[1])

def discord_pairs(rows,input_id):
    """Return pairs on one API; never automatically substitute another mic."""
    source=next((x for x in rows if x[0]==input_id and physical_discord_source(x)),None)
    if source is None:return []
    pairs=[]
    for row in rows:
        match=cable_endpoint(row[1])
        if row[0]==input_id or row[2]!=source[2] or row[5]<=0 or not match or match[1]!="input":continue
        peers=[x for x in rows if x[2]==row[2] and x[4]>0 and x[0]!=row[0] and cable_endpoint(x[1])==(match[0],"output")]
        senders=[x for x in rows if x[2]==row[2] and x[5]>0 and cable_endpoint(x[1])==match]
        if len(peers)==1 and len(senders)==1:pairs.append((row[0],peers[0][1]))
    own=lab_pair(rows,input_id)
    if own is not None:pairs.append((own[0][0],own[1][1]))
    return pairs

def discord_output(rows,input_id,preferred_output=None):
    """Offer exactly one matched cable or experimental VoxForge pair on the selected API."""
    pairs=discord_pairs(rows,input_id)
    if preferred_output is not None:
        preferred=[p for p in pairs if p[0]==preferred_output]
        if len(preferred)==1:return preferred[0]
    return pairs[0] if len(pairs)==1 else None

def confirm_cable_route(snapshot,current,input_id,output_id):
    """Validate both cable endpoints and source just before opening a stream.
    Return the Discord microphone name, or None for a non-VB-CABLE route.
    Never silently replace a peer or choose another audio device.
    """
    def find(rows,index):
        matches=[r for r in rows if r[0]==index]
        if len(matches)!=1:raise ValueError("Устройство исчезло или неоднозначно. Обновите список.")
        return matches[0]
    source=find(snapshot,input_id)
    destination=find(snapshot,output_id)
    if find(current,input_id)!=source or find(current,output_id)!=destination:
        raise ValueError("Устройство изменилось. Обновите список и выберите заново.")
    if lab_name(source[1]):raise ValueError("Выберите физический микрофон, а не вход VoxForge.")
    if lab_name(destination[1]):return confirm_lab_route(snapshot,current,input_id,output_id)
    match=cable_endpoint(destination[1])
    if not match:return None
    if match[1]!="input":raise ValueError("Для вывода нужен CABLE Input, не CABLE Output.")
    def peer(rows):
        if not any(o==output_id for o,_ in discord_pairs(rows,input_id)):
            raise ValueError("Пара VB-CABLE неполная или неоднозначная. Обновите устройства и настройте Discord заново.")
        return next(r for r in rows if r[2]==destination[2] and r[4]>0
                    and r[0]!=output_id and cable_endpoint(r[1])==(match[0],"output"))
    old=peer(snapshot)
    new=peer(current)
    if old!=new:
        raise ValueError("Вход Discord изменился. Настройте Discord заново.")
    return new[1]

def check_active_route(snapshot,current,input_id,output_id,expected_peer,monitor_id=None):
    """Revalidate a previously selected virtual route; never switch on failure."""
    if not expected_peer or confirm_cable_route(snapshot,current,input_id,output_id)!=expected_peer:
        raise ValueError("Вход Discord изменился. Остановите LIVE и обновите устройства.")
    if monitor_id is not None:
        before=[r for r in snapshot if r[0]==monitor_id]
        after=[r for r in current if r[0]==monitor_id]
        if len(before)!=1 or before!=after:raise ValueError("Устройство мониторинга изменилось.")

def route_gain_limit(verified_peer):
    """Only a validated virtual endpoint gets unrestricted master gain."""
    return 100 if verified_peer else 25

def discord_diagnostic(rows,input_id):
    """Bounded, actionable explanation. Names are hints, not hardware identity."""
    source=next((x for x in rows if x[0]==input_id),None)
    if source is None or not physical_discord_source(source):
        return "Выберите физический микрофон, а не виртуальный вход."
    endpoints=[r for r in rows if cable_endpoint(r[1]) or lab_name(r[1])]
    if not endpoints:
        return ("VB-CABLE не обнаружен. Для Discord нужен установленный виртуальный кабель "
                "(vb-audio.com/Cable/). Для проверки голоса без кабеля нажмите «Тест голоса».")
    pairs=discord_pairs(rows,input_id)
    if len(pairs)>1:
        return "Найдено несколько пар. Выберите нужный CABLE Input или VoxForge Lab Input в поле «Выход» и повторите настройку."
    alternatives=[r for r in rows if r[0]!=input_id and discord_pairs(rows,r[0])]
    if alternatives:
        names="\n".join(f"• {r[1][:100]} · {r[3][:50]} · #{r[0]}" for r in alternatives[:5])
        return ("На выбранном API нет полной однозначной пары кабеля. "
                "Совместимые входы (выберите вручную):\n"+names+
                ("\n…" if len(alternatives)>5 else ""))
    if any(lab_name(r[1]) for r in endpoints):
        return ("VoxForge Lab: полной однозначной пары WASAPI не найдено. "
                "Проверьте обе стороны экспериментального драйвера; не переключайте физические устройства автоматически.")
    names="\n".join(f"• {r[1][:100]} · {r[3][:50]}" for r in endpoints[:6])
    return ("Обнаружены устройства кабеля, но полной однозначной пары с микрофоном нет. "
            "Проверьте, что CABLE Input и CABLE Output включены в Windows, затем обновите список.\n"+names)


DSP_PROFILES={"fast":{}, "tracked":{4:8,5:9}, "studio":{4:2,5:3}, "balanced":{4:10,5:11}, "ultra":{2:12,3:13,4:12,5:13,6:12,7:13,8:12,9:13,10:12,11:13}}
DSP_MODE_INFO=(("Оригинал",0),("Очистка",10),("Студия",140),("Студия + очистка",150),
               ("Быстрый",50),("Быстрый + очистка",60),("Адаптивный",50),("Адаптивный + очистка",60),
               ("F0",50),("F0 + очистка",60),("Баланс",90),("Баланс + очистка",100),
               ("Минимальная задержка",20),("Минимальная задержка + очистка",30))
def dsp_mode_label(mode):
    if type(mode)!=int or not 0<=mode<len(DSP_MODE_INFO):raise ValueError("Invalid DSP mode")
    name,delay=DSP_MODE_INFO[mode]
    return f"{name} · DSP {delay} мс"

def variant_names_match(original,alternate):
    if (original,alternate)==("Гелий","Гелий · проба"):return True
    return original.endswith(" · стиль") and alternate==original[:-len(" · стиль")]+" · проба"


def character_variant_pair(preset,catalog):
    """Exact built-in pair, original first; never modify the caller’s presets."""
    p=validate_preset(preset)
    by_name={v[0]:validate_preset(v) for v in catalog}
    name=p[0]
    if name in ("Гелий","Гелий · проба"):
        first,second="Гелий","Гелий · проба"
    elif name.endswith((" · стиль"," · проба")):
        key=name.rsplit(" · ",1)[0]
        first,second=key+" · стиль",key+" · проба"
    else:return None
    original,alternate=by_name.get(first),by_name.get(second)
    if (original and alternate and p in (original,alternate) and
        variant_names_match(original[0],alternate[0]) and
        original[1]==alternate[1] and original[2:]!=alternate[2:]):
        return original,alternate
    return None


def tested_profile_hint(preset):
    """Only exact presets with comparatively strong exploratory WER evidence."""
    p=validate_preset(preset)
    if p==("Глубокий бас",4,-5,-3,0,0):return "tracked","По тесту речи: F0"
    if p==("Дарт Вейдер · стиль",4,-7,-3,0,10):return "fast","По тесту речи: быстрый"
    if p==("Гелий",4,10,5.5,0,0):return "fast","Гелий: Ultra хуже в тесте речи"
    if p==("Гелий · проба",4,10,2.5,0,0):return "fast","Пробный Гелий проверен в Быстром"
    return None

def pitch_quality_hint(preset,profile):
    """Two synthetic Russian samples, 2026-12-09; pitch tracking, not speech WER."""
    p=validate_preset(preset)
    difficult={("Глубокий бас",4,-5,-3,0,0),("Великан",4,-9,-5,0,0),
               ("Кратос · стиль",4,-8,-5,0,7),("Демон",4,-8,-4,0,6),
               ("Дарт Вейдер · стиль",4,-7,-3,0,10),("Бэтмен · стиль",4,-5,-4,0,12)}
    if p not in difficult:return None
    if profile=="ultra":return "Точность низкого тона: попробуйте Баланс (90 мс)"
    if profile in ("fast","tracked") and p[0] not in ("Глубокий бас","Дарт Вейдер · стиль"):
        return "Баланс точнее по высоте (синт. тест)"
    return None

def effective_preset(preset,profile="fast"):
    """Existing profiles map ordinary fast presets. Ultra explicitly maps all pitch engines, retaining cleanup."""
    p=validate_preset(preset)
    if profile not in DSP_PROFILES:raise ValueError("Invalid DSP profile")
    return (p[0],DSP_PROFILES[profile].get(p[1],p[1]),*p[2:])

def effective_blend(blend,profile="fast"):
    return None if blend is None else (effective_preset(blend[0],profile),blend[1])

def compatible_blend(primary,blend,profile="fast"):
    if blend is None:return None
    secondary,ratio=blend
    mode=effective_preset(primary,profile)[1]
    if mode not in (2,4,8,10,12) or effective_preset(secondary,profile)[1]!=mode:return None
    if type(ratio)!=int or not 0<=ratio<=100:raise ValueError("Invalid blend ratio")
    return blend

def mixer_candidates(presets,primary,profile="fast"):
    mode=effective_preset(primary,profile)[1]
    if mode not in (2,4,8,10,12):return []
    return [p for p in presets if effective_preset(p,profile)[1]==mode]

def live_voice_choice(current,target,profile="fast"):
    """The active native engine mode is fixed. Other parameters may change at block boundaries."""
    return effective_preset(current,profile)[1]==effective_preset(target,profile)[1]

def route_key(row):
    # Stable identity, never an old PortAudio index.
    _,name,_,host,inc,out=row
    return (name,host,inc,out)

def validate_route(value):
    if not isinstance(value,dict) or set(value)!={"input","output"}:raise ValueError("Invalid saved route")
    result={}
    for side in ("input","output"):
        key=value[side]
        if not isinstance(key,(list,tuple)) or len(key)!=4:raise ValueError("Invalid audio device identity")
        name,host,inc,out=key
        if not all(isinstance(s,str) and 0<len(s)<=512 and not any(ord(c)<32 for c in s) for s in (name,host)):raise ValueError("Invalid device name")
        if not all(type(n)==int and 0<=n<=1024 for n in (inc,out)):raise ValueError("Invalid device channels")
        if (inc if side=="input" else out)<=0:raise ValueError("Invalid device direction")
        result[side]=tuple(key)
    if result["input"][1]!=result["output"][1] or result["input"]==result["output"]:raise ValueError("Incompatible route")
    return result

def resolve_route(rows,value):
    if value is None:return None
    keys=validate_route(value)
    matches=[[r[0] for r in rows if route_key(r)==keys[side]] for side in ("input","output")]
    if any(len(m)!=1 for m in matches) or matches[0][0]==matches[1][0]:return None
    a,b=(next(r for r in rows if r[0]==m[0]) for m in matches)
    return (a[0],b[0]) if a[2]==b[2] else None

def route_path():
    return preset_path().with_name("audio-route.json")

def load_route(path):
    path=Path(path)
    if not path.exists():return None
    if path.stat().st_size>8192:raise ValueError("Saved route too large")
    return validate_route(json.loads(path.read_text(encoding="utf-8")))

def save_route(path,value):
    values=validate_route(value);path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix=".route-",dir=path.parent)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as out:json.dump(values,out,ensure_ascii=False)
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
