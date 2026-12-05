#include "processor.h"
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <memory>

#ifdef _WIN32
#define VOX_API extern "C" __declspec(dllexport)
#else
#define VOX_API extern "C" __attribute__((visibility("default")))
#endif

namespace {
struct State {
    voxlab::Processor dsp;
    std::array<int16_t,voxlab::frame> wet{};
    float gain=0;
    explicit State(int mode):dsp(static_cast<voxlab::Mode>(mode)){}
};
}
VOX_API int vox_version() noexcept { return 1; }
VOX_API void* vox_create(int mode) noexcept {
    try { if(mode<0||mode>11)return nullptr;return new State(mode); }
    catch(...) {return nullptr;}
}
VOX_API void vox_destroy(void* h) noexcept { delete static_cast<State*>(h); }
VOX_API int vox_delay(void* h) noexcept {
    if(!h)return -1;
    return static_cast<State*>(h)->dsp.delaySamples();
}
// One owning audio thread. Input mono PCM16, output mono or duplicated stereo.
// Caller must allocate exactly frames * channels output samples.
VOX_API int vox_process(void* h,const int16_t* in,int16_t* out,int frames,int channels,
    float pitch,float formants,float mix,int effect,float gain) noexcept {
    if(!h||!in||!out||frames!=voxlab::frame||(channels!=1&&channels!=2)||effect<0||effect>12)return 0;
    auto& s=*static_cast<State*>(h);
    try {
        s.dsp.process(in,s.wet.data(),pitch,formants,mix,effect);
        const float target=std::isfinite(gain)?std::clamp(gain,0.f,1.f):0.f;
        for(int i=0;i<frames;i++){
            const float g=s.gain+(target-s.gain)*float(i+1)/frames;
            const auto v=static_cast<int16_t>(std::lrint(s.wet[i]*g));
            for(int c=0;c<channels;c++)out[i*channels+c]=v;
        }
        s.gain=target;
        return 1;
    } catch(...) {
        std::fill_n(out,frames*channels,int16_t(0));
        return 0;
    }
}
