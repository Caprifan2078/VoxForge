// Isolated Windows SDK interface experiment. No registration or installation.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <audioenginebaseapo.h>
#include <audioengineextensionapo.h>
#include <audiomediatype.h>
#include <atomic>
#include <new>
#include <algorithm>
#include <cstdio>
#include <cmath>
#include <array>
#include <cstring>
#include <cwchar>
#include <memory>
#include <objbase.h>
#include "../capture_host.h"
#include "../host_slot.h"
#include "voice_control.h"
#include "endpoint_lease.h"
#include <mutex>

namespace {
std::atomic<ULONG> serverObjects{0},serverLocks{0};
struct Api {
    decltype(&vox_capture_version) version=nullptr;
    decltype(&vox_capture_create) create=nullptr;
    decltype(&vox_capture_destroy) destroy=nullptr;
    decltype(&vox_capture_configure) configure=nullptr;
    decltype(&vox_capture_process) process=nullptr;
    decltype(&vox_capture_stop) stop=nullptr;
    decltype(&vox_capture_delay) delay=nullptr;
    bool bind(HMODULE m) {
#define BIND(field,name) field=reinterpret_cast<decltype(field)>(GetProcAddress(m,#name));if(!field)return false
        BIND(version,vox_capture_version);
        if(version()!=2)return false;
        BIND(create,vox_capture_create);BIND(destroy,vox_capture_destroy);
        BIND(configure,vox_capture_configure);BIND(process,vox_capture_process);
        BIND(stop,vox_capture_stop);BIND(delay,vox_capture_delay);
#undef BIND
        return true;
    }
};
constexpr GUID floatFormat={3,0,0x0010,{0x80,0,0,0xaa,0,0x38,0x9b,0x71}};
UINT32 supportedChannels(IAudioMediaType* type) {
    if(!type)return 0;
    UNCOMPRESSEDAUDIOFORMAT f{};
    if(FAILED(type->GetUncompressedAudioFormat(&f))||!IsEqualGUID(f.guidFormatType,floatFormat)||
       (f.dwSamplesPerFrame!=1&&f.dwSamplesPerFrame!=2)||f.dwBytesPerSampleContainer!=4||
       f.dwValidBitsPerSample!=32||f.fFramesPerSecond!=48000.f)return 0;
    return f.dwSamplesPerFrame;
}
constexpr GUID labClsid={0x9a2b8541,0x1637,0x47d3,{0x96,0x42,0x27,0x13,0x9c,0x43,0x8e,0xc2}};
// Voice transformation has no dedicated standard Windows effect GUID.
// Microsoft AUDIO_SIGNALPROCESSINGMODE_RAW; never enable a voice effect in raw mode.
constexpr GUID rawModeId={0x9e90ea20,0xb493,0x4fd1,{0xa1,0xa8,0x7e,0x13,0x61,0xa9,0x56,0xcf}};
constexpr GUID voiceEffectId={0x8be4c744,0xaf69,0x45dc,{0x8a,0x1c,0x5b,0x11,0x79,0xc0,0x44,0x21}};
class Prototype final:public IAudioProcessingObject,public IAudioProcessingObjectRT,public IAudioProcessingObjectConfiguration,public IVoxLabVoiceControl,public IAudioSystemEffects3,public IAudioProcessingObjectNotifications {
    const Api api_;
    HMODULE ownedModule_=nullptr;
    std::atomic<ULONG> refs_{1};
    void* host_=nullptr; // control thread only, serialized by controlMutex_
    voxlab::HostSlot hosts_;
    void publishHost(void* next)noexcept{
        hosts_.replace(next,[this](void* old){api_.destroy(old);});host_=next;
    }
    UINT32 maximum_=0,channels_=0;
    bool initialized_=false;
    bool discoveryOnly_=false,systemMode_=false,rawMode_=false;
    // Legacy direct lab stays silent until armed. CAPX experiment defaults to dry.
    std::atomic<unsigned> systemControl_{0}; // low two bits: 0=unarmed/dry, 1=armed/dry, 3=armed/wet
    IMMDevice* endpoint_=nullptr; // Owned only for real CAPX endpoint initialization.
    voxlease::Gate lease_;
    static_assert(std::atomic<std::uint64_t>::is_always_lock_free,"64-bit lease state must be lock-free");
    unsigned systemState()const noexcept{return systemControl_.load(std::memory_order_acquire)&3u;}
    bool publishState(unsigned value)noexcept{
        const auto old=systemControl_.load(std::memory_order_relaxed);
        if((old&3u)==value)return false;
        systemControl_.store(((old+4u)&~3u)|value,std::memory_order_release);return true;
    }
    bool authorized() noexcept{return !endpoint_||lease_.live(GetTickCount64());}
    static_assert(std::atomic<unsigned>::is_always_lock_free,"RT state must be lock-free");
    std::array<float,2880*2> dryDelay_{};
    std::array<float,4096*2> dryPacket_{};
    UINT32 dryPos_=0;
    void clearDry() noexcept {dryDelay_.fill(0.f);dryPacket_.fill(0.f);dryPos_=0;}
    void delayDry(const float* in,UINT32 frames,bool silent) noexcept {
        const UINT32 span=2880*channels_,samples=frames*channels_;
        for(UINT32 i=0;i<samples;++i){
            float v=silent?0.f:in[i];
            dryPacket_[i]=dryDelay_[dryPos_];
            dryDelay_[dryPos_]=std::isfinite(v)?v:0.f;
            if(++dryPos_==span)dryPos_=0;
        }
    }
    std::mutex controlMutex_; // Non-RT methods only; never acquired in APOProcess.
    bool armed_=false;
    HANDLE effectsEvent_=nullptr,controllableEvent_=nullptr; // Separate owned subscriptions.
    void notifyEffects() noexcept {
        if(effectsEvent_)SetEvent(effectsEvent_);
        if(controllableEvent_)SetEvent(controllableEvent_);
    }
    std::atomic<bool> faulted_{false};
    void fault() noexcept {faulted_.store(true,std::memory_order_release);}
    int pitch_=-50,formant_=-30,mix_=0,effect_=0;
    static bool validVoice(int p,int f,int m,int e){return p>=-120&&p<=120&&f>=-60&&f<=60&&m>=0&&m<=100&&e>=0&&e<=12;}
    bool configureNew(void* h){
        if(!api_.configure(h,pitch_,formant_,mix_,effect_))return false;
        if((!systemMode_&&!armed_)||faulted_.load(std::memory_order_acquire))api_.stop(h);
        return true;
    }
    void applyLease(const voxlease::Command& cmd,std::uint64_t now){
        if(!cmd.enabled){
            const bool changed=armed_;armed_=false;publishState(0);lease_.off();if(changed)notifyEffects();return;
        }
        if(faulted_.load(std::memory_order_acquire)||!lease_.renew(now,cmd.deadline))return;
        if(host_&&!armed_){
            // Explicit new session: never resume samples/effect tails from an
            // earlier authorization. Build off RT, publish fresh host atomically.
            auto fresh=api_.create(4,48000,channels_,maximum_);
            if(!fresh){lease_.invalidate();fault();return;}
            if(!api_.configure(fresh,cmd.pitch,cmd.formant,cmd.mix,cmd.effect)){
                api_.destroy(fresh);lease_.invalidate();fault();return;
            }
            publishHost(fresh);
        }else if(host_&&!api_.configure(host_,cmd.pitch,cmd.formant,cmd.mix,cmd.effect)){fault();return;}
        pitch_=cmd.pitch;formant_=cmd.formant;mix_=cmd.mix;effect_=cmd.effect;
        // Refreshing a lease must not override a system/user OFF toggle.
        if(!armed_){armed_=true;publishState(3);notifyEffects();}
    }
    ~Prototype(){
        if(endpoint_)endpoint_->Release();
        if(effectsEvent_)CloseHandle(effectsEvent_);
        if(controllableEvent_)CloseHandle(controllableEvent_);
        publishHost(nullptr);
        if(ownedModule_)FreeLibrary(ownedModule_);
        --serverObjects;
    }
public:
    explicit Prototype(Api api,HMODULE owned=nullptr):api_(api),ownedModule_(owned){++serverObjects;}
    HRESULT STDMETHODCALLTYPE QueryInterface(REFIID iid,void** out) override {
        if(!out)return E_POINTER;*out=nullptr;
        if(iid==__uuidof(IUnknown)||iid==__uuidof(IAudioProcessingObject))
            *out=static_cast<IAudioProcessingObject*>(this);
        else if(iid==__uuidof(IAudioProcessingObjectRT))
            *out=static_cast<IAudioProcessingObjectRT*>(this);
        else if(iid==__uuidof(IAudioProcessingObjectConfiguration))
            *out=static_cast<IAudioProcessingObjectConfiguration*>(this);
        else if(iid==__uuidof(IAudioProcessingObjectNotifications))
            *out=static_cast<IAudioProcessingObjectNotifications*>(this);
        else if(iid==__uuidof(IAudioSystemEffects3))
            *out=static_cast<IAudioSystemEffects3*>(this);
        else if(iid==__uuidof(IAudioSystemEffects2))
            *out=static_cast<IAudioSystemEffects2*>(this);
        else if(iid==__uuidof(IAudioSystemEffects))
            *out=static_cast<IAudioSystemEffects*>(this);
        else if(iid==__uuidof(IVoxLabVoiceControl))
            *out=static_cast<IVoxLabVoiceControl*>(this);
        else return E_NOINTERFACE;
        AddRef();return S_OK;
    }
    ULONG STDMETHODCALLTYPE AddRef() override{return ++refs_;}
    ULONG STDMETHODCALLTYPE Release() override {auto n=--refs_;if(!n)delete this;return n;}
    // The effect GUID describes our explicitly configured voice transformation,
    // not hardware availability or the instantaneous DSP health.
    HRESULT STDMETHODCALLTYPE GetEffectsList(LPGUID* effects,UINT* count,HANDLE event) override {
        if(effects)*effects=nullptr;
        if(count)*count=0;
        if(!effects||!count)return E_POINTER;
        std::lock_guard<std::mutex> guard(controlMutex_);
        if(!initialized_)return E_UNEXPECTED;
        HANDLE copy=nullptr;
        if(event&&!DuplicateHandle(GetCurrentProcess(),event,GetCurrentProcess(),&copy,
                                   EVENT_MODIFY_STATE,FALSE,0)){
            return HRESULT_FROM_WIN32(GetLastError());
        }
        GUID* list=nullptr;
        if(!rawMode_&&!discoveryOnly_&&(systemMode_?(systemState()==3&&!faulted_.load(std::memory_order_acquire)&&authorized()):armed_)){
            list=static_cast<GUID*>(CoTaskMemAlloc(sizeof(GUID)));
            if(!list){if(copy)CloseHandle(copy);return E_OUTOFMEMORY;}
            *list=voiceEffectId;
        }
        if(effectsEvent_)CloseHandle(effectsEvent_);
        effectsEvent_=copy;*effects=list;*count=list?1:0;return S_OK;
    }
    HRESULT STDMETHODCALLTYPE GetControllableSystemEffectsList(AUDIO_SYSTEMEFFECT** effects,UINT* count,HANDLE event) override {
        if(effects)*effects=nullptr;
        if(count)*count=0;
        if(!effects||!count)return E_POINTER;
        std::lock_guard<std::mutex> guard(controlMutex_);
        if(!initialized_)return E_UNEXPECTED;
        HANDLE copy=nullptr;
        if(event&&!DuplicateHandle(GetCurrentProcess(),event,GetCurrentProcess(),&copy,
                                   EVENT_MODIFY_STATE,FALSE,0))return HRESULT_FROM_WIN32(GetLastError());
        AUDIO_SYSTEMEFFECT* list=nullptr;
        if(systemMode_&&!rawMode_){
            list=static_cast<AUDIO_SYSTEMEFFECT*>(CoTaskMemAlloc(sizeof(AUDIO_SYSTEMEFFECT)));
            if(!list){if(copy)CloseHandle(copy);return E_OUTOFMEMORY;}
            const bool fault=faulted_.load(std::memory_order_acquire);
            list->id=voiceEffectId;
            const bool allowed=armed_&&!discoveryOnly_&&!fault&&authorized();
            list->canSetState=allowed;
            list->state=systemState()==3&&allowed?
                AUDIO_SYSTEMEFFECT_STATE_ON:AUDIO_SYSTEMEFFECT_STATE_OFF;
        }
        if(controllableEvent_)CloseHandle(controllableEvent_);
        controllableEvent_=copy;*effects=list;*count=list?1:0;return S_OK;
    }
    HRESULT STDMETHODCALLTYPE SetAudioSystemEffectState(GUID id,AUDIO_SYSTEMEFFECT_STATE state) override {
        std::lock_guard<std::mutex> guard(controlMutex_);
        if(!IsEqualGUID(id,voiceEffectId))return HRESULT_FROM_WIN32(ERROR_NOT_FOUND);
        if(state!=AUDIO_SYSTEMEFFECT_STATE_OFF&&state!=AUDIO_SYSTEMEFFECT_STATE_ON)return E_INVALIDARG;
        if(!initialized_||!systemMode_||rawMode_||discoveryOnly_)return E_UNEXPECTED;
        if(state==AUDIO_SYSTEMEFFECT_STATE_ON&&(!armed_||faulted_.load(std::memory_order_acquire)||!authorized()))return E_UNEXPECTED;
        const unsigned desired=armed_?(state==AUDIO_SYSTEMEFFECT_STATE_ON?3u:1u):0u;
        if(publishState(desired))notifyEffects();
        return S_OK;
    }
    HRESULT STDMETHODCALLTYPE GetApoNotificationRegistrationInfo(APO_NOTIFICATION_DESCRIPTOR** out,DWORD* count) override {
        if(out)*out=nullptr;if(count)*count=0;
        if(!out||!count)return E_POINTER;
        std::lock_guard<std::mutex> guard(controlMutex_);
        if(!initialized_)return E_UNEXPECTED;
        if(!endpoint_||rawMode_||discoveryOnly_)return S_OK;
        auto* desc=static_cast<APO_NOTIFICATION_DESCRIPTOR*>(CoTaskMemAlloc(sizeof(APO_NOTIFICATION_DESCRIPTOR)));
        if(!desc)return E_OUTOFMEMORY;
        std::memset(desc,0,sizeof(*desc));desc->type=APO_NOTIFICATION_TYPE_SYSTEM_EFFECTS_PROPERTY_CHANGE;
        endpoint_->AddRef();desc->audioSystemEffectsPropertyChange.device=endpoint_;
        desc->audioSystemEffectsPropertyChange.propertyStoreContext=voxlease::contextId;
        *out=desc;*count=1;return S_OK;
    }
    void STDMETHODCALLTYPE HandleNotification(APO_NOTIFICATION* notification) override {
        if(!notification||notification->type!=APO_NOTIFICATION_TYPE_SYSTEM_EFFECTS_PROPERTY_CHANGE)return;
        std::lock_guard<std::mutex> guard(controlMutex_);
        if(!endpoint_||rawMode_||discoveryOnly_)return;
        const auto& change=notification->audioSystemEffectsPropertyChange;
        if(change.propertyStoreType!=AUDIO_SYSTEMEFFECTS_PROPERTYSTORE_TYPE_VOLATILE||
           !IsEqualGUID(change.propertyStoreContext,voxlease::contextId)||!voxlease::sameKey(change.propertyKey)||
           !voxlease::sameDevice(endpoint_,change.endpoint))return;
        voxlease::Command cmd;const auto now=GetTickCount64();
        const auto hr=voxlease::read(change.propertyStore,now,cmd);
        if(hr==S_OK)applyLease(cmd,now);
        else if(armed_){lease_.invalidate();notifyEffects();}
    }
    HRESULT STDMETHODCALLTYPE Arm(INT p,INT f,INT m,INT e) override {
        std::lock_guard<std::mutex> guard(controlMutex_);
        if(!initialized_||discoveryOnly_||rawMode_||endpoint_||host_)return E_UNEXPECTED;
        if(!validVoice(p,f,m,e))return E_INVALIDARG;
        pitch_=p;formant_=f;mix_=m;effect_=e;faulted_.store(false,std::memory_order_release);
        const bool changed=!armed_||(systemMode_&&systemState()!=3);
        armed_=true;if(systemMode_)publishState(3);
        if(changed)notifyEffects();return S_OK;
    }
    HRESULT STDMETHODCALLTYPE SetVoice(INT p,INT f,INT m,INT e) override {
        std::lock_guard<std::mutex> guard(controlMutex_);
        if(!initialized_||discoveryOnly_||endpoint_||!armed_||faulted_.load(std::memory_order_acquire))return E_UNEXPECTED;
        if(!validVoice(p,f,m,e))return E_INVALIDARG;
        if(host_&&!api_.configure(host_,p,f,m,e))return E_FAIL;
        pitch_=p;formant_=f;mix_=m;effect_=e;return S_OK;
    }
    HRESULT STDMETHODCALLTYPE StopVoice() override {
        std::lock_guard<std::mutex> guard(controlMutex_);
        if(endpoint_||rawMode_||discoveryOnly_||!initialized_)return E_UNEXPECTED;
        const bool changed=armed_;armed_=false;
        if(systemMode_){publishState(0);lease_.off();}
        else if(host_)api_.stop(host_);
        if(changed)notifyEffects();return S_OK;
    }
    HRESULT STDMETHODCALLTYPE Initialize(UINT32 size,BYTE* data) override {
        std::lock_guard<std::mutex> guard(controlMutex_);
        if(initialized_||host_)return E_UNEXPECTED;
        if(size==0&&data==nullptr){initialized_=true;return S_OK;} // direct lab
        if(!data||(size!=sizeof(APOInitSystemEffects)&&size!=sizeof(APOInitSystemEffects2)&&size!=sizeof(APOInitSystemEffects3)))return E_INVALIDARG;
        APOInitBaseStruct header{};
        std::memcpy(&header,data,sizeof(header));
        if(header.cbSize!=size||!IsEqualGUID(header.clsid,labClsid))return E_INVALIDARG;
        // Validate before publishing state. An unsuccessful Initialize can
        // be retried without retaining endpoint references or RAW flags.
        bool discovery=false,system=false,passthrough=false;
        IMMDeviceCollection* collection=nullptr;
        if(size==sizeof(APOInitSystemEffects3)){
            APOInitSystemEffects3 payload{};
            std::memcpy(&payload,data,sizeof(payload));
            if(payload.InitializeForDiscoveryOnly!=TRUE&&payload.InitializeForDiscoveryOnly!=FALSE)return E_INVALIDARG;
            discovery=payload.InitializeForDiscoveryOnly==TRUE;
            system=true;passthrough=IsEqualGUID(payload.AudioProcessingMode,rawModeId);
            collection=payload.pDeviceCollection;
            if(payload.pServiceProvider&&!collection)return E_INVALIDARG;
        }else if(size==sizeof(APOInitSystemEffects2)){
            APOInitSystemEffects2 payload{};
            std::memcpy(&payload,data,sizeof(payload));
            if(payload.pReserved!=nullptr||
               (payload.InitializeForDiscoveryOnly!=TRUE&&payload.InitializeForDiscoveryOnly!=FALSE))return E_INVALIDARG;
            discovery=payload.InitializeForDiscoveryOnly==TRUE;
            collection=payload.pDeviceCollection;
            // Windows 8.1/10 endpoint: no supported CAPX control channel.
            // Never install a default-silent filter on a live microphone.
            if(collection||payload.pAPOEndpointProperties||payload.pAPOSystemEffectsProperties)
                system=passthrough=true;
        }else{
            APOInitSystemEffects payload{};
            std::memcpy(&payload,data,sizeof(payload));
            if(payload.pReserved!=nullptr)return E_INVALIDARG;
            collection=payload.pDeviceCollection;
            if(collection||payload.pAPOEndpointProperties||payload.pAPOSystemEffectsProperties)
                system=passthrough=true;
        }
        IMMDevice* bound=nullptr;
        if(collection){
            auto hr=voxlease::lastCapture(collection,&bound);
            if(FAILED(hr))return hr;
        }
        systemMode_=system;rawMode_=passthrough;
        if(bound&&!discovery&&!passthrough){
            endpoint_=bound;
            IPropertyStore* store=nullptr;
            if(SUCCEEDED(voxlease::openReadOnly(endpoint_,&store))&&store){
                voxlease::Command cmd;auto now=GetTickCount64();
                if(voxlease::read(store,now,cmd)==S_OK)applyLease(cmd,now);
                store->Release();
            }
        }else if(bound)bound->Release();
        discoveryOnly_=discovery;initialized_=true;return S_OK;
    }
    HRESULT STDMETHODCALLTYPE Reset() override {
        std::lock_guard<std::mutex> guard(controlMutex_);
        if(!initialized_)return E_UNEXPECTED;
        if(!host_)return S_OK;
        // Non-real-time lifecycle call. Allocate replacement first, preserve old on failure.
        auto h=api_.create(4,48000,channels_,maximum_);
        if(!h)return E_OUTOFMEMORY;
        if(!configureNew(h)){api_.destroy(h);return E_FAIL;}
        publishHost(h);clearDry();return S_OK;
    }
    HRESULT STDMETHODCALLTYPE GetLatency(HNSTIME* time) override {
        if(!time)return E_POINTER;
        // Fast mode (2400 samples) plus adapter (480); 100 ns units.
        *time=rawMode_?0:600000;return S_OK;
    }
    HRESULT STDMETHODCALLTYPE GetInputChannelCount(UINT32* channels) override {
        if(!channels)return E_POINTER;
        *channels=channels_?channels_:1;return S_OK;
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
        const auto channels=supportedChannels(requested);
        if(!channels||(opposite&&supportedChannels(opposite)!=channels))return APOERR_FORMAT_NOT_SUPPORTED;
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
        std::lock_guard<std::mutex> guard(controlMutex_);
        if(!initialized_||host_||discoveryOnly_)return E_UNEXPECTED;
        if(ni!=1||no!=1||!in||!out||!in[0]||!out[0])return E_INVALIDARG;
        const auto& a=*in[0];const auto& b=*out[0];
        const auto channels=supportedChannels(a.pFormat);
        if(!channels||supportedChannels(b.pFormat)!=channels)return E_INVALIDARG;
        if(!a.u32MaxFrameCount||a.u32MaxFrameCount>4096||
           b.u32MaxFrameCount<a.u32MaxFrameCount||b.u32MaxFrameCount>4096)return E_INVALIDARG;
        auto h=api_.create(4,48000,channels,a.u32MaxFrameCount);
        if(!h)return E_OUTOFMEMORY;
        // Legacy lab is silent; CAPX experiment uses aligned dry bypass.
        if(!configureNew(h)){api_.destroy(h);return E_FAIL;}
        maximum_=a.u32MaxFrameCount;channels_=channels;clearDry();publishHost(h);return S_OK;
    }
    HRESULT STDMETHODCALLTYPE UnlockForProcess() override {
        std::lock_guard<std::mutex> guard(controlMutex_);
        if(!host_)return E_UNEXPECTED;
        publishHost(nullptr);maximum_=0;channels_=0;clearDry();return S_OK;
    }
    UINT32 STDMETHODCALLTYPE CalcInputFrames(UINT32 output) override{return output;}
    UINT32 STDMETHODCALLTYPE CalcOutputFrames(UINT32 input) override{return input;}
    void STDMETHODCALLTYPE APOProcess(UINT32 ni,APO_CONNECTION_PROPERTY** in,
                                     UINT32 no,APO_CONNECTION_PROPERTY** out) override {
        if(no!=1||!out||!out[0]){fault();return;}
        auto& dst=*out[0];
        // Snapshot source metadata before mutating output, even if the host
        // passes the same connection property for an in-place buffer.
        if(!maximum_||ni!=1||!in||!in[0]){
            dst.u32ValidFrameCount=0;dst.u32BufferFlags=BUFFER_INVALID;
            fault();
            return;
        }
        const auto src=*in[0];
        dst.u32ValidFrameCount=0;dst.u32BufferFlags=BUFFER_INVALID;
        const UINT32 n=src.u32ValidFrameCount;
        // Never write beyond the negotiated connection capacity.
        if(n>maximum_){fault();return;}
        if(src.u32BufferFlags!=BUFFER_VALID&&src.u32BufferFlags!=BUFFER_SILENT){fault();return;}
        if(!n){dst.u32BufferFlags=BUFFER_SILENT;return;}
        auto* output=reinterpret_cast<float*>(dst.pBuffer);
        auto* input=reinterpret_cast<const float*>(src.pBuffer);
        if(!output){fault();return;}
        const bool silent=src.u32BufferFlags==BUFFER_SILENT;
        voxlab::HostSlot::Read reader(hosts_);
        auto h=reader.get();
        if(!h){
            // A concurrent fresh session swapped the engine. A single silent
            // packet is safe; never wait, allocate, or reuse old speech.
            std::fill_n(output,n*channels_,0.f);
            dst.u32ValidFrameCount=n;dst.u32BufferFlags=BUFFER_SILENT;return;
        }
        if(systemMode_){
            const auto count=n*channels_;
            if(!silent&&!input)fault();
            if(faulted_.load(std::memory_order_acquire)){
                std::fill_n(output,count,0.f);
            }else if(rawMode_){
                if(silent)std::fill_n(output,count,0.f);
                else {std::memmove(output,input,count*sizeof(float));
                      for(UINT32 i=0;i<count;++i)if(!std::isfinite(output[i]))output[i]=0.f;}
            }else{
                const auto state=systemControl_.load(std::memory_order_acquire);
                const bool on=(state&3u)==3u;
                const bool allowed=(state&1u)&&authorized();
                // Keep dry delay aligned even when wet output is selected.
                delayDry(input,n,silent);
                // Keep an explicitly armed DSP warm during OFF, but do not
                // run DSP on unarmed microphone audio.
                if(allowed&&!api_.process(h,input,output,n,silent?1:0))fault();
                if(!on)std::copy_n(dryPacket_.data(),count,output);
                else if(!allowed)std::fill_n(output,count,0.f);
                // A concurrent state change is silent for this packet, not
                // an unexpected dry/processed voice. Already delivered audio
                // cannot be recalled.
                if(faulted_.load(std::memory_order_acquire)||
                   (on&&!authorized())||state!=systemControl_.load(std::memory_order_acquire))
                    std::fill_n(output,count,0.f);
            }
        }else{
            const bool ok=!faulted_.load(std::memory_order_acquire)&&api_.process(h,input,output,n,silent?1:0)!=0;
            if(!ok){fault();std::fill_n(output,n*channels_,0.f);}
        }
        if(!reader.current()||faulted_.load(std::memory_order_acquire))std::fill_n(output,n*channels_,0.f);
        dst.u32ValidFrameCount=n;
        dst.u32BufferFlags=std::all_of(output,output+n*channels_,[](float v){return v==0.f;})?BUFFER_SILENT:BUFFER_VALID;
    }
};
#ifdef VOX_APO_SERVER
// Resolve only the trusted sibling of this lab DLL, not the working directory.
HMODULE loadSibling(){
    HMODULE self=nullptr;
    if(!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS|GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                           reinterpret_cast<LPCWSTR>(&serverObjects),&self))return nullptr;
    wchar_t path[32768]{};
    const DWORD n=GetModuleFileNameW(self,path,32768);
    if(!n||n>=32768)return nullptr;
    auto* tail=wcsrchr(path,L'\\');
    if(!tail)return nullptr;
    ++tail;
    if(wcscpy_s(tail,32768-(tail-path),L"vox_capture_host.dll"))return nullptr;
    return LoadLibraryExW(path,nullptr,LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR|LOAD_LIBRARY_SEARCH_SYSTEM32);
}
class Factory final:public IClassFactory {
    std::atomic<ULONG> refs_{1};
    ~Factory(){--serverObjects;}
public:
    Factory(){++serverObjects;}
    HRESULT STDMETHODCALLTYPE QueryInterface(REFIID iid,void** out) override {
        if(!out)return E_POINTER;*out=nullptr;
        if(iid!=__uuidof(IUnknown)&&iid!=__uuidof(IClassFactory))return E_NOINTERFACE;
        *out=static_cast<IClassFactory*>(this);AddRef();return S_OK;
    }
    ULONG STDMETHODCALLTYPE AddRef() override{return ++refs_;}
    ULONG STDMETHODCALLTYPE Release() override{auto n=--refs_;if(!n)delete this;return n;}
    HRESULT STDMETHODCALLTYPE CreateInstance(IUnknown* outer,REFIID iid,void** out) override {
        if(!out)return E_POINTER;*out=nullptr;
        if(outer)return CLASS_E_NOAGGREGATION;
        if(iid!=__uuidof(IUnknown)&&iid!=__uuidof(IAudioProcessingObject)&&
           iid!=__uuidof(IAudioProcessingObjectRT)&&iid!=__uuidof(IAudioProcessingObjectConfiguration)&&iid!=__uuidof(IVoxLabVoiceControl)&&iid!=__uuidof(IAudioSystemEffects)&&iid!=__uuidof(IAudioSystemEffects2)&&iid!=__uuidof(IAudioSystemEffects3)&&iid!=__uuidof(IAudioProcessingObjectNotifications))return E_NOINTERFACE;
        HMODULE m=loadSibling();
        if(!m){auto err=GetLastError();return HRESULT_FROM_WIN32(err?err:ERROR_MOD_NOT_FOUND);}
        Api api;
        if(!api.bind(m)){FreeLibrary(m);return HRESULT_FROM_WIN32(ERROR_PROC_NOT_FOUND);}
        auto* p=new(std::nothrow) Prototype(api,m);
        if(!p){FreeLibrary(m);return E_OUTOFMEMORY;}
        const auto hr=p->QueryInterface(iid,out);p->Release();return hr;
    }
    HRESULT STDMETHODCALLTYPE LockServer(BOOL lock) override {
        if(lock){++serverLocks;return S_OK;}
        auto n=serverLocks.load();
        do{if(!n)return E_UNEXPECTED;}while(!serverLocks.compare_exchange_weak(n,n-1));
        return S_OK;
    }
};
} // namespace
STDAPI DllGetClassObject(REFCLSID clsid,REFIID iid,void** out){
    if(!out)return E_POINTER;*out=nullptr;
    if(!IsEqualGUID(clsid,labClsid))return CLASS_E_CLASSNOTAVAILABLE;
    auto* f=new(std::nothrow) Factory;
    if(!f)return E_OUTOFMEMORY;
    const auto hr=f->QueryInterface(iid,out);f->Release();return hr;
}
STDAPI DllCanUnloadNow(){
    return serverObjects.load()==0&&serverLocks.load()==0?S_OK:S_FALSE;
}
// Deliberately no DllRegisterServer or endpoint registration.
#else
struct ReleaseCom {
    void operator()(IUnknown* p) const noexcept{if(p)p->Release();}
};
template<class T>using ComPtr=std::unique_ptr<T,ReleaseCom>;
// Run identical lifecycle/audio assertions through the real COM interfaces.
bool run(IAudioProcessingObject* p,IAudioMediaType* good,IAudioMediaType* bad){
    const auto channelCount=supportedChannels(good);
    if(!channelCount)return false;
    if(!p)return false;
    ComPtr<IAudioProcessingObject> owner(p);
    auto fail=[](int line){std::printf("APO assertion failed at line %d\n",line);return false;};
    auto test=[&](){
        IAudioProcessingObjectConfiguration* config=nullptr;
        if(FAILED(p->QueryInterface(__uuidof(IAudioProcessingObjectConfiguration),reinterpret_cast<void**>(&config))))return fail(__LINE__);
        ComPtr<IAudioProcessingObjectConfiguration> cfg(config);
        IAudioProcessingObjectRT* rawRt=nullptr;
        if(FAILED(p->QueryInterface(__uuidof(IAudioProcessingObjectRT),reinterpret_cast<void**>(&rawRt))))return fail(__LINE__);
        ComPtr<IAudioProcessingObjectRT> rt(rawRt);
        IVoxLabVoiceControl* rawVoice=nullptr;
        if(FAILED(p->QueryInterface(__uuidof(IVoxLabVoiceControl),reinterpret_cast<void**>(&rawVoice))))return fail(__LINE__);
        ComPtr<IVoxLabVoiceControl> voice(rawVoice);
        IAudioSystemEffects2* rawEffects=nullptr;
        if(FAILED(p->QueryInterface(__uuidof(IAudioSystemEffects2),reinterpret_cast<void**>(&rawEffects))))return fail(__LINE__);
        ComPtr<IAudioSystemEffects2> effects(rawEffects);
        struct EventCloser{void operator()(void* h)const noexcept{if(h)CloseHandle(h);}};
        std::unique_ptr<void,EventCloser> effectEvent(CreateEventW(nullptr,FALSE,FALSE,nullptr));
        if(!effectEvent)return fail(__LINE__);
        auto listMatches=[&](UINT expected,HANDLE event){
            LPGUID ids=nullptr;UINT count=99;
            const auto hr=effects->GetEffectsList(&ids,&count,event);
            const bool ok=SUCCEEDED(hr)&&count==expected&&(expected?(ids&&IsEqualGUID(*ids,voiceEffectId)):!ids);
            CoTaskMemFree(ids);return ok;
        };
        if(voice->Arm(-50,-30,0,0)!=E_UNEXPECTED)return fail(__LINE__);
        IUnknown *id1=nullptr,*id2=nullptr;
        if(FAILED(p->QueryInterface(__uuidof(IUnknown),reinterpret_cast<void**>(&id1))))return fail(__LINE__);
        ComPtr<IUnknown> aId(id1);
        if(FAILED(rt->QueryInterface(__uuidof(IUnknown),reinterpret_cast<void**>(&id2))))return fail(__LINE__);
        ComPtr<IUnknown> bId(id2);
        if(id1!=id2)return fail(__LINE__);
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
        APOInitSystemEffects2 init{};
        init.APOInit.cbSize=sizeof(init);init.APOInit.clsid=labClsid;
        init.APOInit.cbSize-=1;
        if(p->Initialize(sizeof(init),reinterpret_cast<BYTE*>(&init))!=E_INVALIDARG)return fail(__LINE__);
        init.APOInit.cbSize=sizeof(init);init.APOInit.clsid=GUID{};
        if(p->Initialize(sizeof(init),reinterpret_cast<BYTE*>(&init))!=E_INVALIDARG)return fail(__LINE__);
        init.APOInit.clsid=labClsid;
        if(p->Initialize(sizeof(init)-1,reinterpret_cast<BYTE*>(&init))!=E_INVALIDARG)return fail(__LINE__);
        if(p->Initialize(sizeof(init),nullptr)!=E_INVALIDARG)return fail(__LINE__);
        if(FAILED(p->Initialize(sizeof(init),reinterpret_cast<BYTE*>(&init)))||SUCCEEDED(p->Initialize(0,nullptr)))return fail(__LINE__);
        if(!listMatches(0,effectEvent.get()))return fail(__LINE__);
        if(effects->GetEffectsList(nullptr,nullptr,nullptr)!=E_POINTER)return fail(__LINE__);
        APO_CONNECTION_DESCRIPTOR a{},b{};
        a.pFormat=good;b.pFormat=bad;a.u32MaxFrameCount=b.u32MaxFrameCount=480;
        APO_CONNECTION_DESCRIPTOR* ap=&a;APO_CONNECTION_DESCRIPTOR* bp=&b;
        if(SUCCEEDED(cfg->LockForProcess(1,&ap,1,&bp)))return fail(__LINE__);
        b.pFormat=good;
        if(FAILED(cfg->LockForProcess(1,&ap,1,&bp)))return fail(__LINE__);
        if(SUCCEEDED(cfg->LockForProcess(1,&ap,1,&bp)))return fail(__LINE__);
        if(FAILED(p->GetInputChannelCount(&channels))||channels!=channelCount)return fail(__LINE__);
        std::array<float,960> x{},y{};
        for(UINT32 i=0;i<480;++i)x[i*channelCount]=.4f*std::sin(6.2831853f*180*i/48000);
        APO_CONNECTION_PROPERTY src{},dst{};
        src.pBuffer=reinterpret_cast<UINT_PTR>(x.data());
        dst.pBuffer=reinterpret_cast<UINT_PTR>(y.data());
        src.u32ValidFrameCount=480;src.u32BufferFlags=BUFFER_VALID;
        APO_CONNECTION_PROPERTY* sp=&src;APO_CONNECTION_PROPERTY* dp=&dst;
        // Default state must remain silent, even with live input.
        for(int i=0;i<20;++i){
            y.fill(1);rt->APOProcess(1,&sp,1,&dp);
            if(dst.u32BufferFlags!=BUFFER_SILENT||dst.u32ValidFrameCount!=480||
               !std::all_of(y.begin(),y.begin()+480*channelCount,[](float v){return v==0.f;}))return fail(__LINE__);
        }
        if(voice->Arm(-50,-30,0,0)!=E_UNEXPECTED||FAILED(cfg->UnlockForProcess()))return fail(__LINE__);
        if(voice->Arm(121,0,0,0)!=E_INVALIDARG||FAILED(voice->Arm(-50,-30,0,0))||
           FAILED(cfg->LockForProcess(1,&ap,1,&bp)))return fail(__LINE__);
        if(WaitForSingleObject(effectEvent.get(),0)!=WAIT_OBJECT_0||!listMatches(1,effectEvent.get()))return fail(__LINE__);
        bool nonzero=false;
        for(int i=0;i<100;++i){
            rt->APOProcess(1,&sp,1,&dp);
            if(dst.u32ValidFrameCount!=480)return fail(__LINE__);
            if(i==0&&dst.u32BufferFlags!=BUFFER_SILENT)return fail(__LINE__);
            if(!std::all_of(y.begin(),y.end(),[](float v){return std::isfinite(v)&&std::abs(v)<=1.f;}))return fail(__LINE__);
            if(channelCount==2)for(UINT32 i=0;i<480;++i)if(y[2*i+1]!=0.f)return fail(__LINE__);
            nonzero|=dst.u32BufferFlags==BUFFER_VALID;
        }
        if(!nonzero)return fail(__LINE__);
        const auto bass=y;
        if(voice->SetVoice(0,0,0,99)!=E_INVALIDARG||FAILED(voice->SetVoice(70,30,0,1)))return fail(__LINE__);
        for(int i=0;i<100;++i)rt->APOProcess(1,&sp,1,&dp);
        if(y==bass||dst.u32BufferFlags!=BUFFER_VALID)return fail(__LINE__);
        if(FAILED(p->Reset()))return fail(__LINE__);
        for(int i=0;i<100;++i)rt->APOProcess(1,&sp,1,&dp);
        if(y==bass||dst.u32BufferFlags!=BUFFER_VALID)return fail(__LINE__);
        if(FAILED(voice->StopVoice())||voice->SetVoice(-50,-30,0,0)!=E_UNEXPECTED)return fail(__LINE__);
        if(WaitForSingleObject(effectEvent.get(),0)!=WAIT_OBJECT_0||!listMatches(0,nullptr))return fail(__LINE__);
        for(int phase=0;phase<3;++phase){
            if(phase==1&&FAILED(p->Reset()))return fail(__LINE__);
            if(phase==2&&(FAILED(cfg->UnlockForProcess())||FAILED(cfg->LockForProcess(1,&ap,1,&bp))))return fail(__LINE__);
            for(int i=0;i<10;++i){
                y.fill(1);rt->APOProcess(1,&sp,1,&dp);
                if(dst.u32BufferFlags!=BUFFER_SILENT||
                   !std::all_of(y.begin(),y.begin()+480*channelCount,[](float v){return v==0.f;}))return fail(__LINE__);
            }
        }
        if(FAILED(cfg->UnlockForProcess())||FAILED(voice->Arm(-50,-30,0,0))||
           FAILED(cfg->LockForProcess(1,&ap,1,&bp)))return fail(__LINE__);
        std::puts("APO_VOICE_CONTROL_PASS");
        // Exercise in-place packets with separate and aliased metadata.
        if(FAILED(p->Reset()))return fail(__LINE__);
        y=x;dst.pBuffer=reinterpret_cast<UINT_PTR>(y.data());
        src.pBuffer=dst.pBuffer;src.u32ValidFrameCount=480;src.u32BufferFlags=BUFFER_VALID;
        rt->APOProcess(1,&sp,1,&dp);
        if(dst.u32ValidFrameCount!=480||dst.u32BufferFlags!=BUFFER_SILENT)return fail(__LINE__);
        y=x;src.u32ValidFrameCount=480;src.u32BufferFlags=BUFFER_VALID;
        rt->APOProcess(1,&sp,1,&sp);
        if(src.u32ValidFrameCount!=480)return fail(__LINE__);
        src.pBuffer=reinterpret_cast<UINT_PTR>(x.data());
        src.u32ValidFrameCount=480;src.u32BufferFlags=BUFFER_VALID;
        if(FAILED(p->Reset()))return fail(__LINE__);
        rt->APOProcess(1,&sp,1,&dp);
        if(dst.u32BufferFlags!=BUFFER_SILENT)return fail(__LINE__);
        src.pBuffer=0;src.u32BufferFlags=BUFFER_SILENT;
        rt->APOProcess(1,&sp,1,&dp);
        if(dst.u32ValidFrameCount!=480)return fail(__LINE__);
        src.u32ValidFrameCount=481;y.fill(1.f);
        rt->APOProcess(1,&sp,1,&dp);
        if(dst.u32ValidFrameCount||dst.u32BufferFlags!=BUFFER_INVALID||y[0]!=1.f)return fail(__LINE__);
        src.u32ValidFrameCount=480;
        rt->APOProcess(1,&sp,1,&dp);
        if(dst.u32BufferFlags!=BUFFER_SILENT||y[0]!=0.f)return fail(__LINE__);
        // A malformed packet is a terminal fault, not a way to resume after Reset.
        src.pBuffer=reinterpret_cast<UINT_PTR>(x.data());src.u32BufferFlags=BUFFER_VALID;
        if(voice->SetVoice(-50,-30,0,0)!=E_UNEXPECTED)return fail(__LINE__);
        for(int phase=0;phase<2;++phase){
            if(phase==0&&FAILED(p->Reset()))return fail(__LINE__);
            if(phase==1&&(FAILED(cfg->UnlockForProcess())||FAILED(cfg->LockForProcess(1,&ap,1,&bp))))return fail(__LINE__);
            for(int i=0;i<20;++i){
                y.fill(1);rt->APOProcess(1,&sp,1,&dp);
                if(dst.u32ValidFrameCount!=480||dst.u32BufferFlags!=BUFFER_SILENT||
                   !std::all_of(y.begin(),y.begin()+480*channelCount,[](float v){return v==0.f;}))return fail(__LINE__);
            }
        }
        if(FAILED(cfg->UnlockForProcess())||FAILED(voice->Arm(-50,-30,0,0))||
           FAILED(cfg->LockForProcess(1,&ap,1,&bp)))return fail(__LINE__);
        for(int i=0;i<40;++i)rt->APOProcess(1,&sp,1,&dp);
        if(dst.u32BufferFlags!=BUFFER_VALID)return fail(__LINE__);
        if(WaitForSingleObject(effectEvent.get(),0)!=WAIT_TIMEOUT||!listMatches(1,nullptr))return fail(__LINE__);
        std::puts("APO_EFFECT_DISCOVERY_PASS");
        std::puts("APO_FAULT_LATCH_PASS");
        return SUCCEEDED(cfg->UnlockForProcess());
    };
    return test();
}
// Real SDK control and processing interfaces, synthetic host only.
bool runCapx(IAudioProcessingObject* p,IAudioMediaType* fmt,bool raw){
    if(!p)return false;
    ComPtr<IAudioProcessingObject> owner(p);
    auto fail=[](int line){std::printf("CAPX assertion failed at line %d\n",line);return false;};
    const UINT32 channels=supportedChannels(fmt),samples=480*channels;
    IAudioSystemEffects3* fx0=nullptr;IVoxLabVoiceControl* v0=nullptr;
    IAudioProcessingObjectConfiguration* c0=nullptr;IAudioProcessingObjectRT* rt0=nullptr;
    if(FAILED(p->QueryInterface(__uuidof(IAudioSystemEffects3),reinterpret_cast<void**>(&fx0))))return fail(__LINE__);
    ComPtr<IAudioSystemEffects3> fx(fx0);
    if(FAILED(p->QueryInterface(__uuidof(IVoxLabVoiceControl),reinterpret_cast<void**>(&v0))))return fail(__LINE__);
    ComPtr<IVoxLabVoiceControl> voice(v0);
    if(FAILED(p->QueryInterface(__uuidof(IAudioProcessingObjectConfiguration),reinterpret_cast<void**>(&c0))))return fail(__LINE__);
    ComPtr<IAudioProcessingObjectConfiguration> cfg(c0);
    if(FAILED(p->QueryInterface(__uuidof(IAudioProcessingObjectRT),reinterpret_cast<void**>(&rt0))))return fail(__LINE__);
    ComPtr<IAudioProcessingObjectRT> rt(rt0);
    APOInitSystemEffects3 init{};init.APOInit.cbSize=sizeof(init);init.APOInit.clsid=labClsid;
    if(raw)init.AudioProcessingMode=rawModeId;
    if(FAILED(p->Initialize(sizeof(init),reinterpret_cast<BYTE*>(&init))))return fail(__LINE__);
    HNSTIME latency=0;
    if(FAILED(p->GetLatency(&latency))||latency!=(raw?0:600000))return fail(__LINE__);
    struct CloseEvent{void operator()(void* h)const noexcept{if(h)CloseHandle(h);}};
    std::unique_ptr<void,CloseEvent> event(CreateEventW(nullptr,FALSE,FALSE,nullptr));
    std::unique_ptr<void,CloseEvent> legacyEvent(CreateEventW(nullptr,FALSE,FALSE,nullptr));
    if(!event||!legacyEvent)return fail(__LINE__);
    LPGUID active=nullptr;UINT activeCount=99;
    if(FAILED(fx->GetEffectsList(&active,&activeCount,legacyEvent.get()))||active||activeCount)return fail(__LINE__);
    auto list=[&](bool on,bool controllable){
        AUDIO_SYSTEMEFFECT* items=nullptr;UINT count=99;
        auto hr=fx->GetControllableSystemEffectsList(&items,&count,event.get());
        bool ok=SUCCEEDED(hr)&&(raw?(count==0&&!items):(count==1&&items&&
            IsEqualGUID(items->id,voiceEffectId)&&!!items->canSetState==controllable&&
            items->state==(on?AUDIO_SYSTEMEFFECT_STATE_ON:AUDIO_SYSTEMEFFECT_STATE_OFF)));
        CoTaskMemFree(items);return ok;
    };
    if(!list(false,false)||fx->SetAudioSystemEffectState(voiceEffectId,AUDIO_SYSTEMEFFECT_STATE_ON)!=E_UNEXPECTED)return fail(__LINE__);
    if(raw&&voice->Arm(-50,-30,0,0)!=E_UNEXPECTED)return fail(__LINE__);
    APO_CONNECTION_DESCRIPTOR desc{};desc.pFormat=fmt;desc.u32MaxFrameCount=480;
    APO_CONNECTION_DESCRIPTOR* ptr=&desc;
    if(FAILED(cfg->LockForProcess(1,&ptr,1,&ptr)))return fail(__LINE__);
    std::array<float,960> x{},y{};
    for(UINT32 i=0;i<samples;++i)x[i]=.25f*std::sin(float(i+1)*.063f);
    APO_CONNECTION_PROPERTY src{},dst{};src.pBuffer=reinterpret_cast<UINT_PTR>(x.data());
    dst.pBuffer=reinterpret_cast<UINT_PTR>(y.data());src.u32ValidFrameCount=480;src.u32BufferFlags=BUFFER_VALID;
    APO_CONNECTION_PROPERTY *sp=&src,*dp=&dst;
    auto process=[&](){rt->APOProcess(1,&sp,1,&dp);return dst.u32ValidFrameCount==480;};
    auto zeros=[&](){return std::all_of(y.begin(),y.begin()+samples,[](float a){return a==0.f;});};
    auto dry=[&](){return std::equal(x.begin(),x.begin()+samples,y.begin());};
    for(int i=0;i<10;++i)if(!process()||((raw||i>=6)?!dry():!zeros()))return fail(__LINE__);
    if(raw){
        src.u32BufferFlags=BUFFER_SILENT;src.pBuffer=0;
        if(!process()||!zeros()||FAILED(cfg->UnlockForProcess()))return fail(__LINE__);
        std::puts("APO_CAPX_RAW_PASS");return true;
    }
    if(FAILED(cfg->UnlockForProcess())||FAILED(voice->Arm(-50,-30,0,0))||
       WaitForSingleObject(event.get(),0)!=WAIT_OBJECT_0||WaitForSingleObject(legacyEvent.get(),0)!=WAIT_OBJECT_0||!list(true,true)||
       FAILED(cfg->LockForProcess(1,&ptr,1,&ptr)))return fail(__LINE__);
    for(int i=0;i<40;++i)if(!process())return fail(__LINE__);
    if(zeros()||dry())return fail(__LINE__);
    if(fx->SetAudioSystemEffectState(GUID{},AUDIO_SYSTEMEFFECT_STATE_OFF)!=HRESULT_FROM_WIN32(ERROR_NOT_FOUND))return fail(__LINE__);
    if(FAILED(fx->SetAudioSystemEffectState(voiceEffectId,AUDIO_SYSTEMEFFECT_STATE_OFF))||
       WaitForSingleObject(event.get(),0)!=WAIT_OBJECT_0||WaitForSingleObject(legacyEvent.get(),0)!=WAIT_OBJECT_0||!list(false,true)||!process()||!dry())return fail(__LINE__);
    if(FAILED(fx->SetAudioSystemEffectState(voiceEffectId,AUDIO_SYSTEMEFFECT_STATE_ON))||
       WaitForSingleObject(event.get(),0)!=WAIT_OBJECT_0||WaitForSingleObject(legacyEvent.get(),0)!=WAIT_OBJECT_0||!list(true,true)||!process()||dry()||zeros())return fail(__LINE__);
    if(FAILED(voice->StopVoice())||!list(false,false)||!process()||!dry()||
       fx->SetAudioSystemEffectState(voiceEffectId,AUDIO_SYSTEMEFFECT_STATE_ON)!=E_UNEXPECTED)return fail(__LINE__);
    // Fault must remain silent, even on dry path, until explicit rearm.
    src.u32ValidFrameCount=481;rt->APOProcess(1,&sp,1,&dp);
    if(dst.u32BufferFlags!=BUFFER_INVALID||dst.u32ValidFrameCount!=0)return fail(__LINE__);
    src.u32ValidFrameCount=480;
    for(int i=0;i<10;++i)if(!process()||!zeros())return fail(__LINE__);
    if(FAILED(p->Reset())||!process()||!zeros()||FAILED(cfg->UnlockForProcess())||
       FAILED(voice->Arm(-50,-30,0,0))||FAILED(cfg->LockForProcess(1,&ptr,1,&ptr)))return fail(__LINE__);
    for(int i=0;i<40;++i)if(!process())return fail(__LINE__);
    if(zeros()||FAILED(cfg->UnlockForProcess()))return fail(__LINE__);
    std::puts("APO_CAPX_BYPASS_PASS");return true;
}
// Isolated fake Windows endpoint and actual in-memory IPropertyStore.
// No device/registry changes. Tests use SDK notification structs end-to-end.
class MemoryEndpoint final:public IMMDevice,public IMMEndpoint,public IAudioSystemEffectsPropertyStore {
    std::atomic<ULONG> refs_{1};
    IPropertyStore* store_;
    const wchar_t* id_;
    EDataFlow flow_;
    ~MemoryEndpoint(){store_->Release();}
public:
    MemoryEndpoint(IPropertyStore* store,const wchar_t* id,EDataFlow flow=eCapture):store_(store),id_(id),flow_(flow){store_->AddRef();}
    HRESULT STDMETHODCALLTYPE QueryInterface(REFIID iid,void** out) override{
        if(!out)return E_POINTER;*out=nullptr;
        if(iid==__uuidof(IUnknown)||iid==__uuidof(IMMDevice))*out=static_cast<IMMDevice*>(this);
        else if(iid==__uuidof(IMMEndpoint))*out=static_cast<IMMEndpoint*>(this);
        else if(iid==__uuidof(IAudioSystemEffectsPropertyStore))*out=static_cast<IAudioSystemEffectsPropertyStore*>(this);
        else return E_NOINTERFACE;
        AddRef();return S_OK;
    }
    ULONG STDMETHODCALLTYPE AddRef() override{return ++refs_;}
    ULONG STDMETHODCALLTYPE Release() override{auto n=--refs_;if(!n)delete this;return n;}
    HRESULT STDMETHODCALLTYPE Activate(REFIID iid,DWORD context,PROPVARIANT* p,void** out) override{
        if(!out)return E_POINTER;*out=nullptr;
        if(iid!=__uuidof(IAudioSystemEffectsPropertyStore)||context!=CLSCTX_INPROC_SERVER||
           !p||p->vt!=VT_CLSID||!p->puuid||!IsEqualGUID(*p->puuid,voxlease::contextId))return E_INVALIDARG;
        return QueryInterface(iid,out);
    }
    HRESULT STDMETHODCALLTYPE OpenPropertyStore(DWORD,IPropertyStore** out) override{if(out)*out=nullptr;return E_NOTIMPL;}
    HRESULT STDMETHODCALLTYPE GetId(LPWSTR* out) override{
        if(!out)return E_POINTER;*out=nullptr;
        size_t bytes=(wcslen(id_)+1)*sizeof(wchar_t);
        *out=static_cast<LPWSTR>(CoTaskMemAlloc(bytes));if(!*out)return E_OUTOFMEMORY;
        std::memcpy(*out,id_,bytes);return S_OK;
    }
    HRESULT STDMETHODCALLTYPE GetState(DWORD* out) override{if(!out)return E_POINTER;*out=DEVICE_STATE_ACTIVE;return S_OK;}
    HRESULT STDMETHODCALLTYPE GetDataFlow(EDataFlow* out) override{if(!out)return E_POINTER;*out=flow_;return S_OK;}
    HRESULT STDMETHODCALLTYPE OpenDefaultPropertyStore(DWORD,IPropertyStore** out) override{if(out)*out=nullptr;return E_NOTIMPL;}
    HRESULT STDMETHODCALLTYPE OpenUserPropertyStore(DWORD,IPropertyStore** out) override{if(out)*out=nullptr;return E_NOTIMPL;}
    HRESULT STDMETHODCALLTYPE OpenVolatilePropertyStore(DWORD mode,IPropertyStore** out) override{
        if(!out)return E_POINTER;*out=nullptr;if(mode!=STGM_READ)return E_ACCESSDENIED;
        store_->AddRef();*out=store_;return S_OK;
    }
    HRESULT STDMETHODCALLTYPE ResetUserPropertyStore()override{return E_NOTIMPL;}
    HRESULT STDMETHODCALLTYPE ResetVolatilePropertyStore()override{return E_NOTIMPL;}
    HRESULT STDMETHODCALLTYPE RegisterPropertyChangeNotification(IAudioSystemEffectsPropertyChangeNotificationClient*)override{return E_NOTIMPL;}
    HRESULT STDMETHODCALLTYPE UnregisterPropertyChangeNotification(IAudioSystemEffectsPropertyChangeNotificationClient*)override{return E_NOTIMPL;}
};
class MemoryCollection final:public IMMDeviceCollection {
    std::atomic<ULONG> refs_{1};IMMDevice* device_;
    ~MemoryCollection(){device_->Release();}
public:
    explicit MemoryCollection(IMMDevice* device):device_(device){device_->AddRef();}
    HRESULT STDMETHODCALLTYPE QueryInterface(REFIID iid,void** out)override{
        if(!out)return E_POINTER;*out=nullptr;
        if(iid!=__uuidof(IUnknown)&&iid!=__uuidof(IMMDeviceCollection))return E_NOINTERFACE;
        *out=static_cast<IMMDeviceCollection*>(this);AddRef();return S_OK;
    }
    ULONG STDMETHODCALLTYPE AddRef()override{return ++refs_;}
    ULONG STDMETHODCALLTYPE Release()override{auto n=--refs_;if(!n)delete this;return n;}
    HRESULT STDMETHODCALLTYPE GetCount(UINT* count)override{if(!count)return E_POINTER;*count=1;return S_OK;}
    HRESULT STDMETHODCALLTYPE Item(UINT i,IMMDevice** out)override{
        if(!out)return E_POINTER;*out=nullptr;if(i)return E_INVALIDARG;
        device_->AddRef();*out=device_;return S_OK;
    }
};
bool runLeaseEndpoint(IAudioProcessingObject* p,IAudioMediaType* fmt){
    if(!p)return false;
    ComPtr<IAudioProcessingObject> owner(p);
    auto fail=[](int line){std::printf("LEASE_ENDPOINT_FAIL line %d\n",line);return false;};
    IPropertyStore* rawStore=nullptr;
    if(FAILED(PSCreateMemoryPropertyStore(__uuidof(IPropertyStore),reinterpret_cast<void**>(&rawStore))))return fail(__LINE__);
    ComPtr<IPropertyStore> store(rawStore);
    auto write=[&](bool on,unsigned seconds){
        const auto now=GetTickCount64();
        voxlease::Command cmd{-50,-30,0,0,on,on?(now/1000+seconds)*1000:0};
        std::uint64_t wire=0;
        if(!voxlease::encode(cmd,now,wire))return false;
        PROPVARIANT v{};v.vt=VT_UI8;v.uhVal.QuadPart=wire;
        return SUCCEEDED(store->SetValue(voxlease::commandKey,v));
    };
    if(!write(false,0))return fail(__LINE__);
    ComPtr<IMMDevice> endpoint(new(std::nothrow) MemoryEndpoint(store.get(),L"lab-capture"));
    ComPtr<IMMDevice> other(new(std::nothrow) MemoryEndpoint(store.get(),L"other-capture"));
    ComPtr<IMMDevice> render(new(std::nothrow) MemoryEndpoint(store.get(),L"lab-render",eRender));
    if(!endpoint||!other||!render||voxlease::captureDevice(render.get())!=E_INVALIDARG)return fail(__LINE__);
    ComPtr<IMMDeviceCollection> collection(new(std::nothrow) MemoryCollection(endpoint.get()));
    if(!collection)return fail(__LINE__);
    IAudioSystemEffects3* fx0=nullptr;IAudioProcessingObjectNotifications* nt0=nullptr;
    IVoxLabVoiceControl* v0=nullptr;IAudioProcessingObjectConfiguration* c0=nullptr;IAudioProcessingObjectRT* rt0=nullptr;
    if(FAILED(p->QueryInterface(__uuidof(IAudioSystemEffects3),reinterpret_cast<void**>(&fx0))))return fail(__LINE__);
    ComPtr<IAudioSystemEffects3> fx(fx0);
    if(FAILED(p->QueryInterface(__uuidof(IAudioProcessingObjectNotifications),reinterpret_cast<void**>(&nt0))))return fail(__LINE__);
    ComPtr<IAudioProcessingObjectNotifications> notify(nt0);
    if(FAILED(p->QueryInterface(__uuidof(IVoxLabVoiceControl),reinterpret_cast<void**>(&v0))))return fail(__LINE__);
    ComPtr<IVoxLabVoiceControl> voice(v0);
    if(FAILED(p->QueryInterface(__uuidof(IAudioProcessingObjectConfiguration),reinterpret_cast<void**>(&c0))))return fail(__LINE__);
    ComPtr<IAudioProcessingObjectConfiguration> cfg(c0);
    if(FAILED(p->QueryInterface(__uuidof(IAudioProcessingObjectRT),reinterpret_cast<void**>(&rt0))))return fail(__LINE__);
    ComPtr<IAudioProcessingObjectRT> rt(rt0);
    APOInitSystemEffects3 init{};init.APOInit.cbSize=sizeof(init);init.APOInit.clsid=labClsid;
    init.pDeviceCollection=collection.get();
    // Failed render binding must not poison later capture initialization.
    ComPtr<IMMDeviceCollection> renderCollection(new(std::nothrow) MemoryCollection(render.get()));
    if(!renderCollection)return fail(__LINE__);
    init.pDeviceCollection=renderCollection.get();
    init.AudioProcessingMode=rawModeId;
    if(p->Initialize(sizeof(init),reinterpret_cast<BYTE*>(&init))!=E_INVALIDARG)return fail(__LINE__);
    init.pDeviceCollection=collection.get();init.AudioProcessingMode=GUID{};
    if(FAILED(p->Initialize(sizeof(init),reinterpret_cast<BYTE*>(&init)))||
       voice->Arm(-50,-30,0,0)!=E_UNEXPECTED||voice->StopVoice()!=E_UNEXPECTED)return fail(__LINE__);
    APO_NOTIFICATION_DESCRIPTOR* descs=nullptr;DWORD count=0;
    if(FAILED(notify->GetApoNotificationRegistrationInfo(&descs,&count))||!descs||count!=1)return fail(__LINE__);
    const bool registered=descs->type==APO_NOTIFICATION_TYPE_SYSTEM_EFFECTS_PROPERTY_CHANGE&&
        descs->audioSystemEffectsPropertyChange.device==endpoint.get()&&
        IsEqualGUID(descs->audioSystemEffectsPropertyChange.propertyStoreContext,voxlease::contextId);
    descs->audioSystemEffectsPropertyChange.device->Release();CoTaskMemFree(descs);
    if(!registered)return fail(__LINE__);
    const auto channels=supportedChannels(fmt),samples=480*channels;
    APO_CONNECTION_DESCRIPTOR desc{};desc.pFormat=fmt;desc.u32MaxFrameCount=480;
    APO_CONNECTION_DESCRIPTOR* ptr=&desc;
    if(FAILED(cfg->LockForProcess(1,&ptr,1,&ptr)))return fail(__LINE__);
    std::array<float,960> x{},y{};for(UINT32 i=0;i<samples;++i)x[i]=.25f*std::sin(float(i+1)*.063f);
    APO_CONNECTION_PROPERTY src{},dst{};src.pBuffer=reinterpret_cast<UINT_PTR>(x.data());
    dst.pBuffer=reinterpret_cast<UINT_PTR>(y.data());src.u32ValidFrameCount=480;src.u32BufferFlags=BUFFER_VALID;
    APO_CONNECTION_PROPERTY *sp=&src,*dp=&dst;
    auto process=[&](int blocks){for(int i=0;i<blocks;++i){rt->APOProcess(1,&sp,1,&dp);if(dst.u32ValidFrameCount!=480)return false;}return true;};
    auto zeros=[&](){return std::all_of(y.begin(),y.begin()+samples,[](float a){return a==0.f;});};
    auto dry=[&](){return std::equal(x.begin(),x.begin()+samples,y.begin());};
    auto wet=[&](){return !zeros()&&!dry();};
    if(!process(10)||!dry())return fail(__LINE__);
    APO_NOTIFICATION notification{};notification.type=APO_NOTIFICATION_TYPE_SYSTEM_EFFECTS_PROPERTY_CHANGE;
    auto& n=notification.audioSystemEffectsPropertyChange;
    n.endpoint=other.get();n.propertyStoreContext=voxlease::contextId;
    n.propertyStoreType=AUDIO_SYSTEMEFFECTS_PROPERTYSTORE_TYPE_VOLATILE;
    n.propertyKey=voxlease::commandKey;n.propertyStore=store.get();
    if(!write(true,8))return fail(__LINE__);
    notify->HandleNotification(&notification);if(!process(8)||!dry())return fail(__LINE__);
    n.endpoint=endpoint.get();n.propertyStoreContext=GUID{};
    notify->HandleNotification(&notification);if(!process(8)||!dry())return fail(__LINE__);
    n.propertyStoreContext=voxlease::contextId;n.propertyStoreType=AUDIO_SYSTEMEFFECTS_PROPERTYSTORE_TYPE_USER;
    notify->HandleNotification(&notification);if(!process(8)||!dry())return fail(__LINE__);
    n.propertyStoreType=AUDIO_SYSTEMEFFECTS_PROPERTYSTORE_TYPE_VOLATILE;n.propertyKey.pid++;
    notify->HandleNotification(&notification);if(!process(8)||!dry())return fail(__LINE__);
    n.propertyKey=voxlease::commandKey;
    notify->HandleNotification(&notification);if(!process(40)||!wet())return fail(__LINE__);
    if(FAILED(fx->SetAudioSystemEffectState(voiceEffectId,AUDIO_SYSTEMEFFECT_STATE_OFF))||!process(8)||!dry())return fail(__LINE__);
    if(!write(true,8))return fail(__LINE__);notify->HandleNotification(&notification);
    if(!process(8)||!dry())return fail(__LINE__); // heartbeat preserves explicit OFF
    if(FAILED(fx->SetAudioSystemEffectState(voiceEffectId,AUDIO_SYSTEMEFFECT_STATE_ON))||!process(8)||!wet())return fail(__LINE__);
    // Bad type must mute, not revert to dry or auto-recover from a heartbeat.
    PROPVARIANT malformed{};malformed.vt=VT_UI4;malformed.ulVal=1;
    if(FAILED(store->SetValue(voxlease::commandKey,malformed)))return fail(__LINE__);
    notify->HandleNotification(&notification);if(!process(8)||!zeros())return fail(__LINE__);
    if(!write(true,8))return fail(__LINE__);notify->HandleNotification(&notification);
    if(!process(8)||!zeros())return fail(__LINE__);
    if(!write(false,0))return fail(__LINE__);notify->HandleNotification(&notification);
    if(!process(8)||!dry())return fail(__LINE__);
    if(!write(true,2))return fail(__LINE__);notify->HandleNotification(&notification);
    // Previous session ended with nonzero input. New session begins silent;
    // not one sample of the old DSP history may emerge.
    src.u32BufferFlags=BUFFER_SILENT;src.pBuffer=0;
    for(int i=0;i<30;++i)if(!process(1)||!zeros())return fail(__LINE__);
    src.u32BufferFlags=BUFFER_VALID;src.pBuffer=reinterpret_cast<UINT_PTR>(x.data());
    if(!process(40)||!wet())return fail(__LINE__);
    Sleep(2100);if(!process(8)||!zeros())return fail(__LINE__);
    if(!write(true,8))return fail(__LINE__);notify->HandleNotification(&notification);
    if(!process(8)||!zeros())return fail(__LINE__);
    if(!write(false,0))return fail(__LINE__);notify->HandleNotification(&notification);
    if(!process(8)||!dry()||FAILED(cfg->UnlockForProcess()))return fail(__LINE__);
    std::puts("APO_LEASE_ENDPOINT_PASS");return true;
}
bool runLegacyEndpoint(IAudioProcessingObject* p,IAudioMediaType* fmt,bool v2){
    if(!p)return false;ComPtr<IAudioProcessingObject> owner(p);
    auto fail=[](int line){std::printf("LEGACY_ENDPOINT_FAIL %d\n",line);return false;};
    IPropertyStore* s=nullptr;
    if(FAILED(PSCreateMemoryPropertyStore(__uuidof(IPropertyStore),reinterpret_cast<void**>(&s))))return fail(__LINE__);
    ComPtr<IPropertyStore> store(s);
    ComPtr<IMMDevice> endpoint(new(std::nothrow) MemoryEndpoint(s,L"legacy-capture"));
    if(!endpoint)return fail(__LINE__);
    ComPtr<IMMDeviceCollection> collection(new(std::nothrow) MemoryCollection(endpoint.get()));
    if(!collection)return fail(__LINE__);
    HRESULT hr;
    if(v2){
        APOInitSystemEffects2 init{};init.APOInit.cbSize=sizeof(init);init.APOInit.clsid=labClsid;init.pDeviceCollection=collection.get();
        hr=p->Initialize(sizeof(init),reinterpret_cast<BYTE*>(&init));
    }else{
        APOInitSystemEffects init{};init.APOInit.cbSize=sizeof(init);init.APOInit.clsid=labClsid;init.pDeviceCollection=collection.get();
        hr=p->Initialize(sizeof(init),reinterpret_cast<BYTE*>(&init));
    }
    HNSTIME latency=-1;
    if(FAILED(hr)||FAILED(p->GetLatency(&latency))||latency!=0)return fail(__LINE__);
    IVoxLabVoiceControl* v=nullptr;IAudioProcessingObjectConfiguration* c=nullptr;IAudioProcessingObjectRT* r=nullptr;
    if(FAILED(p->QueryInterface(__uuidof(IVoxLabVoiceControl),reinterpret_cast<void**>(&v))))return fail(__LINE__);
    ComPtr<IVoxLabVoiceControl> voice(v);
    if(v->Arm(-50,-30,0,0)!=E_UNEXPECTED||v->StopVoice()!=E_UNEXPECTED)return fail(__LINE__);
    if(FAILED(p->QueryInterface(__uuidof(IAudioProcessingObjectConfiguration),reinterpret_cast<void**>(&c))))return fail(__LINE__);
    ComPtr<IAudioProcessingObjectConfiguration> cfg(c);
    if(FAILED(p->QueryInterface(__uuidof(IAudioProcessingObjectRT),reinterpret_cast<void**>(&r))))return fail(__LINE__);
    ComPtr<IAudioProcessingObjectRT> rt(r);
    APO_CONNECTION_DESCRIPTOR desc{};desc.pFormat=fmt;desc.u32MaxFrameCount=480;
    APO_CONNECTION_DESCRIPTOR* ptr=&desc;
    if(FAILED(c->LockForProcess(1,&ptr,1,&ptr)))return fail(__LINE__);
    const auto samples=480*supportedChannels(fmt);
    std::array<float,960> x{},y{};for(UINT32 i=0;i<samples;++i)x[i]=.25f*std::sin(float(i+1)*.063f);
    APO_CONNECTION_PROPERTY src{},dst{};src.pBuffer=reinterpret_cast<UINT_PTR>(x.data());dst.pBuffer=reinterpret_cast<UINT_PTR>(y.data());
    src.u32ValidFrameCount=480;src.u32BufferFlags=BUFFER_VALID;
    APO_CONNECTION_PROPERTY *sp=&src,*dp=&dst;r->APOProcess(1,&sp,1,&dp);
    if(dst.u32ValidFrameCount!=480||dst.u32BufferFlags!=BUFFER_VALID||!std::equal(x.begin(),x.begin()+samples,y.begin()))return fail(__LINE__);
    src.u32BufferFlags=BUFFER_SILENT;src.pBuffer=0;r->APOProcess(1,&sp,1,&dp);
    if(dst.u32BufferFlags!=BUFFER_SILENT||!std::all_of(y.begin(),y.begin()+samples,[](float a){return a==0.f;}))return fail(__LINE__);
    if(FAILED(c->UnlockForProcess()))return fail(__LINE__);
    std::puts(v2?"APO_LEGACY2_PASSTHROUGH_PASS":"APO_LEGACY1_PASSTHROUGH_PASS");return true;
}
bool runFactory(const wchar_t* path,IAudioMediaType* good,IAudioMediaType* bad){
    HMODULE m=LoadLibraryExW(path,nullptr,LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR|LOAD_LIBRARY_SEARCH_SYSTEM32);
    if(!m){std::printf("APO DLL load failed %lu\n",GetLastError());return false;}
    using GetClass=HRESULT(WINAPI*)(REFCLSID,REFIID,void**);
    using CanUnload=HRESULT(WINAPI*)();
    auto get=reinterpret_cast<GetClass>(GetProcAddress(m,"DllGetClassObject"));
    auto can=reinterpret_cast<CanUnload>(GetProcAddress(m,"DllCanUnloadNow"));
    bool ok=false;
    if(get&&can&&!GetProcAddress(m,"DllRegisterServer")){
        ok=[&](){
            if(can()!=S_OK)return false;
            IClassFactory* raw=nullptr;
            GUID wrong{};
            if(get(wrong,__uuidof(IClassFactory),reinterpret_cast<void**>(&raw))!=CLASS_E_CLASSNOTAVAILABLE||raw)return false;
            if(get(labClsid,__uuidof(IClassFactory),reinterpret_cast<void**>(&raw))!=S_OK||!raw)return false;
            ComPtr<IClassFactory> factory(raw);
            if(can()!=S_FALSE)return false;
            void* rejected=nullptr;
            if(factory->CreateInstance(factory.get(),__uuidof(IAudioProcessingObject),&rejected)!=CLASS_E_NOAGGREGATION||rejected)return false;
            if(factory->CreateInstance(nullptr,__uuidof(IClassFactory),&rejected)!=E_NOINTERFACE||rejected)return false;
            if(factory->LockServer(FALSE)!=E_UNEXPECTED||factory->LockServer(TRUE)!=S_OK)return false;
            IAudioProcessingObject* object=nullptr;
            const auto created=factory->CreateInstance(nullptr,__uuidof(IAudioProcessingObject),reinterpret_cast<void**>(&object));
            const bool unlocked=factory->LockServer(FALSE)==S_OK;
            if(FAILED(created)||!object)return false;
            factory.reset();
            const bool held=can()==S_FALSE;
            const bool processed=run(object,good,bad); // takes ownership
            if(!held||!processed||can()!=S_OK)return false;
            raw=nullptr;
            if(get(labClsid,__uuidof(IClassFactory),reinterpret_cast<void**>(&raw))!=S_OK||!raw)return false;
            factory.reset(raw);
            object=nullptr;
            if(FAILED(factory->CreateInstance(nullptr,__uuidof(IAudioProcessingObject),reinterpret_cast<void**>(&object))))return false;
            const bool capx=runCapx(object,good,false);
            object=nullptr;
            if(FAILED(factory->CreateInstance(nullptr,__uuidof(IAudioProcessingObject),reinterpret_cast<void**>(&object))))return false;
            const bool rawPassed=runCapx(object,good,true);
            bool leasePassed=true;
            if(supportedChannels(good)==1){
                object=nullptr;
                if(FAILED(factory->CreateInstance(nullptr,__uuidof(IAudioProcessingObject),reinterpret_cast<void**>(&object))))return false;
                leasePassed=runLeaseEndpoint(object,good);
            }
            factory.reset();
            return unlocked&&processed&&capx&&rawPassed&&leasePassed&&can()==S_OK;
        }();
    }
    // Never unload while a buggy object or server lock still exists.
    if(can&&can()==S_OK)FreeLibrary(m);
    std::puts(ok?"APO_COM_FACTORY_PASS":"APO_COM_FACTORY_FAIL");
    return ok;
}
}
int wmain(int argc,wchar_t** argv){
    if(argc!=3)return 2;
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
    IAudioMediaType *good=nullptr,*bad=nullptr,*stereo=nullptr;
    HRESULT hr=CreateAudioMediaTypeFromUncompressedAudioFormat(&fmt,&good);
    fmt.fFramesPerSecond=44100;
    if(SUCCEEDED(hr))hr=CreateAudioMediaTypeFromUncompressedAudioFormat(&fmt,&bad);
    fmt.fFramesPerSecond=48000;fmt.dwSamplesPerFrame=2;fmt.dwChannelMask=3;
    if(SUCCEEDED(hr))hr=CreateAudioMediaTypeFromUncompressedAudioFormat(&fmt,&stereo);
    if(FAILED(hr))std::printf("CreateAudioMediaType failed: 0x%08lx\n",static_cast<unsigned long>(hr));
    bool ok=SUCCEEDED(hr)&&run(new(std::nothrow) Prototype(api),good,bad);
    if(ok){
        // A discovery-only object must not acquire processing state.
        auto* raw=new(std::nothrow) Prototype(api);
        ComPtr<IAudioProcessingObject> discovery(raw);
        APOInitSystemEffects2 init{};
        init.APOInit.cbSize=sizeof(init);init.APOInit.clsid=labClsid;init.InitializeForDiscoveryOnly=TRUE;
        APO_CONNECTION_DESCRIPTOR desc{};desc.pFormat=good;desc.u32MaxFrameCount=480;
        APO_CONNECTION_DESCRIPTOR* ptr=&desc;
        ok=raw&&SUCCEEDED(raw->Initialize(sizeof(init),reinterpret_cast<BYTE*>(&init)))&&
            raw->LockForProcess(1,&ptr,1,&ptr)==E_UNEXPECTED;
        std::puts(ok?"APO_DISCOVERY_GATE_PASS":"APO_DISCOVERY_GATE_FAIL");
    }
    if(ok){
        // Windows 11 initialization envelope: no host pointer dereferences.
        auto* raw=new(std::nothrow) Prototype(api);
        ComPtr<IAudioProcessingObject> discovery(raw);
        APOInitSystemEffects3 init{};
        init.APOInit.cbSize=sizeof(init);init.APOInit.clsid=labClsid;
        init.InitializeForDiscoveryOnly=2;
        ok=raw&&raw->Initialize(sizeof(init),reinterpret_cast<BYTE*>(&init))==E_INVALIDARG;
        init.InitializeForDiscoveryOnly=TRUE;
        APO_CONNECTION_DESCRIPTOR desc{};desc.pFormat=good;desc.u32MaxFrameCount=480;
        APO_CONNECTION_DESCRIPTOR* ptr=&desc;
        ok=ok&&SUCCEEDED(raw->Initialize(sizeof(init),reinterpret_cast<BYTE*>(&init)))&&
            raw->LockForProcess(1,&ptr,1,&ptr)==E_UNEXPECTED;
        std::puts(ok?"APO_WINDOWS11_INIT_PASS":"APO_WINDOWS11_INIT_FAIL");
    }
    if(ok){
        ok=run(new(std::nothrow) Prototype(api),stereo,bad);
        std::puts(ok?"APO_STEREO_PASS":"APO_STEREO_FAIL");
    }
    if(ok)ok=runCapx(new(std::nothrow) Prototype(api),good,false)&&
        runCapx(new(std::nothrow) Prototype(api),stereo,false)&&
        runCapx(new(std::nothrow) Prototype(api),good,true)&&
        runLeaseEndpoint(new(std::nothrow) Prototype(api),stereo)&&
        runLegacyEndpoint(new(std::nothrow) Prototype(api),good,false)&&
        runLegacyEndpoint(new(std::nothrow) Prototype(api),stereo,true);
    FreeLibrary(m);
    if(ok){
        wchar_t dll[32768]{};
        DWORD count=GetFullPathNameW(argv[2],32768,dll,nullptr);
        ok=count&&count<32768&&runFactory(dll,good,bad)&&runFactory(dll,stereo,good);
    }
    if(good)good->Release();if(bad)bad->Release();if(stereo)stereo->Release();
    CoUninitialize();
    std::puts(ok?"APO_RT_PROTOTYPE_PASS":"APO_RT_PROTOTYPE_FAIL");
    return ok?0:1;
}

#endif // VOX_APO_SERVER
