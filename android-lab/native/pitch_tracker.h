#pragma once
#include <algorithm>
#include <array>
#include <cmath>

namespace voxlab {
// Port of the existing VoxForge 0.30 native pitch estimator.
// Normalized autocorrelation after 4th-order low-pass anti-alias filtering.
class PitchTracker {
    static constexpr int window=320, maxLag=160, capacity=512;
    std::array<float, capacity> samples{}, analysis{};
    std::array<double,capacity+1> sums{}, squares{};
    std::array<float,maxLag+1> correlation{};
    int cursor=0,count=0,ticks=0,decimation,decTick=0;
    struct Lowpass {
        double b0=1,b1=0,b2=0,a1=0,a2=0,z1=0,z2=0;
        void setup(double sr,double q){
            const double w=6.283185307179586*1200./sr;
            const double c=std::cos(w), a=std::sin(w)/(2*q), norm=1/(1+a);
            b0=(1-c)*.5*norm;b1=2*b0;b2=b0;
            a1=-2*c*norm;a2=(1-a)*norm;z1=z2=0;
        }
        float run(float x){
            const double y=b0*x+z1;
            z1=b1*x-a1*y+z2;z2=b2*x-a2*y;
            if(std::abs(z1)<1e-25)z1=0;
            if(std::abs(z2)<1e-25)z2=0;
            return float(y);
        }
    } low1,low2;
    float rate,estimate=0,certainty=0;
    void analyze(){
        const int lo=std::max(2,int(std::floor(rate/600))-1);
        const int hi=std::min(maxLag,int(std::ceil(rate/65))+1);
        sums[0]=squares[0]=0;
        for(int i=0;i<window+hi;++i){
            float x=samples[(cursor+capacity-1-i)%capacity];
            analysis[i]=x;sums[i+1]=sums[i]+x;squares[i+1]=squares[i]+double(x)*x;
        }
        const double sum=sums[window],energy=squares[window]-sum*sum/window;
        if(energy/window<1e-5){estimate=certainty=0;return;}
        float best=0;int peak=0;
        for(int lag=lo;lag<=hi;++lag){
            const double otherSum=sums[lag+window]-sums[lag];
            const double other=squares[lag+window]-squares[lag]-otherSum*otherSum/window;
            float a=0,b=0,c=0,d=0;
            for(int i=0;i<window;i+=4){
                a+=analysis[i]*analysis[i+lag];b+=analysis[i+1]*analysis[i+lag+1];
                c+=analysis[i+2]*analysis[i+lag+2];d+=analysis[i+3]*analysis[i+lag+3];
            }
            const double cross=double(a)+b+c+d-sum*otherSum/window;
            correlation[lag]=float(std::clamp(cross/std::sqrt(std::max(energy*other,1e-20)),-1.,1.));
            if(correlation[lag]>best){best=correlation[lag];peak=lag;}
        }
        if(best<.77f||!peak){estimate=certainty=0;return;}
        for(int lag=lo+1;lag<hi;++lag){
            if(correlation[lag]>=best*.92f&&correlation[lag]>=correlation[lag-1]&&correlation[lag]>=correlation[lag+1]){peak=lag;break;}
        }
        float offset=0;
        if(peak>lo&&peak<hi){float a=correlation[peak-1],b=correlation[peak],c=correlation[peak+1],den=a-2*b+c;if(std::abs(den)>1e-6f)offset=std::clamp(.5f*(a-c)/den,-.5f,.5f);}
        const float hz=rate/(peak+offset);
        if(hz<64.f||hz>601.f){estimate=certainty=0;return;}
        estimate=std::clamp(hz,65.f,600.f);certainty=correlation[peak];
    }
public:
    explicit PitchTracker(float sr):decimation(std::max(1,int(std::ceil(sr/8000)))),rate(sr/decimation){low1.setup(sr,.5411961001);low2.setup(sr,1.3065629649);}
    bool push(float x){const float filtered=low2.run(low1.run(x));if(++decTick<decimation)return false;decTick=0;samples[cursor]=filtered;cursor=(cursor+1)%capacity;count=std::min(capacity,count+1);if(++ticks<int(rate*.012f))return false;ticks=0;if(count>=window+maxLag){analyze();return true;}return false;}
    float hz()const{return estimate;}
    float confidence()const{return certainty;}
};
}
