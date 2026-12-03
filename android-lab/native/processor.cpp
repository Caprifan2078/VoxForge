#include "processor.h"
#include "rnnoise.h"
#include "signalsmith-stretch.h"
#include <algorithm>
#include <array>
#include <cmath>
#include <stdexcept>

namespace voxlab {
struct Processor::Impl {
    Mode mode;
    struct DenoiseDeleter { void operator()(DenoiseState* p) const { if(p) rnnoise_destroy(p); } };
    std::unique_ptr<DenoiseState, DenoiseDeleter> noise;
    signalsmith::stretch::SignalsmithStretch<float> stretch;
    std::array<float, frame> in{}, clean{}, shifted{}, previous{};
    float lastPitch = 1000, lastFormants = 1000, lastMix = -1;
    float hp=0, prevFx=0, lp=0, held=0; unsigned phase=0, ticks=0; float envelope=0;
    explicit Impl(Mode m) : mode(m) {
        if (m < Mode::Dry || m > Mode::BothAdaptive) throw std::invalid_argument("mode");
        if (usesNoise()) {
            if (rnnoise_get_frame_size() != frame) throw std::runtime_error("RNNoise frame size");
            noise.reset(rnnoise_create(nullptr));
            if (!noise) throw std::runtime_error("RNNoise init");
        }
        if (usesPitch()) {
            if (mode == Mode::PitchFast || mode == Mode::BothFast || mode == Mode::PitchAdaptive || mode == Mode::BothAdaptive) {
                stretch.configure(1, 1920, 480, true);
            } else {
                stretch.presetCheaper(1, rate, true);
            }
            stretch.setFormantBase((mode==Mode::PitchAdaptive||mode==Mode::BothAdaptive)?0.f:160.f/rate);
            stretch.setFormantFactor(1.f, true);
        }
    }
    bool usesNoise() const { return mode == Mode::Clean || mode == Mode::Both || mode == Mode::BothFast || mode==Mode::BothAdaptive; }
    bool usesPitch() const { return mode == Mode::Pitch || mode == Mode::Both || mode == Mode::PitchFast || mode == Mode::BothFast || mode==Mode::PitchAdaptive || mode==Mode::BothAdaptive; }
};
Processor::Processor(Mode mode) : p(std::make_unique<Impl>(mode)) {}
Processor::~Processor() = default;
int Processor::delaySamples() const {
    // RNNoise classic uses 50% overlap (one 10 ms frame); device buffering is separate.
    return (p->usesNoise() ? frame : 0) +
        (p->usesPitch() ? p->stretch.inputLatency() + p->stretch.outputLatency() : 0);
}
void Processor::process(const int16_t* input, int16_t* output, float semitones, float formants, float noiseMix, int effect) {
    if (p->mode == Mode::Dry) {
        std::copy_n(input, frame, output);
        return;
    }
    for (int i=0;i<frame;i++) p->in[i]=static_cast<float>(input[i]);
    float* src=p->in.data();
    if (p->usesNoise()) {
        rnnoise_process_frame(p->noise.get(),p->clean.data(),src);
        const float mix=std::isfinite(noiseMix)?std::clamp(noiseMix,0.f,1.f):1.f;
        for(int i=0;i<frame;i++){
            // RNNoise classic returns the previous 10 ms frame (overlap-add).
            const float start=p->lastMix<0?mix:p->lastMix;
            const float m=start+(mix-start)*float(i+1)/frame;
            p->clean[i]=m*p->clean[i]+(1.f-m)*p->previous[i];
            p->previous[i]=p->in[i];
        }
        p->lastMix=mix;
        src=p->clean.data();
    }
    for (int i=0;i<frame;i++) src[i]=std::isfinite(src[i]) ? std::clamp(src[i]/32768.f,-1.f,1.f) : 0.f;
    if (p->usesPitch()) {
        float target=std::isfinite(semitones)?std::clamp(semitones,-12.f,12.f):0.f;
        if (p->lastPitch!=target) {
            p->stretch.setTransposeSemitones(target);
            p->lastPitch=target;
        }
        const float f=std::isfinite(formants)?std::clamp(formants,-6.f,6.f):0.f;
        if(p->lastFormants!=f){
            p->stretch.setFormantSemitones(f,true);
            p->lastFormants=f;
        }
        float* ins[]={src};
        float* outs[]={p->shifted.data()};
        p->stretch.process(ins,frame,outs,frame);
        src=p->shifted.data();
    }
    for(int i=0;i<frame;i++) {
        float x=std::isfinite(src[i])?std::clamp(src[i],-0.98f,0.98f):0.f;
        if(effect==1){ // ring modulation with dry component
            x*=.32f+.68f*std::sin(6.28318530718f*float(p->phase)/480.f);
            p->phase=(p->phase+1)%480;
        }else if(effect==2){ // high-pass 350 Hz, low-pass 3 kHz
            p->hp=.955f*(p->hp+x-p->prevFx);p->prevFx=x;
            p->lp+=.325f*(p->hp-p->lp);
            x=std::tanh(2.2f*p->lp)*.7f;
        }else if(effect==3){
            if(p->ticks++%6==0)p->held=std::round(x*63.f)/63.f;
            x=p->held;
        }else if(effect==4){
            x*=.55f+.45f*std::sin(6.28318530718f*float(p->phase)/1600.f);
            p->phase=(p->phase+1)%1600;
        }else if(effect==5){
            p->hp=.97f*(p->hp+x-p->prevFx);p->prevFx=x;
            p->lp+=.21f*(p->hp-p->lp);x=.8f*std::tanh(5.f*p->lp);
        }else if(effect==6){
            x*=.75f+.25f*std::sin(6.28318530718f*float(p->phase)/8000.f);
            p->phase=(p->phase+1)%8000;
        }else if(effect==7){
            p->lp+=.04f*(x-p->lp);x=.8f*x+.35f*p->lp;
            p->envelope+=.005f*(std::abs(x)-p->envelope);
            x*=1.f/(1.f+1.6f*p->envelope);
        }
        output[i]=static_cast<int16_t>(std::lrint(std::clamp(x,-.98f,.98f)*32767.f));
    }
}
}
