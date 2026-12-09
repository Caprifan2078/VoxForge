// Explicit, local three-second microphone audition. No files or network.
// Uses shared WASAPI on an exact active capture GUID, never a default input.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <mmdeviceapi.h>
#include <audioclient.h>
#include <mmreg.h>
#include <propsys.h>
#include <propvarutil.h>
#include <mmsystem.h>
#include <shellapi.h>
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <memory>
#include <vector>
#include <cwchar>
#include <cstdio>

namespace {
template<class T>struct Release {void operator()(T* p)const{if(p)p->Release();}};
template<class T>using Com=std::unique_ptr<T,Release<T>>;
struct TaskFree {void operator()(void* p)const{CoTaskMemFree(p);}};
struct Apartment {
    HRESULT hr=CoInitializeEx(nullptr,COINIT_MULTITHREADED);
    ~Apartment(){if(SUCCEEDED(hr))CoUninitialize();}
};
struct Variant {PROPVARIANT v;Variant(){PropVariantInit(&v);}~Variant(){PropVariantClear(&v);}};
constexpr PROPERTYKEY endpointGuid={{0x1da5d803,0xd492,0x4edd,{0x8c,0x23,0xe0,0xc0,0xff,0xee,0x7f,0x0e}},4};
constexpr GUID pcm={1,0,0x0010,{0x80,0,0,0xaa,0x00,0x38,0x9b,0x71}};
constexpr GUID ieee={3,0,0x0010,{0x80,0,0,0xaa,0x00,0x38,0x9b,0x71}};
bool supportedRate(unsigned rate){return rate==16000||rate==24000||rate==32000||rate==44100||rate==48000||rate==88200||rate==96000;}
bool parseGuid(const wchar_t* text,GUID& out){
    return text&&std::wcslen(text)==38&&text[0]==L'{'&&text[37]==L'}'&&
        SUCCEEDED(CLSIDFromString(text,&out))&&!IsEqualGUID(out,GUID_NULL);
}
struct Format {unsigned rate=0,channels=0,bytes=0;bool floating=false;};
bool format(const WAVEFORMATEX* f,Format& out){
    if(!f||!supportedRate(f->nSamplesPerSec)||(f->nChannels!=1&&f->nChannels!=2)||
        (f->wBitsPerSample!=16&&f->wBitsPerSample!=24&&f->wBitsPerSample!=32)||f->nBlockAlign!=f->nChannels*f->wBitsPerSample/8||
        f->nAvgBytesPerSec!=f->nSamplesPerSec*f->nBlockAlign)return false;
    bool fl=f->wFormatTag==WAVE_FORMAT_IEEE_FLOAT;
    bool integer=f->wFormatTag==WAVE_FORMAT_PCM;
    if(f->wFormatTag==WAVE_FORMAT_EXTENSIBLE){
        if(f->cbSize<22)return false;
        auto* e=reinterpret_cast<const WAVEFORMATEXTENSIBLE*>(f);
        fl=IsEqualGUID(e->SubFormat,ieee);integer=IsEqualGUID(e->SubFormat,pcm);
        const unsigned valid=e->Samples.wValidBitsPerSample;
        if(valid<16||valid>f->wBitsPerSample||(fl&&valid!=32))return false;
    }
    if(!((fl&&f->wBitsPerSample==32)||(integer&&(f->wBitsPerSample==16||f->wBitsPerSample==24||f->wBitsPerSample==32))))return false;
    out={f->nSamplesPerSec,f->nChannels,unsigned(f->wBitsPerSample/8),fl};return true;
}
bool sample(const BYTE* p,const Format& f,std::int16_t& out){
    if(f.floating){
        float x;std::memcpy(&x,p,4);
        if(!std::isfinite(x))return false;
        out=static_cast<std::int16_t>(std::lrint(std::clamp(x*32768.f,-32768.f,32767.f)));
    }else if(f.bytes==2)std::memcpy(&out,p,2);
    else if(f.bytes==3){
        // PCM24 and PCM32 valid-bit payloads are left-aligned. Keep the
        // upper signed 16 bits without signed shift or sign-extension UB.
        const std::uint16_t high=std::uint16_t(p[1])|(std::uint16_t(p[2])<<8);
        std::memcpy(&out,&high,2);
    }else{
        const std::uint16_t high=std::uint16_t(p[2])|(std::uint16_t(p[3])<<8);
        std::memcpy(&out,&high,2);
    }
    return true;
}
struct Clip {
    std::vector<std::int16_t> pcm;
    ~Clip(){if(!pcm.empty())SecureZeroMemory(pcm.data(),pcm.size()*sizeof(pcm[0]));}
};
// Playback-only attenuation: preserve measured capture level, never normalize
// quiet input upward. Both channels receive the same frame-aligned envelope.
bool attenuateAudition(std::vector<std::int16_t>& pcm,unsigned rate,unsigned channels){
    if(!supportedRate(rate)||(channels!=1&&channels!=2)||pcm.empty()||pcm.size()%channels)return false;
    const std::size_t frames=pcm.size()/channels;
    if(frames>3u*rate)return false;
    const std::size_t ramp=std::max<std::size_t>(1,rate/100);
    for(std::size_t i=0;i<frames;++i){
        const std::size_t edge=std::min({i,frames-1-i,ramp});
        for(unsigned c=0;c<channels;++c){
            // Signed division truncates toward zero: |PCM| never increases.
            const std::int64_t scaled=std::int64_t(pcm[i*channels+c])*std::int64_t(edge);
            pcm[i*channels+c]=static_cast<std::int16_t>(scaled/std::int64_t(4*ramp));
        }
    }
    return true;
}
struct Wave {
    std::vector<BYTE> bytes;
    ~Wave(){if(!bytes.empty())SecureZeroMemory(bytes.data(),bytes.size());}
};
void put(Wave& w,unsigned v,unsigned n){for(unsigned i=0;i<n;++i)w.bytes.push_back(BYTE(v>>(8*i)));}
void tag(Wave& w,const char* s){w.bytes.insert(w.bytes.end(),s,s+4);}
void wav(Wave& w,const Clip& clip,const Format& f){
    const unsigned size=static_cast<unsigned>(clip.pcm.size()*2);
    w.bytes.reserve(44+size);
    tag(w,"RIFF");put(w,size+36,4);tag(w,"WAVE");tag(w,"fmt ");put(w,16,4);
    put(w,1,2);put(w,f.channels,2);put(w,f.rate,4);put(w,f.rate*f.channels*2,4);
    put(w,f.channels*2,2);put(w,16,2);tag(w,"data");put(w,size,4);
    for(auto x:clip.pcm)put(w,static_cast<std::uint16_t>(x),2);
}
bool active(IMMDevice* d){DWORD state=0;return d&&SUCCEEDED(d->GetState(&state))&&state==DEVICE_STATE_ACTIVE;}
bool matches(IMMDevice* d,const GUID& g){
    IPropertyStore* raw=nullptr;
    auto hr=d->OpenPropertyStore(STGM_READ,&raw);Com<IPropertyStore> store(raw);
    Variant value;GUID read{};
    return SUCCEEDED(hr)&&store&&SUCCEEDED(store->GetValue(endpointGuid,&value.v))&&
        value.v.vt==VT_LPWSTR&&parseGuid(value.v.pwszVal,read)&&IsEqualGUID(read,g);
}
Com<IMMDevice> find(const GUID& g){
    IMMDeviceEnumerator* raw=nullptr;
    auto hr=CoCreateInstance(__uuidof(MMDeviceEnumerator),nullptr,CLSCTX_INPROC_SERVER,__uuidof(IMMDeviceEnumerator),reinterpret_cast<void**>(&raw));
    Com<IMMDeviceEnumerator> en(raw);
    if(FAILED(hr)||!en)return {};
    IMMDeviceCollection* collRaw=nullptr;
    hr=en->EnumAudioEndpoints(eCapture,DEVICE_STATE_ACTIVE,&collRaw);
    Com<IMMDeviceCollection> coll(collRaw);
    UINT count=0;if(FAILED(hr)||!coll||FAILED(coll->GetCount(&count))||count>4096)return {};
    Com<IMMDevice> selected;
    for(UINT i=0;i<count;++i){
        IMMDevice* item=nullptr;
        if(FAILED(coll->Item(i,&item)))return {};
        Com<IMMDevice> device(item);
        if(active(device.get())&&matches(device.get(),g)){
            if(selected)return {};selected=std::move(device);
        }
    }
    return selected;
}
struct Stop {IAudioClient* client=nullptr;bool started=false;~Stop(){if(started)client->Stop();}};
bool record(IMMDevice* device,const GUID& guid,Clip& clip,Format& f,bool communications){
    if(!active(device)||!matches(device,guid))return false;
    IAudioClient* raw=nullptr;
    auto hr=device->Activate(__uuidof(IAudioClient),CLSCTX_INPROC_SERVER,nullptr,reinterpret_cast<void**>(&raw));
    Com<IAudioClient> client(raw);if(FAILED(hr)||!client)return false;
    if(communications){
        IAudioClient2* advancedRaw=nullptr;
        hr=client->QueryInterface(__uuidof(IAudioClient2),reinterpret_cast<void**>(&advancedRaw));
        Com<IAudioClient2> advanced(advancedRaw);
        if(FAILED(hr)||!advanced)return false;
        AudioClientProperties props{};
        props.cbSize=sizeof(props);props.bIsOffload=FALSE;
        props.eCategory=AudioCategory_Communications;props.Options=AUDCLNT_STREAMOPTIONS_NONE;
        if(FAILED(advanced->SetClientProperties(&props)))return false;
    }
    WAVEFORMATEX* fmt=nullptr;
    hr=client->GetMixFormat(&fmt);
    std::unique_ptr<WAVEFORMATEX,TaskFree> owner(fmt);
    if(FAILED(hr)||!format(fmt,f))return false;
    // No RAW flag, no loopback, no default endpoint changes.
    hr=client->Initialize(AUDCLNT_SHAREMODE_SHARED,AUDCLNT_STREAMFLAGS_NOPERSIST,2000000,0,fmt,nullptr);
    if(FAILED(hr))return false;
    IAudioCaptureClient* captureRaw=nullptr;
    hr=client->GetService(__uuidof(IAudioCaptureClient),reinterpret_cast<void**>(&captureRaw));
    Com<IAudioCaptureClient> cap(captureRaw);if(FAILED(hr)||!cap)return false;
    const unsigned target=f.rate*3;
    clip.pcm.assign(target*f.channels,0);
    if(!active(device)||!matches(device,guid)||FAILED(client->Start()))return false;
    Stop stop{client.get(),true};
    const ULONGLONG start=GetTickCount64();
    unsigned frames=0;
    while(frames<target&&GetTickCount64()-start<8000){
        UINT n=0;if(FAILED(cap->GetNextPacketSize(&n)))return false;
        if(!n){Sleep(5);continue;}
        BYTE* data=nullptr;DWORD flags=0;UINT got=0;
        if(FAILED(cap->GetBuffer(&data,&got,&flags,nullptr,nullptr)))return false;
        bool ok=got>0&&got<=f.rate&&(!(flags&AUDCLNT_BUFFERFLAGS_DATA_DISCONTINUITY)||frames==0)&&
            ((flags&AUDCLNT_BUFFERFLAGS_SILENT)||data);
        unsigned take=std::min(got,target-frames);
        if(ok&&!(flags&AUDCLNT_BUFFERFLAGS_SILENT)){
            for(unsigned i=0;i<take*f.channels;++i)
                if(!sample(data+i*f.bytes,f,clip.pcm[frames*f.channels+i])){ok=false;break;}
        }
        if(FAILED(cap->ReleaseBuffer(got))||!ok)return false;
        frames+=take;
    }
    if(FAILED(client->Stop()))return false;
    stop.started=false;
    return frames==target&&active(device)&&matches(device,guid);
}
bool selftest(){
    GUID g{};if(!parseGuid(L"{12345678-abcd-4321-abcd-1234567890ab}",g)||parseGuid(L"all",g)||parseGuid(L"{00000000-0000-0000-0000-000000000000}",g))return false;
    WAVEFORMATEXTENSIBLE e{};auto& f=e.Format;
    f.wFormatTag=WAVE_FORMAT_EXTENSIBLE;f.nChannels=2;f.nSamplesPerSec=44100;
    f.nBlockAlign=8;f.nAvgBytesPerSec=352800;f.wBitsPerSample=32;f.cbSize=22;
    e.Samples.wValidBitsPerSample=32;e.SubFormat=ieee;Format parsed;
    if(!format(&f,parsed)||parsed.rate!=44100||parsed.channels!=2||!parsed.floating)return false;
    f.cbSize=0;if(format(&f,parsed))return false;f.cbSize=22;
    f.nSamplesPerSec=22050;if(format(&f,parsed))return false;f.nSamplesPerSec=44100;
    float x=1.5f;std::int16_t y=0;if(!sample(reinterpret_cast<BYTE*>(&x),parsed,y)||y!=32767)return false;
    x=std::nanf("");if(sample(reinterpret_cast<BYTE*>(&x),parsed,y))return false;
    WAVEFORMATEXTENSIBLE integer{};auto& pf=integer.Format;
    pf.wFormatTag=WAVE_FORMAT_EXTENSIBLE;pf.nChannels=1;pf.nSamplesPerSec=48000;
    pf.nBlockAlign=3;pf.nAvgBytesPerSec=144000;pf.wBitsPerSample=24;pf.cbSize=22;
    integer.Samples.wValidBitsPerSample=24;integer.SubFormat=pcm;
    Format intFormat;if(!format(&pf,intFormat)||intFormat.bytes!=3||intFormat.floating)return false;
    BYTE pos[]={255,255,127},neg[]={0,0,128},minusOne[]={255,255,255};
    if(!sample(pos,intFormat,y)||y!=32767||!sample(neg,intFormat,y)||y!=-32768||
        !sample(minusOne,intFormat,y)||y!=-1)return false;
    pf.nBlockAlign=4;pf.nAvgBytesPerSec=192000;pf.wBitsPerSample=32;
    if(!format(&pf,intFormat)||intFormat.bytes!=4)return false;
    BYTE neg32[]={0,0,0,128};if(!sample(neg32,intFormat,y)||y!=-32768)return false;
    integer.Samples.wValidBitsPerSample=33;if(format(&pf,intFormat))return false;
    // Full-scale and tiny clips at every supported rate; verify shared stereo
    // ramp, exact central attenuation, no amplification and zero endpoints.
    for(unsigned rate:{16000u,24000u,32000u,44100u,48000u,88200u,96000u})for(unsigned ch:{1u,2u}){
        const unsigned n=rate/20;
        std::vector<std::int16_t> audio(n*ch);
        for(unsigned i=0;i<n;++i)for(unsigned c=0;c<ch;++c)audio[i*ch+c]=c?32767:-32768;
        if(!attenuateAudition(audio,rate,ch))return false;
        for(unsigned c=0;c<ch;++c){
            if(audio[c]||audio[(n-1)*ch+c]||audio[(n/2)*ch+c]!=(c?8191:-8192))return false;
            for(unsigned i=0;i<n;++i)if(std::abs(int(audio[i*ch+c]))>8192)return false;
        }
        if(!(audio[ch]<0&&audio[ch]>audio[(n/2)*ch]))return false;
        std::vector<std::int16_t> tiny(ch,32767);
        if(!attenuateAudition(tiny,rate,ch))return false;
        for(auto v:tiny)if(v)return false;
    }
    std::vector<std::int16_t> bad{1,2,3},empty;
    if(attenuateAudition(bad,48000,2)||attenuateAudition(bad,22050,1)||attenuateAudition(empty,48000,1))return false;
    if(bad!=std::vector<std::int16_t>{1,2,3})return false;
    Clip clip;clip.pcm={1,-1,32767,-32768};Wave wave;wav(wave,clip,parsed);
    return wave.bytes.size()==52&&!std::memcmp(wave.bytes.data(),"RIFF",4)&&
        !std::memcmp(wave.bytes.data()+36,"data",4)&&wave.bytes[40]==8&&wave.bytes[46]==255&&wave.bytes[47]==255;
}
int run(int argc,wchar_t** argv){
    if(argc==2&&std::wcscmp(argv[1],L"--selftest")==0)return selftest()?0:2;
    GUID guid{};
    if((argc!=4&&argc!=5)||std::wcscmp(argv[1],L"--listen")||std::wcscmp(argv[3],L"--confirm-capture")||!parseGuid(argv[2],guid))return 2;
    const bool communications=argc==5;
    if(communications&&std::wcscmp(argv[4],L"--communications"))return 2;
    if(MessageBoxW(nullptr,communications?L"Будет записано 3 секунды с выбранного микрофона в режиме связи Windows, затем звук воспроизведётся через системный выход. Используйте наушники. Запись не сохраняется. Уровень воспроизведения ограничен 25% амплитуды. Начать?":L"Сейчас будет записано 3 секунды с выбранного микрофона. После остановки записи звук воспроизведётся через системный выход. Используйте наушники или уменьшите громкость. Запись не сохраняется. Уровень воспроизведения ограничен 25% амплитуды. Начать?",
        L"VoxForge — проверка микрофона",MB_OKCANCEL|MB_ICONINFORMATION)!=IDOK)return 8;
    Apartment apartment;if(FAILED(apartment.hr))return 3;
    auto device=find(guid);if(!device){MessageBoxW(nullptr,L"Выбранный активный микрофон не найден.",L"VoxForge",MB_ICONWARNING);return 3;}
    Clip clip;Format f;
    if(!record(device.get(),guid,clip,f,communications)){
        MessageBoxW(nullptr,L"Не удалось получить непрерывный звук выбранного микрофона. Проверьте разрешение, подключение и формат.",L"VoxForge",MB_ICONWARNING);return 4;
    }
    double energy=0;int peak=0;for(auto x:clip.pcm){const int a=std::abs(int(x));peak=std::max(peak,a);energy+=double(x)*x;}
    const double rms=std::sqrt(energy/clip.pcm.size())/32768.;
    if(peak<32){MessageBoxW(nullptr,L"Сигнал почти отсутствует. Проверьте микрофон и настройки эффекта.",L"VoxForge",MB_ICONWARNING);return 5;}
    if(!attenuateAudition(clip.pcm,f.rate,f.channels))return 7;
    Wave wave;wav(wave,clip,f);
    // Capture is stopped before playback. No live acoustic feedback loop.
    if(!PlaySoundW(reinterpret_cast<LPCWSTR>(wave.bytes.data()),nullptr,SND_MEMORY|SND_SYNC|SND_NODEFAULT)){
        MessageBoxW(nullptr,L"Не удалось воспроизвести запись через системный выход.",L"VoxForge",MB_ICONWARNING);return 6;
    }
    wchar_t result[350];
    swprintf_s(result,L"Режим: %ls. Микрофон: %u Гц, %u канал(а).\nИсходный сигнал: RMS %.1f%%, пик %.1f%%.\nВы услышали звук системного аудиопотока. Сравните с выключенным эффектом. Сам факт записи не доказывает применение VoxForge.",communications?L"Связь (Communications)":L"Обычный",f.rate,f.channels,rms*100,peak*100./32768.);
    MessageBoxW(nullptr,result,L"VoxForge — проверка завершена",MB_OK|MB_ICONINFORMATION);
    return 0;
}
}
int WINAPI wWinMain(HINSTANCE,HINSTANCE,LPWSTR,int){
    int argc=0;auto argv=CommandLineToArgvW(GetCommandLineW(),&argc);
    if(!argv)return 2;
    int result=2;try{result=run(argc,argv);}catch(...){result=7;}
    LocalFree(argv);return result;
}
