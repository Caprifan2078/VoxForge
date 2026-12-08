#pragma once
#include <audioclient.h>
#include <bcrypt.h>
#include <vector>
#include <cstring>
#include "route_signal.h"

// Only called with the same IMMDevice instances checked by the PnP probe.
// Shared WASAPI, PCM16 client format, no file writes or defaults.
namespace native_route {
template<class T> struct Release {void operator()(T* p)const{if(p)p->Release();}};
template<class T> using Ptr=std::unique_ptr<T,Release<T>>;
struct Stream {
    Ptr<IAudioClient> client;
    UINT32 frames=0;bool running=false;
    ~Stream(){if(running&&client)client->Stop();}
    bool open(IMMDevice* device){
        IAudioClient* raw=nullptr;
        auto hr=device->Activate(__uuidof(IAudioClient),CLSCTX_INPROC_SERVER,nullptr,reinterpret_cast<void**>(&raw));
        client.reset(raw);if(FAILED(hr)||!client)return false;
        WAVEFORMATEX f{};f.wFormatTag=WAVE_FORMAT_PCM;f.nChannels=2;f.nSamplesPerSec=voxtest::rate;
        f.wBitsPerSample=16;f.nBlockAlign=4;f.nAvgBytesPerSec=voxtest::rate*4;
        hr=client->Initialize(AUDCLNT_SHAREMODE_SHARED,
            AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM|AUDCLNT_STREAMFLAGS_SRC_DEFAULT_QUALITY|AUDCLNT_STREAMFLAGS_NOPERSIST,
            500000,0,&f,nullptr);
        return SUCCEEDED(hr)&&SUCCEEDED(client->GetBufferSize(&frames))&&frames>0&&frames<=voxtest::rate;
    }
    bool start(){if(FAILED(client->Start()))return false;running=true;return true;}
    bool stop(){if(!running)return true;if(FAILED(client->Stop()))return false;running=false;return true;}
};
inline int run(IMMDevice* input,IMMDevice* output){
    using namespace voxtest;
    static_assert(sizeof(Frame)==4);
    Stream in,out;
    if(!in.open(input)||!out.open(output)){std::puts("WASAPI_OPEN_REFUSED");return 5;}
    IAudioCaptureClient* captureRaw=nullptr;IAudioRenderClient* renderRaw=nullptr;
    auto h1=in.client->GetService(__uuidof(IAudioCaptureClient),reinterpret_cast<void**>(&captureRaw));
    auto h2=out.client->GetService(__uuidof(IAudioRenderClient),reinterpret_cast<void**>(&renderRaw));
    Ptr<IAudioCaptureClient> capture(captureRaw);Ptr<IAudioRenderClient> render(renderRaw);
    if(FAILED(h1)||FAILED(h2)||!capture||!render)return 5;
    std::uint32_t seeds[2]{};
    if(BCryptGenRandom(nullptr,reinterpret_cast<PUCHAR>(seeds),sizeof(seeds),BCRYPT_USE_SYSTEM_PREFERRED_RNG)<0){
        std::puts("WASAPI_CHALLENGE_UNAVAILABLE");return 5;
    }
    const auto m=marker(seeds[0],seeds[1]);std::vector<Frame> samples(captured);
    unsigned sent=0,received=0;
    auto fill=[&](UINT32 frames){
        if(!frames)return true;
        BYTE* ptr=nullptr;
        if(FAILED(render->GetBuffer(frames,&ptr)))return false;
        if(!ptr){render->ReleaseBuffer(frames,AUDCLNT_BUFFERFLAGS_SILENT);return false;}
        for(UINT32 j=0;j<frames;++j){
            Frame f=sample(m,sent+j);std::memcpy(ptr+j*4,f.data(),4);
        }
        sent+=frames;
        return SUCCEEDED(render->ReleaseBuffer(frames,0));
    };
    if(!fill(out.frames)||!in.start()||!out.start())return 5;
    const auto began=GetTickCount64();
    bool first=true;
    while(received<captured&&GetTickCount64()-began<8000){
        UINT32 padding=0;
        if(FAILED(out.client->GetCurrentPadding(&padding))||padding>out.frames)return 5;
        // Continue feeding silence until capture completes; do not induce a
        // render underrun merely because the marker window ended.
        if(sent>rate*10||!fill(out.frames-padding))return 5;
        for(unsigned packets=0;packets<128&&received<captured;++packets){
            UINT32 available=0;if(FAILED(capture->GetNextPacketSize(&available)))return 5;
            if(!available)break;
            BYTE* ptr=nullptr;UINT32 frames=0;DWORD flags=0;
            auto hr=capture->GetBuffer(&ptr,&frames,&flags,nullptr,nullptr);
            if(hr==AUDCLNT_S_BUFFER_EMPTY)break;
            if(FAILED(hr))return 5;
            bool valid=frames>0&&frames<=in.frames&&
                (!(flags&AUDCLNT_BUFFERFLAGS_DATA_DISCONTINUITY)||first)&&
                ((flags&AUDCLNT_BUFFERFLAGS_SILENT)||ptr);
            if(valid){
                unsigned n=frames<captured-received?frames:captured-received;
                if(!(flags&AUDCLNT_BUFFERFLAGS_SILENT))
                    std::memcpy(samples.data()+received,ptr,n*sizeof(Frame));
                received+=n;first=false;
            }
            if(FAILED(capture->ReleaseBuffer(frames))||!valid){std::puts("WASAPI_CAPTURE_GLITCH");return 5;}
        }
        Sleep(2);
    }
    // Stop both clients before analyzing. No precise latency claim: the
    // streams have different clock origins and independent start calls.
    bool stopOut=out.stop(),stopIn=in.stop();
    if(!stopOut||!stopIn||received!=captured||sent<rendered){
        std::puts("WASAPI_INCOMPLETE_OR_STOP_FAILED");return 5;
    }
    auto result=evaluate(samples.data(),received,m);
    for(unsigned ch=0;ch<2;++ch)std::printf("WASAPI_CH%u corr=%.4f gain=%.4f cross=%.4f marker_offset_frames=%u\n",
        ch,result.direct[ch].correlation,result.direct[ch].gain,result.cross[ch].correlation,result.direct[ch].offset);
    std::printf("WASAPI_SYNTHETIC_%s peak=%u (not physical mic latency)\n",result.pass?"PASS":"FAIL",result.peak);
    return result.pass?0:6;
}
}
