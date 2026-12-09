// Read-only gate. Use the actual PortAudio module already initialized by
// sounddevice. Do not initialize a second PortAudio instance or retain borrowed
// IMMDevice pointers across calls.
#include "identity_windows.h"
namespace {
using namespace voxwin;
struct Module {
    HMODULE handle=nullptr;
    using Count=int (__cdecl*)();
    using Device=int (__cdecl*)(int,void**);
    using Loopback=int (__cdecl*)(int);
    Count count=nullptr;Device device=nullptr;Loopback loopback=nullptr;
    int error=10;
    explicit Module(const void* known){
        if(!known)return;
        error=11;
        if(!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS,
            reinterpret_cast<LPCWSTR>(known),&handle))return;
        error=12;
        if(reinterpret_cast<const void*>(GetProcAddress(handle,"Pa_GetDeviceInfo"))!=known)return;
        count=reinterpret_cast<Count>(GetProcAddress(handle,"Pa_GetDeviceCount"));
        device=reinterpret_cast<Device>(GetProcAddress(handle,"PaWasapi_GetIMMDevice"));
        loopback=reinterpret_cast<Loopback>(GetProcAddress(handle,"PaWasapi_IsLoopback"));
        // Older supported PortAudio versions may not export IsLoopback.
        // IMMEndpoint::GetDataFlow independently rejects render loopback
        // as a capture device, so absence of this optional hint is safe.
        error=!count?13:!device?14:0;
    }
    ~Module(){if(handle)FreeLibrary(handle);}
    bool available()const{return error==0;}
    IMMDevice* get(int index)const{
        if(index<0||(loopback&&loopback(index)!=0))return nullptr;
        void* p=nullptr;
        return device(index,&p)==0?static_cast<IMMDevice*>(p):nullptr;
    }
};
struct Apartment {
    HRESULT hr=CoInitializeEx(nullptr,COINIT_MULTITHREADED);
    ~Apartment(){if(SUCCEEDED(hr))CoUninitialize();}
    bool available()const{return SUCCEEDED(hr)||hr==RPC_E_CHANGED_MODE;}
};
bool activeFlow(IMMDevice* d,EDataFlow expected){
    if(!d)return false;
    DWORD state=0;IMMEndpoint* raw=nullptr;
    if(FAILED(d->GetState(&state))||state!=DEVICE_STATE_ACTIVE||
       FAILED(d->QueryInterface(__uuidof(IMMEndpoint),reinterpret_cast<void**>(&raw))))return false;
    ComPtr<IMMEndpoint> endpoint(raw);EDataFlow flow=eAll;
    return endpoint&&SUCCEEDED(endpoint->GetDataFlow(&flow))&&flow==expected;
}
struct Id {LPWSTR value=nullptr;~Id(){CoTaskMemFree(value);}};
bool sameEndpoint(IMMDevice* a,IMMDevice* b){
    Id x,y;
    return a&&b&&SUCCEEDED(a->GetId(&x.value))&&SUCCEEDED(b->GetId(&y.value))&&
        x.value&&y.value&&CompareStringOrdinal(x.value,-1,y.value,-1,FALSE)==CSTR_EQUAL;
}
}
// 0 = success, nonzero = refuse. Never exports device names or IDs.
extern "C" __declspec(dllexport) int voxmic_portaudio_capability(const void* known){
    Module pa(known);
    if(!pa.available())return pa.error;
    const int count=pa.count();
    return count>=0&&count<=4096?0:2;
}
extern "C" __declspec(dllexport) int voxmic_check_portaudio_pair(const void* known,int source,int output,int peer){
    Module pa(known);if(!pa.available())return pa.error;
    const int count=pa.count();
    if(count<0||count>4096||source<0||output<0||peer<0||source>=count||output>=count||peer>=count||
        source==output||source==peer||output==peer)return 2;
    Apartment apartment;if(!apartment.available())return 3;
    auto mic=pa.get(source),render=pa.get(output),capture=pa.get(peer);
    if(!activeFlow(mic,eCapture)||!activeFlow(render,eRender)||!activeFlow(capture,eCapture))return 4;
    DEVINST m=0,r=0,c=0;
    // Refuse unresolved physical-source ancestry, rather than treating
    // unknown as proof that it is not the VoxForge adapter.
    if(ancestor(mic,m)!=Match::no||ancestor(render,r)!=Match::yes||
       ancestor(capture,c)!=Match::yes||r!=c)return 5;
    IMMDeviceEnumerator* raw=nullptr;
    auto hr=CoCreateInstance(__uuidof(MMDeviceEnumerator),nullptr,CLSCTX_INPROC_SERVER,
        __uuidof(IMMDeviceEnumerator),reinterpret_cast<void**>(&raw));
    ComPtr<IMMDeviceEnumerator> en(raw);
    if(FAILED(hr)||!en)return 6;
    voxid::Side rs,cs;ComPtr<IMMDevice> expectedRender,expectedCapture;
    if(!enumerate(en.get(),eRender,rs,expectedRender,false)||
       !enumerate(en.get(),eCapture,cs,expectedCapture,false)||
       !voxid::onePair(rs,cs)||rs.adapter!=r||
       !sameEndpoint(render,expectedRender.get())||!sameEndpoint(capture,expectedCapture.get()))return 7;
    // Verify that the library did not return a loopback or alias of the peer.
    if(sameEndpoint(mic,capture))return 8;
    if(!defaultPolicy(en.get(),render,capture))return 9;
    return 0;
}
