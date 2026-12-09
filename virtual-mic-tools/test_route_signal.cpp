#include "route_signal.h"
#include <vector>
#include <cstdio>
#define REQ(x) do{if(!(x)){std::printf("SIGNAL_FAIL line %d\n",__LINE__);return 1;}}while(0)
int main(){
    using namespace voxtest;
    auto m=marker();std::vector<Frame> data(captured);
    constexpr unsigned at=lead+1731;
    for(unsigned j=0;j<mark;++j)for(unsigned ch=0;ch<2;++ch)data[at+j][ch]=m[j][ch]/2;
    auto r=evaluate(data.data(),captured,m);
    REQ(r.pass);REQ(r.direct[0].offset==at&&r.direct[1].offset==at);
    REQ(r.direct[0].gain>.49&&r.direct[0].gain<.51);
    // Previous run's marker cannot satisfy a new challenge.
    auto fresh=marker(123456u,987654u);
    REQ(!evaluate(data.data(),captured,fresh).pass);
    for(unsigned j=0;j<mark;++j)data[at+j]=fresh[j];
    REQ(evaluate(data.data(),captured,fresh).pass);
    REQ(!evaluate(data.data(),captured,m).pass);
    Marker empty{};REQ(!evaluate(data.data(),captured,empty).pass);
    for(unsigned j=0;j<mark;++j)for(unsigned ch=0;ch<2;++ch)data[at+j][ch]=m[j][ch]/2;
    data[0][0]=200;REQ(!evaluate(data.data(),captured,m).pass);data[0][0]=0;
    for(auto& f:data)std::swap(f[0],f[1]);REQ(!evaluate(data.data(),captured,m).pass);
    for(auto& f:data)f={};REQ(!evaluate(data.data(),captured,m).pass);
    REQ(!evaluate(nullptr,captured,m).pass);
    REQ(!evaluate(data.data(),captured-1,m).pass);
    std::puts("ROUTE_SIGNAL_PASS: exact alignment, gain, contamination, channel swap, silence, invalid length");
}
