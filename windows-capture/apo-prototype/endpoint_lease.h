#pragma once
#include <windows.h>
#include <mmdeviceapi.h>
#include <propsys.h>
#include <propvarutil.h>
#include "../voice_lease.h"

namespace voxlease {
// Dedicated lab context, not a vendor or system effect store.
inline constexpr GUID contextId={0x39e82720,0x2cab,0x4316,{0x98,0xcd,0x29,0x60,0x62,0x8c,0x75,0x51}};
inline constexpr PROPERTYKEY commandKey={{0x39e82720,0x2cab,0x4316,{0x98,0xcd,0x29,0x60,0x62,0x8c,0x75,0x51}},2};
inline bool sameKey(const PROPERTYKEY& k) noexcept{return k.pid==commandKey.pid&&IsEqualGUID(k.fmtid,commandKey.fmtid);}
inline HRESULT captureDevice(IMMDevice* device){
    if(!device)return E_POINTER;
    IMMEndpoint* endpoint=nullptr;
    HRESULT hr=device->QueryInterface(__uuidof(IMMEndpoint),reinterpret_cast<void**>(&endpoint));
    if(FAILED(hr))return hr;
    EDataFlow flow=eAll;hr=endpoint->GetDataFlow(&flow);endpoint->Release();
    if(FAILED(hr))return hr;
    return flow==eCapture?S_OK:E_INVALIDARG;
}
inline HRESULT lastCapture(IMMDeviceCollection* collection,IMMDevice** out){
    if(!out)return E_POINTER;*out=nullptr;
    if(!collection)return E_POINTER;
    UINT count=0;auto hr=collection->GetCount(&count);
    if(FAILED(hr))return hr;
    if(!count||count>256)return E_INVALIDARG;
    IMMDevice* device=nullptr;hr=collection->Item(count-1,&device);
    if(FAILED(hr))return hr;
    hr=captureDevice(device);
    if(FAILED(hr)){device->Release();return hr;}
    *out=device;return S_OK;
}
inline bool sameDevice(IMMDevice* a,IMMDevice* b){
    if(!a||!b)return false;
    if(a==b)return true;
    LPWSTR x=nullptr,y=nullptr;
    const bool match=SUCCEEDED(a->GetId(&x))&&x&&SUCCEEDED(b->GetId(&y))&&y&&
        CompareStringOrdinal(x,-1,y,-1,TRUE)==CSTR_EQUAL;
    CoTaskMemFree(x);CoTaskMemFree(y);return match;
}
inline HRESULT openReadOnly(IMMDevice* device,IPropertyStore** out){
    if(!out)return E_POINTER;*out=nullptr;
    auto hr=captureDevice(device);if(FAILED(hr))return hr;
    PROPVARIANT context{};hr=InitPropVariantFromCLSID(contextId,&context);
    if(FAILED(hr))return hr;
    IAudioSystemEffectsPropertyStore* effects=nullptr;
    hr=device->Activate(__uuidof(IAudioSystemEffectsPropertyStore),CLSCTX_INPROC_SERVER,&context,reinterpret_cast<void**>(&effects));
    PropVariantClear(&context);
    if(FAILED(hr))return hr;
    hr=effects->OpenVolatilePropertyStore(STGM_READ,out);
    effects->Release();return hr;
}
// Missing is S_FALSE, malformed/stale is an error. Output is unchanged on failure.
inline HRESULT read(IPropertyStore* store,std::uint64_t now,Command& out){
    if(!store)return E_POINTER;
    PROPVARIANT v{};auto hr=store->GetValue(commandKey,&v);
    if(SUCCEEDED(hr)){
        if(v.vt==VT_EMPTY)hr=S_FALSE;
        else if(v.vt!=VT_UI8||!decode(v.uhVal.QuadPart,now,out))hr=HRESULT_FROM_WIN32(ERROR_INVALID_DATA);
        else hr=S_OK;
    }
    PropVariantClear(&v);return hr;
}
}
