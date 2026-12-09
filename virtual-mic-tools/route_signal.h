#pragma once
#include <array>
#include <cstdint>
#include <cmath>
#include <cstddef>
namespace voxtest {
constexpr unsigned rate=48000, lead=24000, mark=8192, rendered=120000, captured=144000;
using Frame=std::array<std::int16_t,2>;
using Marker=std::array<Frame,mark>;
inline Marker marker(std::uint32_t a=742u,std::uint32_t b=19531u){
    Marker result{};
    if(a==b)b^=0x9e3779b9u;
    std::uint32_t s[2]={a,b};
    int target[2]={0,0},value[2]={0,0};
    for(unsigned n=0;n<mark;++n)for(unsigned ch=0;ch<2;++ch){
        if(n%8==0){s[ch]=s[ch]*1664525u+1013904223u;target[ch]=s[ch]&0x80000000u?2400:-2400;}
        value[ch]=(value[ch]+target[ch])/2;
        result[n][ch]=static_cast<std::int16_t>(value[ch]);
    }
    return result;
}
inline Frame sample(const Marker& m,unsigned n){
    return n>=lead&&n-lead<mark?m[n-lead]:Frame{};
}
struct Match {double correlation=0,gain=0;unsigned offset=0;};
inline Match scan(const Frame* data,unsigned count,const Marker& m,unsigned ch,unsigned ref){
    Match best;
    if(!data||count<mark||count>captured||ch>1||ref>1)return best;
    // Search all possible sample offsets using 1/16 of the marker, then
    // recompute the winning alignment using every sample.
    double e=0;
    for(unsigned j=0;j<mark;j+=16)e+=double(m[j][ref])*m[j][ref];
    if(e<=0)return best;
    for(unsigned k=0;k<=count-mark;++k){
        double dot=0,power=0;
        for(unsigned j=0;j<mark;j+=16){
            const double x=data[k+j][ch];dot+=x*m[j][ref];power+=x*x;
        }
        const double corr=power>0?dot/std::sqrt(power*e):0;
        if(std::abs(corr)>std::abs(best.correlation))best={corr,dot/e,k};
    }
    double dot=0,power=0; e=0;
    for(unsigned j=0;j<mark;++j){
        double x=data[best.offset+j][ch],y=m[j][ref];dot+=x*y;power+=x*x;e+=y*y;
    }
    if(e<=0)return Match{};
    best.correlation=power>0?dot/std::sqrt(power*e):0;
    best.gain=dot/e;
    return best;
}
struct Report {Match direct[2],cross[2];bool pass=false;unsigned peak=0;};
inline Report evaluate(const Frame* data,unsigned count,const Marker& m){
    Report r;
    if(!data||count!=captured)return r;
    for(unsigned j=0;j<count;++j)for(auto x:data[j]){
        unsigned mag=static_cast<unsigned>(x<0?-int(x):int(x));if(mag>r.peak)r.peak=mag;
    }
    r.pass=r.peak<32767;
    for(unsigned ch=0;ch<2;++ch){
        r.direct[ch]=scan(data,count,m,ch,ch);
        r.cross[ch]=scan(data,count,m,ch,1-ch);
        const auto q=r.direct[ch];
        if(!std::isfinite(q.correlation)||!std::isfinite(q.gain)||q.correlation<.75||q.gain<.05||q.gain>2||std::abs(r.cross[ch].correlation)>.35||q.offset<lead/2||q.offset>lead+rate)
            r.pass=false;
        // Outside a generous marker margin, only silence should be present.
        for(unsigned j=0;j<count;++j)if(j+480<q.offset||j>=q.offset+mark+480){
            if(std::abs(int(data[j][ch]))>128)r.pass=false;
        }
    }
    auto a=r.direct[0].offset,b=r.direct[1].offset;
    if((a>b?a-b:b-a)>96)r.pass=false;
    return r;
}
}
