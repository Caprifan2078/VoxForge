// WASAPI diagnostics: --probe never initializes a stream. The explicitly
// requested communications probe initializes a shared client, but never
// starts it or obtains a capture buffer. No device settings are changed.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <mmdeviceapi.h>
#include <audioclient.h>
#include <mmreg.h>
#include <cstdio>
#include <cwchar>
#include <memory>
#include "endpoint_lease.h"

namespace {
constexpr GUID voiceEffectId={0x8be4c744,0xaf69,0x45dc,{0x8a,0x1c,0x5b,0x11,0x79,0xc0,0x44,0x21}};
constexpr GUID floatFormat={3,0,0x0010,{0x80,0,0,0xaa,0,0x38,0x9b,0x71}};
template<class T>struct Release {void operator()(T* p)const{if(p)p->Release();}};
template<class T>using ComPtr=std::unique_ptr<T,Release<T>>;
struct Free {void operator()(WAVEFORMATEX* p)const{CoTaskMemFree(p);}};
bool matches(const WAVEFORMATEX* f){
    if(!f||(f->nChannels!=1&&f->nChannels!=2)||f->nSamplesPerSec!=48000||
       f->wBitsPerSample!=32||f->nBlockAlign!=4*f->nChannels||
       f->nAvgBytesPerSec!=48000u*f->nBlockAlign)return false;
    if(f->wFormatTag==WAVE_FORMAT_IEEE_FLOAT)return true;
    if(f->wFormatTag!=WAVE_FORMAT_EXTENSIBLE||
       f->cbSize<sizeof(WAVEFORMATEXTENSIBLE)-sizeof(WAVEFORMATEX))return false;
    auto* ext=reinterpret_cast<const WAVEFORMATEXTENSIBLE*>(f);
    return ext->Samples.wValidBitsPerSample==32&&IsEqualGUID(ext->SubFormat,floatFormat);
}
struct EffectsSummary {
    UINT32 knownOn=0,knownOff=0,invalid=0,voxCount=0;
    bool voxOn=false,voxControllable=false;
};
bool summarize(const AUDIO_EFFECT* effects,UINT32 count,EffectsSummary& out){
    if(count>1024||(count&&!effects))return false;
    EffectsSummary s;
    for(UINT32 i=0;i<count;++i){
        const auto& fx=effects[i];
        if(fx.state==AUDIO_EFFECT_STATE_ON)++s.knownOn;
        else if(fx.state==AUDIO_EFFECT_STATE_OFF)++s.knownOff;
        else ++s.invalid;
        if(IsEqualGUID(fx.id,voiceEffectId)){
            ++s.voxCount;
            s.voxOn=fx.state==AUDIO_EFFECT_STATE_ON;
            s.voxControllable=fx.canSetState!=FALSE;
        }
    }
    out=s;return true;
}
bool selftest(){
    WAVEFORMATEXTENSIBLE ext{};
    auto& f=ext.Format;
    f.wFormatTag=WAVE_FORMAT_EXTENSIBLE;f.nChannels=1;f.nSamplesPerSec=48000;
    f.wBitsPerSample=32;f.nBlockAlign=4;f.nAvgBytesPerSec=192000;
    f.cbSize=sizeof(WAVEFORMATEXTENSIBLE)-sizeof(WAVEFORMATEX);
    ext.Samples.wValidBitsPerSample=32;ext.SubFormat=floatFormat;
    if(!matches(&f))return false;
    f.nChannels=2;if(matches(&f))return false;
    f.nBlockAlign=8;f.nAvgBytesPerSec=384000;if(!matches(&f))return false;
    f.nChannels=1;f.nBlockAlign=4;f.nAvgBytesPerSec=192000;
    f.nSamplesPerSec=44100;if(matches(&f))return false;f.nSamplesPerSec=48000;
    f.cbSize=0;if(matches(&f))return false;
    f.wFormatTag=WAVE_FORMAT_IEEE_FLOAT;if(!matches(&f))return false;
    f.wFormatTag=WAVE_FORMAT_PCM;if(matches(&f))return false;
    if(matches(nullptr))return false;
    AUDIO_EFFECT effects[3]{};effects[0].id=voiceEffectId;effects[0].state=AUDIO_EFFECT_STATE_ON;effects[0].canSetState=TRUE;
    effects[1].state=AUDIO_EFFECT_STATE_OFF;effects[2].state=static_cast<AUDIO_EFFECT_STATE>(999);
    EffectsSummary s;
    if(!summarize(effects,3,s)||s.knownOn!=1||s.knownOff!=1||s.invalid!=1||s.voxCount!=1||!s.voxOn||!s.voxControllable)return false;
    effects[1].id=voiceEffectId;
    if(!summarize(effects,2,s)||s.voxCount!=2)return false;
    return !summarize(nullptr,1,s)&&!summarize(effects,1025,s)&&summarize(nullptr,0,s)&&s.voxCount==0;
}
int probe(){
    IMMDeviceEnumerator* raw=nullptr;
    auto hr=CoCreateInstance(__uuidof(MMDeviceEnumerator),nullptr,CLSCTX_INPROC_SERVER,
        __uuidof(IMMDeviceEnumerator),reinterpret_cast<void**>(&raw));
    ComPtr<IMMDeviceEnumerator> en(raw);
    if(FAILED(hr)){std::printf("ENUMERATOR_UNAVAILABLE 0x%08lx\n",static_cast<unsigned long>(hr));return 3;}
    IMMDeviceCollection* collection=nullptr;
    hr=en->EnumAudioEndpoints(eCapture,DEVICE_STATE_ACTIVE,&collection);
    ComPtr<IMMDeviceCollection> devices(collection);
    if(FAILED(hr)){std::printf("ENUMERATION_UNAVAILABLE 0x%08lx\n",static_cast<unsigned long>(hr));return 3;}
    UINT n=0;hr=devices->GetCount(&n);
    if(FAILED(hr)){std::printf("COUNT_UNAVAILABLE 0x%08lx\n",static_cast<unsigned long>(hr));return 3;}
    UINT compatible=0,unreadable=0,contexts=0;
    for(UINT i=0;i<n;++i){
        IMMDevice* item=nullptr;hr=devices->Item(i,&item);
        ComPtr<IMMDevice> device(item);
        if(SUCCEEDED(hr)){
            IPropertyStore* store=nullptr;auto settings=voxlease::openReadOnly(device.get(),&store);
            ComPtr<IPropertyStore> held(store);
            if(SUCCEEDED(settings)&&store){
                ++contexts;voxlease::Command cmd;auto read=voxlease::read(store,GetTickCount64(),cmd);
                std::printf("CAPX %u context=present command=%s\n",i,read==S_OK?(cmd.enabled?"active":"off"):read==S_FALSE?"absent":"invalid_or_expired");
            }else std::printf("CAPX %u context=unavailable 0x%08lx\n",i,static_cast<unsigned long>(settings));
        }
        IAudioClient* rawClient=nullptr;
        if(SUCCEEDED(hr))hr=device->Activate(__uuidof(IAudioClient),CLSCTX_INPROC_SERVER,nullptr,reinterpret_cast<void**>(&rawClient));
        ComPtr<IAudioClient> client(rawClient);
        WAVEFORMATEX* rawFormat=nullptr;
        if(SUCCEEDED(hr))hr=client->GetMixFormat(&rawFormat);
        std::unique_ptr<WAVEFORMATEX,Free> format(rawFormat);
        if(FAILED(hr)||!format){++unreadable;std::printf("CAPTURE %u unreadable 0x%08lx\n",i,static_cast<unsigned long>(hr));continue;}
        bool good=matches(format.get());
        compatible+=good;
        // No endpoint names or persistent IDs in CI logs.
        std::printf("CAPTURE %u rate=%lu channels=%u bits=%u tag=%u format_match=%u\n",i,
            static_cast<unsigned long>(format->nSamplesPerSec),unsigned(format->nChannels),
            unsigned(format->wBitsPerSample),unsigned(format->wFormatTag),unsigned(good));
    }
    std::printf("CAPTURE_PROBE active=%u mix_format_matches=%u unreadable=%u capx_contexts=%u\n",n,compatible,unreadable,contexts);
    return 0;
}
// Explicit diagnostic for the default communications input. It deliberately
// never calls Start, GetBuffer, or SetAudioEffectState.
int probeCommunications(){
    IMMDeviceEnumerator* raw=nullptr;
    auto hr=CoCreateInstance(__uuidof(MMDeviceEnumerator),nullptr,CLSCTX_INPROC_SERVER,
        __uuidof(IMMDeviceEnumerator),reinterpret_cast<void**>(&raw));
    ComPtr<IMMDeviceEnumerator> en(raw);
    auto unavailable=[](const char* stage,HRESULT error){
        std::printf("COMMUNICATIONS_UNAVAILABLE stage=%s hr=0x%08lx\n",stage,static_cast<unsigned long>(error));return 3;
    };
    if(FAILED(hr)||!en)return unavailable("enumerator",hr);
    IMMDevice* item=nullptr;
    hr=en->GetDefaultAudioEndpoint(eCapture,eCommunications,&item);
    ComPtr<IMMDevice> device(item);
    if(FAILED(hr)||!device)return unavailable("default_input",hr);
    IAudioClient2* ac=nullptr;
    hr=device->Activate(__uuidof(IAudioClient2),CLSCTX_INPROC_SERVER,nullptr,reinterpret_cast<void**>(&ac));
    ComPtr<IAudioClient2> client(ac);
    if(FAILED(hr)||!client)return unavailable("activate",hr);
    AudioClientProperties props{};props.cbSize=sizeof(props);props.bIsOffload=FALSE;
    props.eCategory=AudioCategory_Communications;props.Options=AUDCLNT_STREAMOPTIONS_NONE;
    hr=client->SetClientProperties(&props);
    if(FAILED(hr))return unavailable("communications_category",hr);
    WAVEFORMATEX* wf=nullptr;hr=client->GetMixFormat(&wf);
    std::unique_ptr<WAVEFORMATEX,Free> format(wf);
    if(FAILED(hr)||!format)return unavailable("mix_format",hr);
    std::printf("COMMUNICATIONS_FORMAT rate=%lu channels=%u bits=%u format_match=%u\n",
        static_cast<unsigned long>(wf->nSamplesPerSec),unsigned(wf->nChannels),
        unsigned(wf->wBitsPerSample),unsigned(matches(wf)));
    hr=client->Initialize(AUDCLNT_SHAREMODE_SHARED,AUDCLNT_STREAMFLAGS_NOPERSIST,
                          1000000,0,wf,nullptr);
    if(FAILED(hr))return unavailable("initialize",hr);
    IAudioEffectsManager* manager0=nullptr;
    hr=client->GetService(__uuidof(IAudioEffectsManager),reinterpret_cast<void**>(&manager0));
    ComPtr<IAudioEffectsManager> manager(manager0);
    if(FAILED(hr)||!manager)return unavailable("effects_manager",hr);
    AUDIO_EFFECT* effects=nullptr;UINT32 count=0;
    hr=manager->GetAudioEffects(&effects,&count);
    EffectsSummary summary;
    bool valid=SUCCEEDED(hr)&&summarize(effects,count,summary);
    CoTaskMemFree(effects);
    if(!valid)return unavailable("effects_list",FAILED(hr)?hr:E_UNEXPECTED);
    // Never print third-party GUIDs, endpoint identity or captured audio.
    std::printf("COMMUNICATIONS_EFFECTS count=%u on=%u off=%u unknown=%u vox_count=%u vox_on=%u vox_controllable=%u\n",
        count,summary.knownOn,summary.knownOff,summary.invalid,summary.voxCount,
        unsigned(summary.voxCount==1&&summary.voxOn),unsigned(summary.voxCount==1&&summary.voxControllable));
    return 0;
}
}
int wmain(int argc,wchar_t** argv){
    if(argc!=2)return 2;
    if(!wcscmp(argv[1],L"--self-test")){
        bool ok=selftest();std::puts(ok?"CAPTURE_PROBE_FORMAT_PASS":"CAPTURE_PROBE_FORMAT_FAIL");return ok?0:1;
    }
    const bool comm=!wcscmp(argv[1],L"--communications-probe");
    if(!comm&&wcscmp(argv[1],L"--probe"))return 2;
    auto hr=CoInitializeEx(nullptr,COINIT_MULTITHREADED);
    if(FAILED(hr)){std::printf("COM_UNAVAILABLE 0x%08lx\n",static_cast<unsigned long>(hr));return 3;}
    int result=comm?probeCommunications():probe();CoUninitialize();return result;
}
