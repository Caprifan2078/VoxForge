#include "capture_host.h"
#include "capture_adapter.h"
#include <atomic>
#include <algorithm>
#include <cstdint>
#include <array>
#include <memory>

namespace {
constexpr uint32_t stopBit=1u<<31;
constexpr uint32_t pack(int p,int f,int m,int e) {
    return uint32_t(p+120)|(uint32_t(f+60)<<8)|(uint32_t(m)<<15)|(uint32_t(e)<<22);
}
static_assert(std::atomic<uint32_t>::is_always_lock_free,"Capture control must be lock-free");
struct Host {
    voxlab::CaptureAdapter dsp;
    std::unique_ptr<voxlab::CaptureAdapter> right;
    std::array<float,4096> leftIn{},rightIn{},leftOut{},rightOut{};
    const uint32_t maximum,channels;
    std::atomic<uint32_t> control{pack(0,0,0,0)};
    Host(int mode,uint32_t n,uint32_t ch):dsp(static_cast<voxlab::Mode>(mode)),
        right(ch==2?std::make_unique<voxlab::CaptureAdapter>(static_cast<voxlab::Mode>(mode)):nullptr),
        maximum(n),channels(ch){}
    void stop(){control.fetch_or(stopBit,std::memory_order_acq_rel);}
};
}
uint32_t vox_capture_version(void){return 2;}
void* vox_capture_create(int mode,uint32_t rate,uint32_t channels,uint32_t max_frames){
    if(mode<0||mode>11||rate!=48000||(channels!=1&&channels!=2)||!max_frames||max_frames>4096)return nullptr;
    try{return new Host(mode,max_frames,channels);}catch(...){return nullptr;}
}
void vox_capture_destroy(void* host){delete static_cast<Host*>(host);}
int vox_capture_delay(void* host){return host?static_cast<Host*>(host)->dsp.delaySamples():-1;}
int vox_capture_configure(void* host,int p,int f,int m,int e){
    if(!host||p< -120||p>120||f< -60||f>60||m<0||m>100||e<0||e>12)return 0;
    auto& h=*static_cast<Host*>(host);
    uint32_t old=h.control.load(std::memory_order_relaxed);
    const uint32_t next=pack(p,f,m,e);
    do{if(old&stopBit)return 0;}
    while(!h.control.compare_exchange_weak(old,next,std::memory_order_release,std::memory_order_relaxed));
    return 1;
}
void vox_capture_stop(void* host){if(host)static_cast<Host*>(host)->stop();}
int vox_capture_process(void* host,const float* input,float* output,uint32_t frames,int silent){
    if(!host)return 0;
    auto& h=*static_cast<Host*>(host);
    if(frames>h.maximum){h.stop();return 0;}
    if(!frames)return 1;
    if(!output){h.stop();return 0;}
    auto fail=[&](){h.stop();std::fill_n(output,frames*h.channels,0.f);return 0;};
    if((silent!=0&&silent!=1)||(!silent&&!input))return fail();
    const auto c=h.control.load(std::memory_order_acquire);
    if(c&stopBit)return fail();
    const float pitch=(int(c&255)-120)/10.f;
    const float formant=(int((c>>8)&127)-60)/10.f;
    const float mix=((c>>15)&127)/100.f;
    const int effect=int((c>>22)&15);
    auto process=[&](voxlab::CaptureAdapter& dsp,const float* in,float* out){
        return silent?dsp.processSilence(out,frames,pitch,formant,mix,effect):
            dsp.process(in,out,frames,pitch,formant,mix,effect);
    };
    bool ok;
    if(h.channels==1)ok=process(h.dsp,input,output);
    else {
        // Copy both channels before writing anything, including in-place packets.
        if(!silent)for(uint32_t i=0;i<frames;++i){
            h.leftIn[i]=input[2*i];h.rightIn[i]=input[2*i+1];
        }
        ok=process(h.dsp,h.leftIn.data(),h.leftOut.data())&&
           process(*h.right,h.rightIn.data(),h.rightOut.data());
        if(ok)for(uint32_t i=0;i<frames;++i){
            output[2*i]=h.leftOut[i];output[2*i+1]=h.rightOut[i];
        }
    }
    if(!ok||(h.control.load(std::memory_order_acquire)&stopBit))return fail();
    return 1;
}
