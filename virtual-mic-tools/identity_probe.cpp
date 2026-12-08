// Read-only PnP identity diagnostic. Never opens an audio client, changes
// defaults, installs drivers or prints endpoint identifiers or user names.
#include "identity_windows.h"
#include "native_route.h"

namespace {
using namespace voxwin;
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
    const bool safe=defaultPolicy(en.get(),output.get(),input.get());
    std::puts(safe?"PNP_DEFAULT_POLICY_PASS":"PNP_DEFAULT_POLICY_REFUSED");
    if(!safe)return 4;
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
