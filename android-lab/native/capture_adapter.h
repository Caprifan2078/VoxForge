#pragma once
#include "processor.h"
#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>

namespace voxlab {
// Research adapter, not an APO or installed Windows driver. One owning thread.
// 48 kHz mono normalized float in/out; arbitrary packet sizes, including in-place.
// A fixed 480-sample FIFO adds 10 ms to the native DSP latency.
// Construction and destruction belong outside the real-time processing path.
class CaptureAdapter {
public:
    explicit CaptureAdapter(Mode mode, long seed=42): dsp_(mode,seed) {}
    int delaySamples() const { return frame+dsp_.delaySamples(); }
    bool process(const float* in,float* out,std::size_t count,
                 float pitch=0,float formant=0,float mix=0,int effect=0) noexcept {
        return processPacket(in,out,count,false,pitch,formant,mix,effect);
    }
    // Explicit silent host packet advances DSP, including effect tails.
    bool processSilence(float* out,std::size_t count,float pitch=0,float formant=0,
                        float mix=0,int effect=0) noexcept {
        return processPacket(nullptr,out,count,true,pitch,formant,mix,effect);
    }
private:
    bool processPacket(const float* in,float* out,std::size_t count,bool silent,
                       float pitch,float formant,float mix,int effect) noexcept {
        if (!count) return true;
        if (!out) {failed_=true;return false;}
        if (!silent && !in) {failed_=true;std::fill_n(out,count,0.f);return false;}
        if (failed_) { std::fill_n(out,count,0.f); return false; }
        if (!std::isfinite(pitch)||!std::isfinite(formant)||!std::isfinite(mix)||
            pitch< -12||pitch>12||formant< -6||formant>6||mix<0||mix>1||effect<0||effect>12) {
            failed_=true;std::fill_n(out,count,0.f);return false;
        }
        try {
            for(std::size_t i=0;i<count;++i) {
                // Read before write to support identical input/output buffers.
                const float x=!silent && std::isfinite(in[i])?std::clamp(in[i],-1.f,1.f):0.f;
                input_[pos_]=static_cast<int16_t>(std::lrint(std::clamp(x*32768.f,-32768.f,32767.f)));
                out[i]=static_cast<float>(output_[pos_])/32768.f;
                if(++pos_==frame) {
                    dsp_.process(input_.data(),output_.data(),pitch,formant,mix,effect);
                    pos_=0;
                }
            }
            return true;
        } catch(...) {
            // Sticky failure: never substitute the unprocessed mic on errors.
            failed_=true;std::fill_n(out,count,0.f);return false;
        }
    }
    Processor dsp_;
    std::array<int16_t,frame> input_{},output_{};
    std::size_t pos_=0;
    bool failed_=false;
};
}
