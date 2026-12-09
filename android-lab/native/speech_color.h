#pragma once
#include <cmath>

namespace voxlab {
// Speech-first parallel coloring. State belongs to one processor and effect.
// Direct path has no additional buffering or lookahead. All gains are bounded.
struct SpeechColor {
    float lp=0.f,dc=0.f,held=0.f;
    unsigned phase=0,ticks=0;
    float process(float x,int effect) noexcept {
        if(effect==13){
            // Band-limited ring color; the main speech never changes polarity.
            lp+=.36f*(x-lp);dc+=.025f*(lp-dc);
            const float band=.5f*(lp-dc);
            const float carrier=std::sin(6.28318530718f*float(phase)/480.f);
            phase=(phase+1)%480;
            return .74f*x+(.12f+.30f*carrier)*band;
        }
        // Parallel retro layer: retain articulation while adding a quantized
        // 8 kHz sample-and-hold texture. The direct signal stays continuous.
        if(ticks++%6==0)held=std::round(x*31.f)/31.f;
        return .72f*x+.28f*held;
    }
};
}
