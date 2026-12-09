#pragma once
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <mmdeviceapi.h>
#include <propsys.h>
#include <propvarutil.h>
#include <cfgmgr32.h>
#include <cfg.h>
#include <initguid.h>
#include <devpkey.h>
#include <cstdio>
#include <memory>
#include <array>
#include "identity_policy.h"
namespace voxwin {
template<class T> struct Release {void operator()(T* p)const{if(p)p->Release();}};
template<class T> using ComPtr=std::unique_ptr<T,Release<T>>;
struct Variant {
    PROPVARIANT value{};
    ~Variant(){PropVariantClear(&value);}
};
enum class Match { no, yes, unknown };
struct Property {
    std::array<wchar_t,4096> data{};
    ULONG bytes=sizeof(data);
    DEVPROPTYPE type=0;
    bool read(DEVINST node,const DEVPROPKEY& key,DEVPROPTYPE expected){
        bytes=sizeof(data);type=0;
        return CM_Get_DevNode_PropertyW(node,&key,&type,
            reinterpret_cast<PBYTE>(data.data()),&bytes,0)==CR_SUCCESS&&
            type==expected&&bytes<=sizeof(data)&&bytes%sizeof(wchar_t)==0;
    }
    std::size_t size()const{return bytes/sizeof(wchar_t);}
};
Match ancestor(IMMDevice* device,DEVINST& adapter){
    IPropertyStore* raw=nullptr;auto hr=device->OpenPropertyStore(STGM_READ,&raw);
    ComPtr<IPropertyStore> store(raw);
    if(FAILED(hr)||!store)return Match::unknown;
    // The documented endpoint device instance ID, not a parsed friendly name.
    const PROPERTYKEY key{DEVPKEY_Device_InstanceId.fmtid,DEVPKEY_Device_InstanceId.pid};
    Variant instance;
    hr=store->GetValue(key,&instance.value);
    if(FAILED(hr)||instance.value.vt!=VT_LPWSTR||!instance.value.pwszVal||
       !instance.value.pwszVal[0])return Match::unknown;
    DEVINST node=0;
    if(CM_Locate_DevNodeW(&node,instance.value.pwszVal,CM_LOCATE_DEVNODE_NORMAL)!=CR_SUCCESS)
        return Match::unknown;
    std::array<DEVINST,16> seen{};
    for(unsigned depth=0;depth<seen.size();++depth){
        for(unsigned i=0;i<depth;++i)if(seen[i]==node)return Match::unknown;
        seen[depth]=node;
        Property ids;
        if(ids.read(node,DEVPKEY_Device_HardwareIds,DEVPROP_TYPE_STRING_LIST)&&
           voxid::hasHardware(ids.data.data(),ids.size())){
            Property svc;
            if(!svc.read(node,DEVPKEY_Device_Service,DEVPROP_TYPE_STRING)||
               !svc.size()||svc.data[svc.size()-1]||
               !voxid::equal({svc.data.data(),svc.size()-1},voxid::service))return Match::unknown;
            ULONG status=0,problem=0;
            if(CM_Get_DevNode_Status(&status,&problem,node,0)!=CR_SUCCESS||
               !(status&DN_STARTED)||(status&DN_HAS_PROBLEM))return Match::unknown;
            adapter=node;return Match::yes;
        }
        DEVINST parent=0;
        auto cr=CM_Get_Parent(&parent,node,0);
        if(cr==CR_NO_SUCH_DEVNODE)return Match::no;
        if(cr!=CR_SUCCESS||parent==node)return Match::unknown;
        node=parent;
    }
    return Match::unknown;
}
bool enumerate(IMMDeviceEnumerator* en,EDataFlow flow,voxid::Side& side,ComPtr<IMMDevice>& selected,bool verbose=true){
    IMMDeviceCollection* raw=nullptr;
    auto hr=en->EnumAudioEndpoints(flow,DEVICE_STATE_ACTIVE,&raw);
    ComPtr<IMMDeviceCollection> collection(raw);
    if(FAILED(hr)||!collection)return false;
    UINT count=0;if(FAILED(collection->GetCount(&count))||count>256)return false;
    unsigned unknown=0;
    for(UINT i=0;i<count;++i){
        IMMDevice* item=nullptr;hr=collection->Item(i,&item);ComPtr<IMMDevice> device(item);
        if(FAILED(hr)||!device){++unknown;continue;}
        DEVINST adapter=0;auto m=ancestor(device.get(),adapter);
        if(m==Match::yes){++side.count;side.adapter=adapter;selected=std::move(device);}
        else if(m==Match::unknown)++unknown;
    }
    if(verbose)std::printf("PNP_%s active=%u known_lab=%u unresolved=%u\n",flow==eCapture?"CAPTURE":"RENDER",
        count,side.count,unknown);
    return true;
}


inline bool neverDefault(IMMDevice* device){
    // PKEY_AudioDevice_NeverSetAsDefaultEndpoint, all roles and flows.
    static const PROPERTYKEY key{{0xf3e80bef,0x1723,0x4ff2,{0xbc,0xc4,0x7f,0x83,0xdc,0x5e,0x46,0xd4}},3};
    IPropertyStore* raw=nullptr;
    auto hr=device->OpenPropertyStore(STGM_READ,&raw);
    ComPtr<IPropertyStore> store(raw);Variant value;
    return SUCCEEDED(hr)&&store&&SUCCEEDED(store->GetValue(key,&value.value))&&
        value.value.vt==VT_UI4&&(value.value.ulVal&0x307u)==0x307u;
}
struct EndpointId {
    LPWSTR value=nullptr;
    ~EndpointId(){CoTaskMemFree(value);}
    bool read(IMMDevice* device){return device&&SUCCEEDED(device->GetId(&value))&&value&&value[0];}
};
inline bool equalId(const EndpointId& a,const EndpointId& b){
    return CompareStringOrdinal(a.value,-1,b.value,-1,FALSE)==CSTR_EQUAL;
}
inline bool defaultPolicy(IMMDeviceEnumerator* en,IMMDevice* render,IMMDevice* capture){
    if(!en||!render||!capture||!neverDefault(render)||!neverDefault(capture))return false;
    EndpointId a,b;if(!a.read(render)||!b.read(capture))return false;
    const EDataFlow flows[]={eRender,eCapture};
    const ERole roles[]={eConsole,eMultimedia,eCommunications};
    for(auto flow:flows)for(auto role:roles){
        IMMDevice* raw=nullptr;
        auto hr=en->GetDefaultAudioEndpoint(flow,role,&raw);
        ComPtr<IMMDevice> current(raw);
        if(hr==HRESULT_FROM_WIN32(ERROR_NOT_FOUND))continue;
        EndpointId id;
        if(FAILED(hr)||!id.read(current.get())||equalId(id,a)||equalId(id,b))return false;
    }
    return true;
}

}
