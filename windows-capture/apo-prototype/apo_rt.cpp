// Isolated Windows SDK interface experiment. No registration or installation.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <audioenginebaseapo.h>
#include <audiomediatype.h>
#include <atomic>
#include <new>
#include <algorithm>
#include <cstdio>
#include <cmath>
#include <array>
#include <cstring>
#include <cwchar>
#include "../capture_host.h"

namespace {
struct Api {
    decltype(&vox_capture_create) create=nullptr;
    decltype(&vox_capture_destroy) destroy=nullptr;
    decltype(&vox_capture_configure) configure=nullptr;
    decltype(&vox_capture_process) process=nullptr;
    decltype(&vox_capture_stop) stop=nullptr;
    decltype(&vox_capture_delay) delay=nullptr;
    bool bind(HMODULE m) {
#define BIND(field,name) field=reinterpret_cast<decltype(field)>(GetProcAddress(m,#name));if(!field)return false
        BIND(create,vox_capture_create);BIND(destroy,vox_capture_destroy);
        BIND(configure,vox_capture_configure);BIND(process,vox_capture_process);
        BIND(stop,vox_capture_stop);BIND(delay,vox_capture_delay);
#undef BIND
        return true;
    }
};
constexpr GUID floatFormat={3,0,0x0010,{0x80,0,0,0xaa,0,0x38,0x9b,0x71}};
bool supported(IAudioMediaType* type) {
    if(!type)return false;
    UNCOMPRESSEDAUDIOFORMAT f{};
    return SUCCEEDED(type->GetUncompressedAudioFormat(&f))&&
        IsEqualGUID(f.guidFormatType,floatFormat)&&f.dwSamplesPerFrame==1&&
        f.dwBytesPerSampleContainer==4&&f.dwValidBitsPerSample==32&&f.fFramesPerSecond==48000.f;
}
constexpr GUID labClsid={0x9a2b8541,0x1637,0x47d3,{0x96,0x42,0x27,0x13,0x9c,0x43,0x8e,0xc2}};
class Prototype final:public IAudioProcessingObject,public IAudioProcessingObjectRT,public IAudioProcessingObjectConfiguration {
    const Api api_;
    std::atomic<ULONG> refs_{1};
    void* host_=nullptr;
    UINT32 maximum_=0;
    bool initialized_=false;
    ~Prototype(){if(host_)api_.destroy(host_);}
public:
    explicit Prototype(Api api):api_(api){}
    HRESULT STDMETHODCALLTYPE QueryInterface(REFIID iid,void** out) override {
        if(!out)return E_POINTER;*out=nullptr;
        if(iid==__uuidof(IUnknown)||iid==__uuidof(IAudioProcessingObject))
            *out=static_cast<IAudioProcessingObject*>(this);
        else if(iid==__uuidof(IAudioProcessingObjectRT))
            *out=static_cast<IAudioProcessingObjectRT*>(this);
        else if(iid==__uuidof(IAudioProcessingObjectConfiguration))
            *out=static_cast<IAudioProcessingObjectConfiguration*>(this);
        else return E_NOINTERFACE;
        AddRef();return S_OK;
    }
    ULONG STDMETHODCALLTYPE AddRef() override{return ++refs_;}
    ULONG STDMETHODCALLTYPE Release() override {auto n=--refs_;if(!n)delete this;return n;}
    HRESULT STDMETHODCALLTYPE Initialize(UINT32 size,BYTE* data) override {
        // Research-only initialization contract; do not accept system init payloads.
        if(initialized_||host_)return E_UNEXPECTED;
        if(size!=0||data!=nullptr)return E_INVALIDARG;
        initialized_=true;return S_OK;
    }
    HRESULT STDMETHODCALLTYPE Reset() override {
        if(!initialized_)return E_UNEXPECTED;
        if(!host_)return S_OK;
        // Non-real-time lifecycle call. Allocate replacement first, preserve old on failure.
        auto h=api_.create(4,48000,1,maximum_);
        if(!h)return E_OUTOFMEMORY;
        if(!api_.configure(h,-50,-30,0,0)){api_.destroy(h);return E_FAIL;}
        api_.destroy(host_);host_=h;return S_OK;
    }
    HRESULT STDMETHODCALLTYPE GetLatency(HNSTIME* time) override {
        if(!time)return E_POINTER;
        // Fast mode (2400 samples) plus adapter (480); 100 ns units.
        *time=600000;return S_OK;
    }
    HRESULT STDMETHODCALLTYPE GetInputChannelCount(UINT32* channels) override {
        if(!channels)return E_POINTER;
        *channels=1;return S_OK;
    }
    HRESULT STDMETHODCALLTYPE GetRegistrationProperties(APO_REG_PROPERTIES** props) override {
        if(!props)return E_POINTER;
        *props=nullptr;
        auto* p=static_cast<APO_REG_PROPERTIES*>(CoTaskMemAlloc(sizeof(APO_REG_PROPERTIES)));
        if(!p)return E_OUTOFMEMORY;
        std::memset(p,0,sizeof(*p));
        p->clsid=labClsid;
        p->Flags=static_cast<APO_FLAG>(APO_FLAG_DEFAULT);
        wcscpy_s(p->szFriendlyName,256,L"VoxForge capture lab (unregistered)");
        wcscpy_s(p->szCopyrightInfo,256,L"VoxForge research prototype");
        p->u32MajorVersion=1;
        p->u32MinInputConnections=p->u32MaxInputConnections=1;
        p->u32MinOutputConnections=p->u32MaxOutputConnections=1;
        p->u32MaxInstances=1;
        p->u32NumAPOInterfaces=1;
        p->iidAPOInterfaceList[0]=__uuidof(IAudioProcessingObject);
        *props=p;return S_OK;
    }
    HRESULT format(IAudioMediaType* opposite,IAudioMediaType* requested,IAudioMediaType** result) {
        if(!result)return E_POINTER;
        *result=nullptr;
        if(!requested)return E_POINTER;
        if(!supported(requested)||(opposite&&!supported(opposite)))return APOERR_FORMAT_NOT_SUPPORTED;
        requested->AddRef();*result=requested;return S_OK;
    }
    HRESULT STDMETHODCALLTYPE IsInputFormatSupported(IAudioMediaType* opposite,IAudioMediaType* requested,IAudioMediaType** result) override {
        return format(opposite,requested,result);
    }
    HRESULT STDMETHODCALLTYPE IsOutputFormatSupported(IAudioMediaType* opposite,IAudioMediaType* requested,IAudioMediaType** result) override {
        return format(opposite,requested,result);
    }
    HRESULT STDMETHODCALLTYPE LockForProcess(UINT32 ni,APO_CONNECTION_DESCRIPTOR** in,
                                          UINT32 no,APO_CONNECTION_DESCRIPTOR** out) override {
        if(!initialized_||host_)return E_UNEXPECTED;
        if(ni!=1||no!=1||!in||!out||!in[0]||!out[0])return E_INVALIDARG;
        const auto& a=*in[0];const auto& b=*out[0];
        if(!supported(a.pFormat)||!supported(b.pFormat))return E_INVALIDARG;
        if(!a.u32MaxFrameCount||a.u32MaxFrameCount>4096||
           b.u32MaxFrameCount<a.u32MaxFrameCount||b.u32MaxFrameCount>4096)return E_INVALIDARG;
        auto h=api_.create(4,48000,1,a.u32MaxFrameCount);
        if(!h)return E_OUTOFMEMORY;
        // Fixed bass preset for the isolated test; no user settings or IPC yet.
        if(!api_.configure(h,-50,-30,0,0)){api_.destroy(h);return E_FAIL;}
        host_=h;maximum_=a.u32MaxFrameCount;return S_OK;
    }
    HRESULT STDMETHODCALLTYPE UnlockForProcess() override {
        if(!host_)return E_UNEXPECTED;
        api_.destroy(host_);host_=nullptr;maximum_=0;return S_OK;
    }
    UINT32 STDMETHODCALLTYPE CalcInputFrames(UINT32 output) override{return output;}
    UINT32 STDMETHODCALLTYPE CalcOutputFrames(UINT32 input) override{return input;}
    void STDMETHODCALLTYPE APOProcess(UINT32 ni,APO_CONNECTION_PROPERTY** in,
                                     UINT32 no,APO_CONNECTION_PROPERTY** out) override {
        if(no!=1||!out||!out[0])return;
        auto& dst=*out[0];
        // Snapshot source metadata before mutating output, even if the host
        // passes the same connection property for an in-place buffer.
        if(!host_||ni!=1||!in||!in[0]){
            dst.u32ValidFrameCount=0;dst.u32BufferFlags=BUFFER_INVALID;
            if(host_)api_.stop(host_);
            return;
        }
        const auto src=*in[0];
        dst.u32ValidFrameCount=0;dst.u32BufferFlags=BUFFER_INVALID;
        const UINT32 n=src.u32ValidFrameCount;
        // Never write beyond the negotiated connection capacity.
        if(n>maximum_){api_.stop(host_);return;}
        if(src.u32BufferFlags!=BUFFER_VALID&&src.u32BufferFlags!=BUFFER_SILENT){api_.stop(host_);return;}
        if(!n){dst.u32BufferFlags=BUFFER_SILENT;return;}
        auto* output=reinterpret_cast<float*>(dst.pBuffer);
        auto* input=reinterpret_cast<const float*>(src.pBuffer);
        if(!output){api_.stop(host_);return;}
        const bool silent=src.u32BufferFlags==BUFFER_SILENT;
        const bool ok=api_.process(host_,input,output,n,silent?1:0)!=0;
        if(!ok)std::fill_n(output,n,0.f);
        dst.u32ValidFrameCount=n;
        dst.u32BufferFlags=std::all_of(output,output+n,[](float v){return v==0.f;})?BUFFER_SILENT:BUFFER_VALID;
    }
};
// Direct test factory, intentionally not a registered COM server.
bool run(const Api& api,IAudioMediaType* good,IAudioMediaType* bad){
    auto* p=new(std::nothrow) Prototype(api);if(!p)return false;
    auto fail=[](int line){std::printf("APO assertion failed at line %d\n",line);return false;};
    auto test=[&](){
        IAudioProcessingObjectConfiguration* config=nullptr;
        if(FAILED(p->QueryInterface(__uuidof(IAudioProcessingObjectConfiguration),reinterpret_cast<void**>(&config))))return fail(__LINE__);
        config->Release();
        IAudioProcessingObject* main=nullptr;
        if(FAILED(p->QueryInterface(__uuidof(IAudioProcessingObject),reinterpret_cast<void**>(&main))))return fail(__LINE__);
        main->Release();
        HNSTIME delay=0;UINT32 channels=0;
        if(FAILED(p->GetLatency(&delay))||delay!=600000||FAILED(p->GetInputChannelCount(&channels))||channels!=1)return fail(__LINE__);
        APO_REG_PROPERTIES* props=nullptr;
        if(FAILED(p->GetRegistrationProperties(&props))||!props)return fail(__LINE__);
        bool metadata=IsEqualGUID(props->clsid,labClsid)&&props->u32MinInputConnections==1&&props->u32MaxOutputConnections==1;
        CoTaskMemFree(props);if(!metadata)return fail(__LINE__);
        IAudioMediaType* selected=nullptr;
        if(p->IsInputFormatSupported(nullptr,good,&selected)!=S_OK||selected!=good)return fail(__LINE__);
        selected->Release();selected=nullptr;
        if(p->IsOutputFormatSupported(good,bad,&selected)!=APOERR_FORMAT_NOT_SUPPORTED||selected)return fail(__LINE__);
        selected=good; // borrowed sentinel, not an owned reference
        if(p->IsInputFormatSupported(good,nullptr,&selected)!=E_POINTER||selected)return fail(__LINE__);
        if(FAILED(p->Initialize(0,nullptr))||SUCCEEDED(p->Initialize(0,nullptr)))return fail(__LINE__);
        APO_CONNECTION_DESCRIPTOR a{},b{};
        a.pFormat=good;b.pFormat=bad;a.u32MaxFrameCount=b.u32MaxFrameCount=480;
        APO_CONNECTION_DESCRIPTOR* ap=&a;APO_CONNECTION_DESCRIPTOR* bp=&b;
        if(SUCCEEDED(p->LockForProcess(1,&ap,1,&bp)))return fail(__LINE__);
        b.pFormat=good;
        if(FAILED(p->LockForProcess(1,&ap,1,&bp)))return fail(__LINE__);
        if(SUCCEEDED(p->LockForProcess(1,&ap,1,&bp)))return fail(__LINE__);
        std::array<float,480> x{},y{};
        for(UINT32 i=0;i<480;++i)x[i]=.4f*std::sin(6.2831853f*180*i/48000);
        APO_CONNECTION_PROPERTY src{},dst{};
        src.pBuffer=reinterpret_cast<UINT_PTR>(x.data());
        dst.pBuffer=reinterpret_cast<UINT_PTR>(y.data());
        src.u32ValidFrameCount=480;src.u32BufferFlags=BUFFER_VALID;
        APO_CONNECTION_PROPERTY* sp=&src;APO_CONNECTION_PROPERTY* dp=&dst;
        bool nonzero=false;
        for(int i=0;i<100;++i){
            p->APOProcess(1,&sp,1,&dp);
            if(dst.u32ValidFrameCount!=480)return fail(__LINE__);
            if(i==0&&dst.u32BufferFlags!=BUFFER_SILENT)return fail(__LINE__);
            if(!std::all_of(y.begin(),y.end(),[](float v){return std::isfinite(v)&&std::abs(v)<=1.f;}))return fail(__LINE__);
            nonzero|=dst.u32BufferFlags==BUFFER_VALID;
        }
        if(!nonzero)return fail(__LINE__);
        // Exercise in-place packets with separate and aliased metadata.
        if(FAILED(p->Reset()))return fail(__LINE__);
        y=x;dst.pBuffer=reinterpret_cast<UINT_PTR>(y.data());
        src.pBuffer=dst.pBuffer;src.u32ValidFrameCount=480;src.u32BufferFlags=BUFFER_VALID;
        p->APOProcess(1,&sp,1,&dp);
        if(dst.u32ValidFrameCount!=480||dst.u32BufferFlags!=BUFFER_SILENT)return fail(__LINE__);
        y=x;src.u32ValidFrameCount=480;src.u32BufferFlags=BUFFER_VALID;
        p->APOProcess(1,&sp,1,&sp);
        if(src.u32ValidFrameCount!=480)return fail(__LINE__);
        src.pBuffer=reinterpret_cast<UINT_PTR>(x.data());
        src.u32ValidFrameCount=480;src.u32BufferFlags=BUFFER_VALID;
        if(FAILED(p->Reset()))return fail(__LINE__);
        p->APOProcess(1,&sp,1,&dp);
        if(dst.u32BufferFlags!=BUFFER_SILENT)return fail(__LINE__);
        src.pBuffer=0;src.u32BufferFlags=BUFFER_SILENT;
        p->APOProcess(1,&sp,1,&dp);
        if(dst.u32ValidFrameCount!=480)return fail(__LINE__);
        src.u32ValidFrameCount=481;y.fill(1.f);
        p->APOProcess(1,&sp,1,&dp);
        if(dst.u32ValidFrameCount||dst.u32BufferFlags!=BUFFER_INVALID||y[0]!=1.f)return fail(__LINE__);
        src.u32ValidFrameCount=480;
        p->APOProcess(1,&sp,1,&dp);
        if(dst.u32BufferFlags!=BUFFER_SILENT||y[0]!=0.f)return fail(__LINE__);
        if(FAILED(p->UnlockForProcess()))return fail(__LINE__);
        if(FAILED(p->LockForProcess(1,&ap,1,&bp)))return fail(__LINE__);
        p->APOProcess(1,&sp,1,&dp);
        return dst.u32ValidFrameCount==480&&dst.u32BufferFlags==BUFFER_SILENT&&SUCCEEDED(p->UnlockForProcess());
    };
    bool ok=test();p->Release();return ok;
}
}
int wmain(int argc,wchar_t** argv){
    if(argc!=2)return 2;
    // Explicit absolute DLL from this CI build, never search current/system PATH.
    wchar_t path[32768]{};
    DWORD n=GetFullPathNameW(argv[1],32768,path,nullptr);
    if(!n||n>=32768)return 3;
    HMODULE m=LoadLibraryExW(path,nullptr,LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR|LOAD_LIBRARY_SEARCH_SYSTEM32);
    if(!m){std::printf("DSP load failed %lu\n",GetLastError());return 4;}
    Api api;
    if(!api.bind(m)){FreeLibrary(m);return 5;}
    HRESULT init=CoInitializeEx(nullptr,COINIT_MULTITHREADED);
    if(FAILED(init)){FreeLibrary(m);return 6;}
    UNCOMPRESSEDAUDIOFORMAT fmt{};
    fmt.guidFormatType=floatFormat;fmt.dwSamplesPerFrame=1;fmt.dwBytesPerSampleContainer=4;
    fmt.dwValidBitsPerSample=32;fmt.fFramesPerSecond=48000;fmt.dwChannelMask=4;
    IAudioMediaType *good=nullptr,*bad=nullptr;
    HRESULT hr=CreateAudioMediaTypeFromUncompressedAudioFormat(&fmt,&good);
    fmt.fFramesPerSecond=44100;
    if(SUCCEEDED(hr))hr=CreateAudioMediaTypeFromUncompressedAudioFormat(&fmt,&bad);
    if(FAILED(hr))std::printf("CreateAudioMediaType failed: 0x%08lx\n",static_cast<unsigned long>(hr));
    bool ok=SUCCEEDED(hr)&&run(api,good,bad);
    if(good)good->Release();if(bad)bad->Release();
    CoUninitialize();FreeLibrary(m);
    std::puts(ok?"APO_RT_PROTOTYPE_PASS":"APO_RT_PROTOTYPE_FAIL");
    return ok?0:1;
}
