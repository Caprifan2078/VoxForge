#pragma once
#include "capture_adapter.h"
#include <algorithm>
#include <array>
#include <cmath>
#include <numeric>
#include <stdexcept>
#include <vector>

namespace voxhost {
inline bool supportedRate(double rate) noexcept {
    return rate==16000||rate==24000||rate==32000||rate==44100||
           rate==48000||rate==88200||rate==96000;
}
// Fixed 10ms blocks, exact rational phase, causal Blackman-windowed sinc.
// All coefficient allocation is on activation, never in the callback.
class BlockResampler {
public:
    static constexpr unsigned delay=32,taps=65;
    BlockResampler(unsigned src,unsigned dst):src_(src),dst_(dst) {
        if(!supportedRate(src)||!supportedRate(dst))throw std::invalid_argument("rate");
        gcd_=std::gcd(src,dst);
        coefficients_.resize(dst/gcd_);
        constexpr double pi=3.14159265358979323846;
        const double cutoff=.45*std::min(1.,double(dst)/src);
        for(unsigned phase=0;phase<coefficients_.size();++phase){
            const double frac=double(phase)/coefficients_.size();
            double sum=0;
            for(unsigned k=0;k<taps;++k){
                const double x=k-double(delay)+frac;
                const double sinc=std::abs(x)<1e-12?2*cutoff:std::sin(2*pi*cutoff*x)/(pi*x);
                const double window=.42-.5*std::cos(2*pi*k/(taps-1))+.08*std::cos(4*pi*k/(taps-1));
                coefficients_[phase][k]=static_cast<float>(sinc*window);
                sum+=coefficients_[phase][k];
            }
            for(auto& c:coefficients_[phase])c=static_cast<float>(c/sum);
        }
    }
    void block(const float* in,float* out) noexcept {
        const unsigned n=src_/100,m=dst_/100;
        for(unsigned j=0;j<m;++j){
            const unsigned numer=j*src_, base=numer/dst_;
            const auto& c=coefficients_[(numer%dst_)/gcd_];
            float sum=0;
            for(unsigned k=0;k<taps;++k){
                const int idx=int(base)-int(k);
                sum+=c[k]*(idx>=0?in[idx]:history_[int(taps-1)+idx]);
            }
            out[j]=sum;
        }
        std::copy_n(in+n-(taps-1),taps-1,history_.data());
    }
private:
    unsigned src_,dst_,gcd_=0;
    std::vector<std::array<float,taps>> coefficients_;
    std::array<float,taps-1> history_{};
};

class RateAdapter {
public:
    explicit RateAdapter(unsigned rate):rate_(rate),dsp_(voxlab::Mode::PitchFast) {
        if(!supportedRate(rate))throw std::invalid_argument("rate");
        if(rate!=48000){
            up_=std::make_unique<BlockResampler>(rate,48000);
            down_=std::make_unique<BlockResampler>(48000,rate);
        }
    }
    static unsigned latency(unsigned rate,unsigned coreDelay) noexcept {
        if(!supportedRate(rate))return 0;
        if(rate==48000)return coreDelay;
        return rate/100+BlockResampler::delay+
            (static_cast<unsigned long long>(coreDelay+BlockResampler::delay)*rate+47999)/48000;
    }
    unsigned delaySamples() const noexcept {return latency(rate_,dsp_.delaySamples());}
    bool process(const float* input,float* output,unsigned count,float pitch,float formant,int effect) noexcept {
        if(!count)return true;
        if(failed_||!input||!output){failed_=true;if(output)std::fill_n(output,count,0.f);return false;}
        if(!up_)return dsp_.process(input,output,count,pitch,formant,0.f,effect);
        const auto n=rate_/100;
        for(unsigned i=0;i<count;++i){
            const float x=input[i];
            in_[pos_]=std::isfinite(x)?std::clamp(x,-1.f,1.f):0.f;
            output[i]=std::clamp(out_[pos_],-1.f,1.f);
            if(++pos_==n){
                up_->block(in_.data(),coreIn_.data());
                if(!dsp_.process(coreIn_.data(),coreOut_.data(),480,pitch,formant,0.f,effect)){
                    failed_=true;std::fill_n(output,count,0.f);return false;
                }
                down_->block(coreOut_.data(),out_.data());
                pos_=0;
            }
        }
        return true;
    }
private:
    unsigned rate_,pos_=0;
    bool failed_=false;
    voxlab::CaptureAdapter dsp_;
    std::unique_ptr<BlockResampler> up_,down_;
    std::array<float,960> in_{},out_{};
    std::array<float,480> coreIn_{},coreOut_{};
};
}
