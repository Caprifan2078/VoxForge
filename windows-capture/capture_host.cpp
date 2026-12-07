#include "capture_host.h"
#include "capture_adapter.h"
#include <atomic>
#include <algorithm>
#include <cstdint>

namespace {
constexpr uint32_t stopBit=1u<<31;
constexpr uint32_t pack(int p,int f,int m,int e) {
    return uint32_t(p+120)|(uint32_t(f+60)<<8)|(uint32_t(m)<<15)|(uint32_t(e)<<22);
}
static_assert(std::atomic<uint32_t>::is_always_lock_free,"Capture control must be lock-free");
struct Host {
    voxlab::CaptureAdapter dsp;
    const uint32_t maximum;
    std::atomic<uint32_t> control{pack(0,0,0,0)};
    Host(int mode,uint32_t n):dsp(static_cast<voxlab::Mode>(mode)),maximum(n){}
    void stop(){control.fetch_or(stopBit,std::memory_order_acq_rel);}
};
}
uint32_t vox_capture_version(void){return 1;}
void* vox_capture_create(int mode,uint32_t rate,uint32_t channels,uint32_t max_frames){
    if(mode<0||mode>11||rate!=48000||channels!=1||!max_frames||max_frames>4096)return nullptr;
    try{return new Host(mode,max_frames);}catch(...){return nullptr;}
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
    auto fail=[&](){h.stop();std::fill_n(output,frames,0.f);return 0;};
    if((silent!=0&&silent!=1)||(!silent&&!input))return fail();
    const auto c=h.control.load(std::memory_order_acquire);
    if(c&stopBit)return fail();
    const float pitch=(int(c&255)-120)/10.f;
    const float formant=(int((c>>8)&127)-60)/10.f;
    const float mix=((c>>15)&127)/100.f;
    const int effect=int((c>>22)&15);
    const bool ok=silent?h.dsp.processSilence(output,frames,pitch,formant,mix,effect):
        h.dsp.process(input,output,frames,pitch,formant,mix,effect);
    if(!ok||(h.control.load(std::memory_order_acquire)&stopBit))return fail();
    return 1;
}
