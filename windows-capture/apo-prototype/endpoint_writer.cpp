// Explicit, bounded Windows 11 CAPX writer experiment.
// No installation, registry writes, mic Start/GetBuffer, or default-device changes.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <mmdeviceapi.h>
#include <audioclient.h>
#include <propsys.h>
#include <propvarutil.h>
#include <cstdio>
#include <cwchar>
#include <memory>
#include <iostream>
#include <string>
#include "endpoint_lease.h"
#include "../lease_publisher.h"

namespace {
constexpr GUID voiceEffectId={0x8be4c744,0xaf69,0x45dc,{0x8a,0x1c,0x5b,0x11,0x79,0xc0,0x44,0x21}};
template<class T> struct Release {void operator()(T* p)const{if(p)p->Release();}};
template<class T> using ComPtr=std::unique_ptr<T,Release<T>>;
struct TaskFree {void operator()(void* p)const{CoTaskMemFree(p);}};
struct HandleClose {void operator()(void* p)const{if(p)CloseHandle(p);}};
struct Store {
    IPropertyStore* store;
    voxlease::ReadResult read(std::uint64_t& out) {
        PROPVARIANT v{};auto hr=store->GetValue(voxlease::commandKey,&v);
        auto result=voxlease::ReadResult::error;
        if(SUCCEEDED(hr)){
            if(v.vt==VT_EMPTY)result=voxlease::ReadResult::absent;
            else if(v.vt==VT_UI8){out=v.uhVal.QuadPart;result=voxlease::ReadResult::present;}
        }
        PropVariantClear(&v);return result;
    }
    bool write(std::uint64_t wire) {
        PROPVARIANT v{};v.vt=VT_UI8;v.uhVal.QuadPart=wire;
        auto hr=store->SetValue(voxlease::commandKey,v);
        return SUCCEEDED(hr)&&SUCCEEDED(store->Commit());
    }
};
HRESULT openWritable(IMMDevice* device,IPropertyStore** out){
    if(!out)return E_POINTER;*out=nullptr;
    auto hr=voxlease::captureDevice(device);if(FAILED(hr))return hr;
    PROPVARIANT context{};hr=InitPropVariantFromCLSID(voxlease::contextId,&context);
    if(FAILED(hr))return hr;
    IAudioSystemEffectsPropertyStore* raw=nullptr;
    hr=device->Activate(__uuidof(IAudioSystemEffectsPropertyStore),CLSCTX_ALL,&context,reinterpret_cast<void**>(&raw));
    PropVariantClear(&context);
    ComPtr<IAudioSystemEffectsPropertyStore> effects(raw);
    if(FAILED(hr)||!effects)return FAILED(hr)?hr:E_UNEXPECTED;
    return effects->OpenVolatilePropertyStore(STGM_READWRITE,out);
}
enum class EffectState { unavailable, off, on };
EffectState classify(const AUDIO_EFFECT* list,UINT32 count){
    if(count>1024||(count&&!list))return EffectState::unavailable;
    EffectState result=EffectState::unavailable;unsigned found=0;
    for(UINT32 i=0;i<count;++i)if(IsEqualGUID(list[i].id,voiceEffectId)){
        if(++found!=1)return EffectState::unavailable;
        if(list[i].state==AUDIO_EFFECT_STATE_ON)result=EffectState::on;
        else if(list[i].state==AUDIO_EFFECT_STATE_OFF)result=EffectState::off;
        else return EffectState::unavailable;
    }
    return result;
}
EffectState queryEffect(IAudioClient2* client){
    if(!client)return EffectState::unavailable;
    IAudioEffectsManager* raw=nullptr;
    auto hr=client->GetService(__uuidof(IAudioEffectsManager),reinterpret_cast<void**>(&raw));
    ComPtr<IAudioEffectsManager> manager(raw);
    if(FAILED(hr)||!manager)return EffectState::unavailable;
    AUDIO_EFFECT* list=nullptr;UINT32 count=0;
    hr=manager->GetAudioEffects(&list,&count);
    std::unique_ptr<AUDIO_EFFECT,TaskFree> held(list);
    return FAILED(hr)?EffectState::unavailable:classify(list,count);
}
bool effectSelftest(){
    AUDIO_EFFECT effects[2]{};
    if(classify(nullptr,0)!=EffectState::unavailable||classify(nullptr,1)!=EffectState::unavailable)return false;
    effects[0].id=voiceEffectId;effects[0].state=AUDIO_EFFECT_STATE_OFF;
    if(classify(effects,2)!=EffectState::off)return false;
    effects[0].state=AUDIO_EFFECT_STATE_ON;
    if(classify(effects,2)!=EffectState::on)return false;
    effects[1].id=voiceEffectId;
    if(classify(effects,2)!=EffectState::unavailable)return false;
    effects[0].state=static_cast<AUDIO_EFFECT_STATE>(999);
    return classify(effects,1)==EffectState::unavailable&&classify(effects,1025)==EffectState::unavailable;
}
bool selftest(){
    if(!effectSelftest())return false;
    IPropertyStore* raw=nullptr;
    auto hr=PSCreateMemoryPropertyStore(__uuidof(IPropertyStore),reinterpret_cast<void**>(&raw));
    ComPtr<IPropertyStore> ptr(raw);
    if(FAILED(hr)||!ptr)return false;
    Store store{ptr.get()};voxlease::Publisher p;voxlease::Command c,d;
    std::uint64_t wire=0;
    if(!p.start(store,c,1000)||!p.renew(store,3000)||
       store.read(wire)!=voxlease::ReadResult::present||!voxlease::decode(wire,3000,d)||d.deadline!=11000||
       !p.stop(store,4000)||voxlease::read(ptr.get(),4000,d)!=S_OK||d.enabled)return false;
    voxlease::Publisher crashed;
    if(!crashed.start(store,c,5000)||voxlease::recoverExpired(store,12999)||
       !voxlease::recoverExpired(store,13000)||voxlease::read(ptr.get(),13000,d)!=S_OK||d.enabled)return false;
    PROPVARIANT bad{};bad.vt=VT_UI4;bad.ulVal=1;
    return SUCCEEDED(ptr->SetValue(voxlease::commandKey,bad))&&SUCCEEDED(ptr->Commit())&&
        store.read(wire)==voxlease::ReadResult::error&&!p.start(store,c,5000);
}
bool defaultMatches(IMMDeviceEnumerator* en,IMMDevice* pinned){
    IMMDevice* raw=nullptr;auto hr=en->GetDefaultAudioEndpoint(eCapture,eCommunications,&raw);
    ComPtr<IMMDevice> current(raw);
    DWORD state=0;
    return SUCCEEDED(hr)&&current&&voxlease::sameDevice(current.get(),pinned)&&
        SUCCEEDED(pinned->GetState(&state))&&state==DEVICE_STATE_ACTIVE;
}
// Discovery only: initialized shared communications client, never Start.
// Refuse to publish unless this exact stream exposes one known VoxForge effect.
bool discovered(IMMDevice* device,ComPtr<IAudioClient2>& client){
    IAudioClient2* raw=nullptr;
    auto hr=device->Activate(__uuidof(IAudioClient2),CLSCTX_INPROC_SERVER,nullptr,reinterpret_cast<void**>(&raw));
    client.reset(raw);if(FAILED(hr)||!client)return false;
    AudioClientProperties props{};props.cbSize=sizeof(props);props.eCategory=AudioCategory_Communications;
    if(FAILED(client->SetClientProperties(&props)))return false;
    WAVEFORMATEX* wf=nullptr;hr=client->GetMixFormat(&wf);
    std::unique_ptr<WAVEFORMATEX,TaskFree> format(wf);
    if(FAILED(hr)||!format)return false;
    if(FAILED(client->Initialize(AUDCLNT_SHAREMODE_SHARED,AUDCLNT_STREAMFLAGS_NOPERSIST,1000000,0,wf,nullptr)))return false;
    return queryEffect(client.get())!=EffectState::unavailable;
}
volatile LONG interrupted=0;
BOOL WINAPI ctrl(DWORD type){
    if(type==CTRL_C_EVENT||type==CTRL_BREAK_EVENT){InterlockedExchange(&interrupted,1);return TRUE;}
    return FALSE;
}
bool waitEffect(IAudioClient2* client,EffectState desired,bool cancelable){
    const auto began=GetTickCount64();
    do{
        if(cancelable&&InterlockedCompareExchange(&interrupted,0,0))return false;
        const auto state=queryEffect(client);
        if(state==desired)return true;
        if(state==EffectState::unavailable)return false;
        Sleep(100);
    }while(GetTickCount64()-began<2000);
    return false;
}
int hold(bool recover){
    // Only one cooperative writer in this interactive session.
    std::unique_ptr<void,HandleClose> mutex(CreateMutexW(nullptr,FALSE,L"Local\\VoxForge-CAPX-Lab-Writer"));
    if(!mutex){std::puts("WRITER_MUTEX_UNAVAILABLE");return 3;}
    const auto acquired=WaitForSingleObject(mutex.get(),0);
    if(acquired!=WAIT_OBJECT_0&&acquired!=WAIT_ABANDONED){std::puts("WRITER_BUSY");return 3;}
    IMMDeviceEnumerator* raw=nullptr;
    auto hr=CoCreateInstance(__uuidof(MMDeviceEnumerator),nullptr,CLSCTX_INPROC_SERVER,__uuidof(IMMDeviceEnumerator),reinterpret_cast<void**>(&raw));
    ComPtr<IMMDeviceEnumerator> en(raw);if(FAILED(hr)||!en)return 3;
    IMMDevice* item=nullptr;hr=en->GetDefaultAudioEndpoint(eCapture,eCommunications,&item);
    ComPtr<IMMDevice> device(item);if(FAILED(hr)||!device)return 3;
    ComPtr<IAudioClient2> client;
    if(!discovered(device.get(),client)){std::puts("VOX_EFFECT_NOT_DISCOVERED: no settings written");return 3;}
    LPWSTR id=nullptr;hr=device->GetId(&id);
    std::unique_ptr<wchar_t,TaskFree> identity(id);
    if(FAILED(hr)||!identity)return 3;
    std::wcout<<L"Default communications capture endpoint: "<<identity.get()<<L"\n";
    if(recover)std::wcout<<L"Clear only an expired VoxForge command. Does not enable the effect.\n"
                         <<L"Type RECOVER to authorize: "<<std::flush;
    else std::wcout<<L"Experimental 30-second bass effect on this endpoint only.\n"
                   <<L"Other apps may receive the processed signal. Ctrl+C stops.\n"
                   <<L"Type ENABLE to authorize this test: "<<std::flush;
    std::wstring line;if(!std::getline(std::wcin,line)||line!=(recover?L"RECOVER":L"ENABLE"))return 2;
    if(!defaultMatches(en.get(),device.get())){std::puts("ENDPOINT_CHANGED");return 3;}
    IPropertyStore* rawStore=nullptr;hr=openWritable(device.get(),&rawStore);
    ComPtr<IPropertyStore> storePtr(rawStore);
    if(FAILED(hr)||!storePtr){std::printf("CAPX_WRITE_UNAVAILABLE 0x%08lx\n",static_cast<unsigned long>(hr));return 3;}
    Store store{storePtr.get()};
    if(recover){
        if(!defaultMatches(en.get(),device.get()))return 3;
        const bool ok=voxlease::recoverExpired(store,GetTickCount64());
        std::puts(ok?"EXPIRED_LEASE_CLEARED: effect not enabled":"RECOVERY_REFUSED_OR_UNCONFIRMED");
        return ok?0:1;
    }
    if(queryEffect(client.get())!=EffectState::off){std::puts("VOX_EFFECT_NOT_OFF: no settings written");return 3;}
    if(!SetConsoleCtrlHandler(ctrl,TRUE))return 3;
    voxlease::Publisher publisher;voxlease::Command bass;
    const auto started=GetTickCount64();
    bool ok=false;
    if(!InterlockedCompareExchange(&interrupted,0,0)&&defaultMatches(en.get(),device.get()))
        ok=publisher.start(store,bass,started);
    const bool published=ok;
    if(ok){
        std::puts("LEASE_PUBLISHED: waiting for Windows effect state");
        ok=waitEffect(client.get(),EffectState::on,true)&&defaultMatches(en.get(),device.get());
        std::puts(ok?"WINDOWS_EFFECT_ON: audio samples not verified":"WINDOWS_EFFECT_ON_UNCONFIRMED: stopping");
    }
    if(ok){
        auto next=GetTickCount64();
        for(;;){
            if(InterlockedCompareExchange(&interrupted,0,0))break;
            const auto now=GetTickCount64();
            if(now-started>=30000)break;
            if(now>=next){
                if(!defaultMatches(en.get(),device.get())||queryEffect(client.get())!=EffectState::on||
                   !publisher.renew(store,now)){ok=false;break;}
                next=now+2000;
            }
            Sleep(100);
        }
    }
    bool stopped=publisher.stop(store,GetTickCount64());
    SetConsoleCtrlHandler(ctrl,FALSE);
    std::puts(stopped?"LEASE_STOP_COMPLETE":"LEASE_STOP_UNCONFIRMED: no renewal; authorization expires");
    const bool off=published&&stopped&&waitEffect(client.get(),EffectState::off,false);
    if(published)std::puts(off?"WINDOWS_EFFECT_OFF":"WINDOWS_EFFECT_OFF_UNCONFIRMED");
    return ok&&stopped&&off?0:1;
}
}
int wmain(int argc,wchar_t** argv){
    if(argc!=2)return 2;
    bool test=!wcscmp(argv[1],L"--self-test");
    bool recover=!wcscmp(argv[1],L"--recover-default-communications");
    if(!test&&!recover&&wcscmp(argv[1],L"--hold-default-communications"))return 2;
    auto hr=CoInitializeEx(nullptr,COINIT_MULTITHREADED);
    if(FAILED(hr))return 3;
    int result;
    if(test){bool ok=selftest();std::puts(ok?"CAPX_WRITER_MEMORY_PASS":"CAPX_WRITER_MEMORY_FAIL");result=ok?0:1;}
    else result=hold(recover);
    CoUninitialize();return result;
}
