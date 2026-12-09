#pragma once
#include <unknwn.h>
// Private in-process lab interface. No proxy/stub, endpoint IPC or registration.
// Caller must obey APO lifecycle rules; controls serialize with lock/reset/unlock.
// Stop persists across reset and relock. Arm requires an unlocked object.
MIDL_INTERFACE("71D59A2B-F994-4D14-9671-556BFB45E813")
IVoxLabVoiceControl : public IUnknown {
    virtual HRESULT STDMETHODCALLTYPE Arm(INT pitch,INT formant,INT mix,INT effect)=0;
    virtual HRESULT STDMETHODCALLTYPE SetVoice(INT pitch,INT formant,INT mix,INT effect)=0;
    virtual HRESULT STDMETHODCALLTYPE StopVoice()=0;
};
