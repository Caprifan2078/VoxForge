#include "processor.h"
#include <array>
#include <chrono>
#include <cmath>
#include <iostream>
#include <stdexcept>
#include <vector>
#include <algorithm>
#include <limits>
using namespace voxlab;
constexpr double pi=3.141592653589793;
void require(bool ok,const char* msg){if(!ok)throw std::runtime_error(msg);}
double power(const std::vector<double>& x,double hz){
    double re=0,im=0;
    for(size_t i=0;i<x.size();i++){double a=2*pi*hz*i/rate;re+=x[i]*cos(a);im+=x[i]*sin(a);}
    return re*re+im*im;
}
int main(){
    std::array<int16_t,frame> in{},out{};
    Processor dry(Mode::Dry);
    for(int i=0;i<frame;i++)in[i]=static_cast<int16_t>(i*133-31920);
    dry.process(in.data(),out.data(),0);
    require(in==out,"dry path not bit exact");
    // Zero wet mix must keep the original waveform, aligned by one frame.
    Processor blend(Mode::Clean);
    std::array<int16_t,frame> previous{};
    for(int b=0;b<50;b++){
        for(int i=0;i<frame;i++)in[i]=static_cast<int16_t>(12000*sin(2*pi*193*(b*frame+i)/rate));
        blend.process(in.data(),out.data(),0,0,0);
        for(int i=0;i<frame;i++)require(std::abs(int(out[i])-int(previous[i]))<=1,"zero noise mix alignment");
        previous=in;
    }
    // Formant controls must change a harmonic-rich signal, not its target pitch.
    Processor f1(Mode::Pitch), f2(Mode::Pitch);
    std::array<int16_t,frame> a{},b{};
    double delta=0, energy=0;
    for(int k=0;k<200;k++){
        for(int i=0;i<frame;i++){
            double t=2*pi*160*(k*frame+i)/rate,v=0;
            for(int h=1;h<=12;h++)v+=sin(h*t)*(h==7?2500:500);
            in[i]=static_cast<int16_t>(v);
        }
        f1.process(in.data(),a.data(),3,-5,1);
        f2.process(in.data(),b.data(),3,5,1);
        if(k>100)for(int i=0;i<frame;i++){delta+=double(a[i]-b[i])*(a[i]-b[i]);energy+=double(a[i])*a[i];}
    }
    require(energy>1&&delta>energy*.001,"formant parameter must affect audio");
    int normalDelay=Processor(Mode::Pitch).delaySamples();
    require(Processor(Mode::PitchFast).delaySamples()<normalDelay,"fast mode must reduce delay");
    for(auto mode:{Mode::Clean,Mode::Pitch,Mode::Both,Mode::PitchFast,Mode::BothFast}){
        Processor p(mode); require(p.delaySamples()>=0,"invalid latency");
        std::vector<double> samples,ms; samples.reserve(rate);
        uint32_t rng=12345;
        double total=0;
        for(int b=0;b<3000;b++){
            const float shift=b<200?7.f:static_cast<float>((b/40)%25-12);
            for(int i=0;i<frame;i++){
                rng=rng*1664525u+1013904223u;
                double n=(mode==Mode::Pitch||mode==Mode::PitchFast)?0:((rng>>16)/65535.0-.5)*1400;
                in[i]=static_cast<int16_t>(7000*sin(2*pi*220*(b*frame+i)/rate)+n);
            }
            auto t=std::chrono::steady_clock::now();
            p.process(in.data(),out.data(),shift);
            double dt=std::chrono::duration<double,std::milli>(std::chrono::steady_clock::now()-t).count();
            ms.push_back(dt);
            for(auto x:out){require(std::abs(int(x))<=32114,"clipping bound");total+=double(x)*x;if(b>=100&&b<200)samples.push_back(x);}
        }
        require(total>1,"silent processor");
        if(mode==Mode::Pitch||mode==Mode::PitchFast){
            double target=220*std::pow(2.,7./12.);
            require(power(samples,target)>power(samples,220)*10,"pitch target not dominant");
        }
        p.process(in.data(),out.data(),std::numeric_limits<float>::quiet_NaN(),std::numeric_limits<float>::infinity(),std::numeric_limits<float>::quiet_NaN());
        std::sort(ms.begin(),ms.end());
        std::cout<<"mode "<<int(mode)<<" algorithm samples "<<p.delaySamples()<<" p95 ms "<<ms[ms.size()*95/100]<<" max ms "<<ms.back()<<"\n";
    }
    std::cout<<"15000 processed frames; dry, pitch, noise, mixed and invalid-pitch checks passed\n";
}
