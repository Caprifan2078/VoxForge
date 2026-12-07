// Read-only PnP identity diagnostic. Never opens an audio client, changes
// defaults, installs drivers or prints endpoint identifiers or user names.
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
#include "native_route.h"

namespace {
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
bool enumerate(IMMDeviceEnumerator* en,EDataFlow flow,voxid::Side& side,ComPtr<IMMDevice>& selected){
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
    std::printf("PNP_%s active=%u known_lab=%u unresolved=%u\n",flow==eCapture?"CAPTURE":"RENDER",
        count,side.count,unknown);
    return true;
}
int run(bool verify){
    IMMDeviceEnumerator* raw=nullptr;
    auto hr=CoCreateInstance(__uuidof(MMDeviceEnumerator),nullptr,CLSCTX_INPROC_SERVER,
        __uuidof(IMMDeviceEnumerator),reinterpret_cast<void**>(&raw));
    ComPtr<IMMDeviceEnumerator> en(raw);
    if(FAILED(hr)||!en){std::puts("PNP_ENUMERATOR_UNAVAILABLE");return 3;}
    voxid::Side capture,render;
    ComPtr<IMMDevice> input,output;
    if(!enumerate(en.get(),eCapture,capture,input)||!enumerate(en.get(),eRender,render,output)){
        std::puts("PNP_ENUMERATION_UNAVAILABLE");return 3;
    }
    bool pair=voxid::onePair(render,capture);
    std::puts(pair?"PNP_ONE_KNOWN_LAB_PAIR: signature and audio not verified":"PNP_NO_UNIQUE_KNOWN_LAB_PAIR");
    if(!pair)return 4;
    if(!verify)return 0;
    DEVINST a=0,b=0;DWORD is=0,os=0;
    if(!input||!output||ancestor(input.get(),a)!=Match::yes||ancestor(output.get(),b)!=Match::yes||a!=b||
       FAILED(input->GetState(&is))||FAILED(output->GetState(&os))||is!=DEVICE_STATE_ACTIVE||os!=DEVICE_STATE_ACTIVE)return 4;
    return native_route::run(input.get(),output.get());
}
}
int wmain(int argc,wchar_t** argv){
    const bool verify=argc==3&&std::wstring_view(argv[1])==L"--verify-synthetic"&&std::wstring_view(argv[2])==L"--confirm-virtual-only";
    if(!verify&&(argc!=2||std::wstring_view(argv[1])!=L"--probe"))return 2;
    auto hr=CoInitializeEx(nullptr,COINIT_MULTITHREADED);
    if(FAILED(hr))return 3;
    int result=run(verify);CoUninitialize();return result;
}
