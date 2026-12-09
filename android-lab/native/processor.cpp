#include "processor.h"
#include "speech_color.h"
#include "pitch_tracker.h"
#include "parameter_ramp.h"
#include <random>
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
    PitchTracker tracker{rate};float trackedHz=160;int unvoiced=0;bool gotPitch=false;
    std::array<float, frame> in{}, clean{}, shifted{}, previous{};
    float lastPitch = 1000, lastFormants = 1000, lastMix = -1;
    ParameterRamp pitchRamp,formantRamp;
    struct FxState {float hp=0,prev=0,lp=0,held=0,envelope=0;unsigned phase=0,ticks=0;};
    std::array<FxState,13> fx{};
    std::array<SpeechColor,2> speechColor{};
    std::array<float,317> helmet{};
    std::array<float,229> metallic{};
    size_t helmetPos=0,metallicPos=0;
    std::array<float,1151> spectreDelay{};
    size_t spectrePos=0;
    // Preallocated delay lines; no heap allocation in the processing callback.
    std::array<float,8640> echo{};
    std::array<float,1499> roomA{};
    std::array<float,2137> roomB{};
    size_t echoPos=0,roomPosA=0,roomPosB=0;
    int lastEffect=-1;
    float applyFx(float x,int effect){
        if(effect>=13)return speechColor[effect-13].process(x,effect);
        auto& s=fx[effect];
        switch(effect){
        case 1:x*=.32f+.68f*std::sin(6.28318530718f*float(s.phase)/480.f);s.phase=(s.phase+1)%480;break;
        case 2:s.hp=.955f*(s.hp+x-s.prev);s.prev=x;s.lp+=.325f*(s.hp-s.lp);x=std::tanh(2.2f*s.lp)*.7f;break;
        case 3:if(s.ticks++%6==0)s.held=std::round(x*63.f)/63.f;x=s.held;break;
        case 4:x*=.55f+.45f*std::sin(6.28318530718f*float(s.phase)/1600.f);s.phase=(s.phase+1)%1600;break;
        case 5:s.hp=.97f*(s.hp+x-s.prev);s.prev=x;s.lp+=.21f*(s.hp-s.lp);x=.8f*std::tanh(5.f*s.lp);break;
        case 6:{
            // Spectral color and a short diffuse reflection, rather than a
            // near-duplicate of the dry low voice. Keep a direct speech path.
            s.lp+=.12f*(x-s.lp);s.hp+=.022f*(s.lp-s.hp);
            float band=s.lp-s.hp;
            float d=spectreDelay[spectrePos];
            spectreDelay[spectrePos]=.65f*band+.22f*d;
            spectrePos=(spectrePos+1)%spectreDelay.size();
            float pulse=.80f+.20f*std::sin(6.28318530718f*float(s.phase)/8000.f);
            s.phase=(s.phase+1)%8000;
            x=.60f*x+.34f*band*pulse+.26f*d;
            break;}

        case 7:s.lp+=.04f*(x-s.lp);x=.8f*x+.35f*s.lp;s.envelope+=.005f*(std::abs(x)-s.envelope);x*=1.f/(1.f+1.6f*s.envelope);break;
        case 8:{float d=echo[echoPos];echo[echoPos]=.7f*x+.3f*d;echoPos=(echoPos+1)%echo.size();x=.78f*x+.32f*d;break;}
        case 9:{float a=roomA[roomPosA],b=roomB[roomPosB];
            roomA[roomPosA]=.55f*x+.35f*a;roomB[roomPosB]=.55f*x+.30f*b;
            roomPosA=(roomPosA+1)%roomA.size();roomPosB=(roomPosB+1)%roomB.size();
            x=.78f*x+.17f*a+.17f*b;break;}
        case 10:{
            // Helmet coloration: preserve a direct speech path, add filtered
            // early reflection and gentle nonlinearity. No synthetic breathing.
            s.lp+=.30f*(x-s.lp);
            s.hp+=.018f*(s.lp-s.hp);
            float band=s.lp-s.hp;
            float d=helmet[helmetPos];
            helmet[helmetPos]=band;helmetPos=(helmetPos+1)%helmet.size();
            float color=std::tanh(1.7f*(band+.26f*d))/1.7f;
            x=.72f*x+.38f*color;
            break;}
        case 12:{
            // Dry, slightly rough voice: parallel presence band and soft
            // saturation, with no delay or amplitude modulation.
            s.lp+=.30f*(x-s.lp);s.hp+=.06f*(s.lp-s.hp);
            float presence=s.lp-s.hp;
            x=.70f*x+.38f*std::tanh(2.5f*presence)/2.5f;
            break;}
        case 11:{
            // Metallic resonance is a short comb layer, not a full ring modulator.
            s.lp+=.45f*(x-s.lp);
            s.hp+=.025f*(s.lp-s.hp);
            float band=s.lp-s.hp;
            float d=metallic[metallicPos];
            metallic[metallicPos]=.62f*band+.24f*d;
            metallicPos=(metallicPos+1)%metallic.size();
            float pulse=.80f+.20f*std::sin(6.28318530718f*float(s.phase)/720.f);
            s.phase=(s.phase+1)%720;
            x=.70f*x+.31f*band*pulse+.18f*d;
            break;}
        }
        return x;
    }
    void resetFx(int effect){
        if(effect>=13){speechColor[effect-13]=SpeechColor{};return;}
        fx[effect]=FxState{};
        if(effect==6){spectreDelay.fill(0);spectrePos=0;}
        if(effect==8){echo.fill(0);echoPos=0;}
        if(effect==9){roomA.fill(0);roomB.fill(0);roomPosA=roomPosB=0;}
        if(effect==10){helmet.fill(0);helmetPos=0;}
        if(effect==11){metallic.fill(0);metallicPos=0;}
    }
    explicit Impl(Mode m,long seed) : mode(m),stretch(seed) {
        if (m < Mode::Dry || m > Mode::BothUltra) throw std::invalid_argument("mode");
        if (usesNoise()) {
            if (rnnoise_get_frame_size() != frame) throw std::runtime_error("RNNoise frame size");
            noise.reset(rnnoise_create(nullptr));
            if (!noise) throw std::runtime_error("RNNoise init");
        }
        if (usesPitch()) {
            if (mode==Mode::PitchUltra||mode==Mode::BothUltra) {
                // Opt-in 16 ms window + 4 ms hop; reduced low-F0 resolution.
                stretch.configure(1,768,192,true);
            } else if (mode==Mode::PitchBalanced||mode==Mode::BothBalanced) {
                stretch.configure(1,3840,480,true);
            } else if (mode == Mode::PitchFast || mode == Mode::BothFast || mode == Mode::PitchAdaptive || mode == Mode::BothAdaptive || mode == Mode::PitchTracked || mode == Mode::BothTracked) {
                #ifdef VOXLAB_QA_WINDOW
                stretch.configure(1, VOXLAB_QA_WINDOW, 480, true);
#else
                stretch.configure(1, 1920, 480, true);
#endif
            } else {
                stretch.presetCheaper(1, rate, true);
            }
            stretch.setFormantBase((mode==Mode::PitchAdaptive||mode==Mode::BothAdaptive)?0.f:160.f/rate);
            stretch.setFormantFactor(1.f, true);
        }
    }
    bool usesNoise() const { return mode == Mode::Clean || mode == Mode::Both || mode == Mode::BothFast || mode==Mode::BothAdaptive || mode==Mode::BothTracked || mode==Mode::BothBalanced || mode==Mode::BothUltra; }
    bool usesPitch() const { return mode == Mode::Pitch || mode == Mode::Both || mode == Mode::PitchFast || mode == Mode::BothFast || mode==Mode::PitchAdaptive || mode==Mode::BothAdaptive || mode==Mode::PitchTracked || mode==Mode::BothTracked || mode==Mode::PitchBalanced || mode==Mode::BothBalanced || mode==Mode::PitchUltra || mode==Mode::BothUltra; }
};
Processor::Processor(Mode mode) : Processor(mode,static_cast<long>(std::random_device{}())) {}
Processor::Processor(Mode mode,long seed) : p(std::make_unique<Impl>(mode,seed)) {}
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
        if(p->mode==Mode::PitchTracked||p->mode==Mode::BothTracked){
            // Observe the actual normalized input to the shifter, never the processed output.
            // Retain a confident estimate through short unvoiced segments; no added lookahead.
            for(int i=0;i<frame;i++)if(p->tracker.push(src[i])){
                float hz=p->tracker.hz();
                if(hz>=65&&hz<=600&&p->tracker.confidence()>=.82f){
                    p->trackedHz=p->gotPitch?p->trackedHz+.3f*(hz-p->trackedHz):hz;
                    p->gotPitch=true;p->unvoiced=0;
                }else if(++p->unvoiced>18){
                    p->trackedHz+=.1f*(160.f-p->trackedHz);
                    p->gotPitch=false;p->unvoiced=19;
                }
            }
            p->stretch.setFormantBase(p->trackedHz/rate);
        }
#ifdef VOXLAB_QA_ABRUPT_PARAMETERS
        const float target=std::isfinite(semitones)?std::clamp(semitones,-12.f,12.f):0.f;
#else
        #ifdef VOXLAB_QA_RAMP_BLOCKS
        const float target=p->pitchRamp.update(semitones,12.f,VOXLAB_QA_RAMP_BLOCKS);
#else
        const float target=p->pitchRamp.update(semitones,12.f);
#endif
#endif
        if (p->lastPitch!=target) {
            p->stretch.setTransposeSemitones(target);
            p->lastPitch=target;
        }
#ifdef VOXLAB_QA_ABRUPT_PARAMETERS
        const float f=std::isfinite(formants)?std::clamp(formants,-6.f,6.f):0.f;
#else
        #ifdef VOXLAB_QA_RAMP_BLOCKS
        const float f=p->formantRamp.update(formants,6.f,VOXLAB_QA_RAMP_BLOCKS);
#else
        const float f=p->formantRamp.update(formants,6.f);
#endif
#endif
        if(p->lastFormants!=f){
            p->stretch.setFormantSemitones(f,true);
            p->lastFormants=f;
        }
        float* ins[]={src};
        float* outs[]={p->shifted.data()};
        p->stretch.process(ins,frame,outs,frame);
        src=p->shifted.data();
    }
    effect=std::clamp(effect,0,14);
    const int old=p->lastEffect;
    const bool switching=old>=0&&old!=effect;
    if(switching)p->resetFx(effect);
    for(int i=0;i<frame;i++) {
        const float inputSample=std::isfinite(src[i])?std::clamp(src[i],-.98f,.98f):0.f;
        float x=p->applyFx(inputSample,effect);
        if(switching){
            const float m=float(i+1)/frame;
            x=m*x+(1.f-m)*p->applyFx(inputSample,old);
        }
        output[i]=static_cast<int16_t>(std::lrint(std::clamp(x,-.98f,.98f)*32767.f));
    }
    p->lastEffect=effect;
}
}
