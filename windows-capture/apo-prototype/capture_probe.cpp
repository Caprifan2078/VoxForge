// Read-only WASAPI capture mix-format diagnostic. Does not initialize or start
// an audio stream, change the default endpoint, or write device properties.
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
    return !matches(nullptr);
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
}
int wmain(int argc,wchar_t** argv){
    if(argc!=2)return 2;
    if(!wcscmp(argv[1],L"--self-test")){
        bool ok=selftest();std::puts(ok?"CAPTURE_PROBE_FORMAT_PASS":"CAPTURE_PROBE_FORMAT_FAIL");return ok?0:1;
    }
    if(wcscmp(argv[1],L"--probe"))return 2;
    auto hr=CoInitializeEx(nullptr,COINIT_MULTITHREADED);
    if(FAILED(hr)){std::printf("COM_UNAVAILABLE 0x%08lx\n",static_cast<unsigned long>(hr));return 3;}
    int result=probe();CoUninitialize();return result;
}
