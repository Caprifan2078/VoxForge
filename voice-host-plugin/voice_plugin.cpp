// Optional audio-effect host plugin, not a driver, installer or device selector.
#include "DistrhoPlugin.hpp"
#include "capture_adapter.h"
#include <algorithm>
#include <array>
#include <atomic>
#include <cmath>
#include <memory>

START_NAMESPACE_DISTRHO
namespace {
constexpr unsigned channels=VOX_CHANNELS,chunk=512;
static_assert(channels==1||channels==2);
static_assert(std::atomic<float>::is_always_lock_free);
constexpr float defaults[]={-5.f,-3.f,.65f,0.f};
constexpr float minima[]={-12.f,-6.f,0.f,0.f};
constexpr float maxima[]={12.f,6.f,1.f,12.f};
class Voice final : public Plugin {
    std::array<std::atomic<float>,4> values{};
    std::array<std::unique_ptr<voxlab::CaptureAdapter>,channels> dsp;
    std::array<std::array<float,chunk>,channels> scratch{};
    bool ready=false;
    float gain=0;
    void silence(float** output,uint32_t frames) noexcept {
        if(output)for(unsigned ch=0;ch<channels;++ch)if(output[ch])std::fill_n(output[ch],frames,0.f);
    }
public:
    Voice():Plugin(4,0,0) {
        for(unsigned i=0;i<4;++i)values[i].store(defaults[i],std::memory_order_relaxed);
        // Same engine as Classic. Query latency, do not hardcode a delay.
        try {voxlab::CaptureAdapter probe(voxlab::Mode::PitchFast);setLatency(probe.delaySamples());}
        catch(...) {setLatency(0);}
    }
protected:
    const char* getLabel() const override{return channels==1?"VoxForgeVoiceMono":"VoxForgeVoiceStereo";}
    const char* getDescription() const override{return "VoxForge Classic voice effect, 48000 Hz, explicit host insertion.";}
    const char* getMaker() const override{return "VoxForge";}
    const char* getHomePage() const override{return "https://github.com/Caprifan2078/VoxForge";}
    const char* getLicense() const override{return "Copyright VoxForge contributors";}
    uint32_t getVersion() const override{return d_version(0,1,0);}
    int64_t getUniqueId() const override{return channels==1?d_cconst('V','x','M','1'):d_cconst('V','x','S','2');}
    void initAudioPort(bool input,uint32_t index,AudioPort& port) override {
        Plugin::initAudioPort(input,index,port);
        port.groupId=channels==1?kPortGroupMono:kPortGroupStereo;
    }
    void initParameter(uint32_t index,Parameter& p) override{
        if(index>=4)return;
        const char* names[]={"Pitch","Formant","Gain","Effect"};
        const char* symbols[]={"pitch","formant","gain","effect"};
        p.name=names[index];p.symbol=symbols[index];
        p.unit=index<2?"st":"";
        p.hints=kParameterIsAutomatable|(index==3?kParameterIsInteger:0);
        p.ranges.def=defaults[index];p.ranges.min=minima[index];p.ranges.max=maxima[index];
    }
    float getParameterValue(uint32_t index) const override {
        return index<4?values[index].load(std::memory_order_relaxed):0.f;
    }
    void setParameterValue(uint32_t index,float value) override {
        if(index>=4||!std::isfinite(value))return;
        value=std::clamp(value,minima[index],maxima[index]);
        if(index==3)value=std::round(value);
        values[index].store(value,std::memory_order_relaxed);
    }
    void activate() override{
        ready=false;gain=0;
        for(auto& d:dsp)d.reset();
        if(getSampleRate()!=48000.)return;
        try{
            for(auto& d:dsp)d=std::make_unique<voxlab::CaptureAdapter>(voxlab::Mode::PitchFast);
            setLatency(dsp[0]->delaySamples());ready=true;
        }catch(...){for(auto& d:dsp)d.reset();}
    }
    void deactivate() override{ready=false;gain=0;for(auto& d:dsp)d.reset();}
    void run(const float** input,float** output,uint32_t frames) override {
        if(!frames)return;
        if(!ready||!input||!output){silence(output,frames);return;}
        for(unsigned ch=0;ch<channels;++ch)
            if(!input[ch]||!output[ch]){ready=false;silence(output,frames);return;}
        if constexpr(channels==2)if(output[0]==output[1]){ready=false;silence(output,frames);return;}
        const float pitch=getParameterValue(0),formant=getParameterValue(1),target=getParameterValue(2);
        const int effect=static_cast<int>(getParameterValue(3));
        for(uint32_t pos=0;pos<frames;){
            const auto n=std::min(chunk,frames-pos);
            // Snapshot both input channels before writing either one.
            for(unsigned ch=0;ch<channels;++ch)std::copy_n(input[ch]+pos,n,scratch[ch].data());
            for(unsigned ch=0;ch<channels;++ch)
                if(!dsp[ch]->process(scratch[ch].data(),output[ch]+pos,n,pitch,formant,0.f,effect)){
                    ready=false;silence(output,frames);return;
                }
            for(uint32_t i=0;i<n;++i){
                // Fixed ~10ms smoothing independent of host packet boundaries.
                gain+=(target-gain)*.0020811647f;
                for(unsigned ch=0;ch<channels;++ch)output[ch][pos+i]*=gain;
            }
            pos+=n;
        }
    }
};
}
Plugin* createPlugin(){return new Voice();}
END_NAMESPACE_DISTRHO
