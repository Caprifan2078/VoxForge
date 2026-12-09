// Private child-process control transport for the unregistered APO lab.
// Only generated test audio; no capture stream, named pipe, socket, or system writes.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <objbase.h>
#include <audioenginebaseapo.h>
#include <audiomediatype.h>
#include "voice_control.h"
#include <array>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <memory>
#include <sstream>
#include <string>
namespace {
constexpr GUID labClsid={0x9a2b8541,0x1637,0x47d3,{0x96,0x42,0x27,0x13,0x9c,0x43,0x8e,0xc2}};
constexpr GUID floatFormat={3,0,0x0010,{0x80,0,0,0xaa,0,0x38,0x9b,0x71}};
template<class T> struct Release {void operator()(T* x)const{if(x)x->Release();}};
template<class T> using Ptr=std::unique_ptr<T,Release<T>>;
template<class T> Ptr<T> query(IUnknown* from){
    T* p=nullptr;if(FAILED(from->QueryInterface(__uuidof(T),reinterpret_cast<void**>(&p))))return {};
    return Ptr<T>(p);
}
void reply(const char* text){std::puts(text);std::fflush(stdout);}
int run(HMODULE dll){
    using GetClass=HRESULT(WINAPI*)(REFCLSID,REFIID,void**);
    auto get=reinterpret_cast<GetClass>(GetProcAddress(dll,"DllGetClassObject"));
    if(!get)return 4;
    IClassFactory* f=nullptr;
    if(FAILED(get(labClsid,__uuidof(IClassFactory),reinterpret_cast<void**>(&f))))return 4;
    Ptr<IClassFactory> factory(f);
    IAudioProcessingObject* p=nullptr;
    if(FAILED(factory->CreateInstance(nullptr,__uuidof(IAudioProcessingObject),reinterpret_cast<void**>(&p))))return 4;
    Ptr<IAudioProcessingObject> obj(p);
    auto voice=query<IVoxLabVoiceControl>(p);auto cfg=query<IAudioProcessingObjectConfiguration>(p);auto rt=query<IAudioProcessingObjectRT>(p);
    if(!voice||!cfg||!rt||FAILED(p->Initialize(0,nullptr)))return 4;
    UNCOMPRESSEDAUDIOFORMAT fmt{};fmt.guidFormatType=floatFormat;fmt.dwSamplesPerFrame=1;
    fmt.dwBytesPerSampleContainer=4;fmt.dwValidBitsPerSample=32;fmt.fFramesPerSecond=48000;fmt.dwChannelMask=4;
    IAudioMediaType* media=nullptr;if(FAILED(CreateAudioMediaTypeFromUncompressedAudioFormat(&fmt,&media)))return 4;
    Ptr<IAudioMediaType> format(media);
    APO_CONNECTION_DESCRIPTOR a{},b{};a.pFormat=b.pFormat=media;a.u32MaxFrameCount=b.u32MaxFrameCount=480;
    APO_CONNECTION_DESCRIPTOR *ap=&a,*bp=&b;
    bool locked=false;
    std::array<float,480> input{},output{};
    for(int i=0;i<480;++i)input[i]=.4f*std::sin(6.28318530718f*180*i/48000);
    APO_CONNECTION_PROPERTY src{},dst{};
    src.pBuffer=reinterpret_cast<UINT_PTR>(input.data());dst.pBuffer=reinterpret_cast<UINT_PTR>(output.data());
    src.u32ValidFrameCount=480;src.u32BufferFlags=BUFFER_VALID;
    APO_CONNECTION_PROPERTY *sp=&src,*dp=&dst;
    auto stop=[&](){voice->StopVoice();if(locked){cfg->UnlockForProcess();locked=false;}};
    reply("READY 1");
    char line[128];
    while(std::fgets(line,sizeof(line),stdin)){
        if(!std::strchr(line,'\n')){stop();reply("ERR framing");return 5;}
        std::istringstream parser(line);std::string cmd,extra;
        if(!(parser>>cmd)){reply("ERR command");continue;}
        HRESULT hr=E_INVALIDARG;
        if(cmd=="ARM"||cmd=="SET"){
            int p1,p2,m,e;
            if((parser>>p1>>p2>>m>>e)&&!(parser>>extra))
                hr=cmd=="ARM"?voice->Arm(p1,p2,m,e):voice->SetVoice(p1,p2,m,e);
        }else if(cmd=="BLOCK"){
            int count=0;
            if(locked&&(parser>>count)&&count>=1&&count<=100&&!(parser>>extra)){
                double energy=0,weighted=0;bool valid=true;
                for(int k=0;k<count;++k){
                    rt->APOProcess(1,&sp,1,&dp);
                    valid=valid&&dst.u32ValidFrameCount==480&&(dst.u32BufferFlags==BUFFER_VALID||dst.u32BufferFlags==BUFFER_SILENT);
                    for(int i=0;i<480;++i){const double v=output[i];valid=valid&&std::isfinite(v)&&std::abs(v)<=1.;energy+=v*v;weighted+=v*(1+i%19);}
                }
                if(!valid){stop();reply("ERR audio");return 5;}
                std::printf("AUDIO %.9f %.9f\n",energy,weighted);std::fflush(stdout);continue;
            }
        }else if(!(parser>>extra)){
            if(cmd=="LOCK"&&!locked){hr=cfg->LockForProcess(1,&ap,1,&bp);locked=SUCCEEDED(hr);}
            else if(cmd=="UNLOCK"&&locked){hr=cfg->UnlockForProcess();if(SUCCEEDED(hr))locked=false;}
            else if(cmd=="RESET")hr=p->Reset();
            else if(cmd=="STOP")hr=voice->StopVoice();
            else if(cmd=="QUIT"){stop();reply("BYE");return 0;}
        }
        if(SUCCEEDED(hr))reply("OK");else{std::printf("ERR %08lx\n",static_cast<unsigned long>(hr));std::fflush(stdout);}
    }
    // Controller disconnected. No background processing or persistent state.
    stop();return std::ferror(stdin)?5:0;
}
}
int wmain(int argc,wchar_t** argv){
    if(argc!=2)return 2;
    wchar_t path[32768]{};auto n=GetFullPathNameW(argv[1],32768,path,nullptr);
    if(!n||n>=32768)return 2;
    auto dll=LoadLibraryExW(path,nullptr,LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR|LOAD_LIBRARY_SEARCH_SYSTEM32);
    if(!dll)return 3;
    auto hr=CoInitializeEx(nullptr,COINIT_MULTITHREADED);
    if(FAILED(hr)){FreeLibrary(dll);return 3;}
    int result=run(dll);CoUninitialize();
    using CanUnload=HRESULT(WINAPI*)();
    auto can=reinterpret_cast<CanUnload>(GetProcAddress(dll,"DllCanUnloadNow"));
    if(can&&can()==S_OK)FreeLibrary(dll);else return 6;
    return result;
}
