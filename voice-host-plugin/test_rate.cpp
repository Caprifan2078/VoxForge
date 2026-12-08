#include "rate_adapter.h"
#include <cstdio>
#include <vector>
#define REQ(x) do{if(!(x)){std::fprintf(stderr,"RATE_FAIL line %d: %s\n",__LINE__,#x);return 1;}}while(0)
int main(){
    using namespace voxhost;
    constexpr double pi=3.14159265358979323846;
    for(unsigned rate:{16000,24000,32000,44100,88200,96000}){
        BlockResampler a(rate,48000),b(48000,rate);
        std::vector<float> input(rate/100),output(rate/100),mid(480);
        double energy=0,error=0;
        const double latency=32.+32.*rate/48000.;
        for(unsigned block=0;block<100;++block){
            for(unsigned j=0;j<input.size();++j)
                input[j]=.5*std::sin(2*pi*1000*(block*input.size()+j)/rate);
            a.block(input.data(),mid.data());b.block(mid.data(),output.data());
            if(block<2)continue;
            for(unsigned j=0;j<output.size();++j){
                const double ref=.5*std::sin(2*pi*1000*(block*input.size()+j-latency)/rate);
                energy+=ref*ref;error+=(output[j]-ref)*(output[j]-ref);
            }
        }
        REQ(error/energy<.0001);
        std::printf("RATE_FIR_PASS %u relative_rms=%.6f\n",rate,std::sqrt(error/energy));
    }
    // Downsampling 48k to 16k: reject a 12k tone before it aliases to 4k.
    BlockResampler down(48000,16000);
    std::array<float,480> in{};std::array<float,160> out{};
    double power=0;
    for(unsigned block=0;block<100;++block){
        for(unsigned j=0;j<in.size();++j)in[j]=std::sin(2*pi*12000*(block*480+j)/48000);
        down.block(in.data(),out.data());
        if(block>1)for(float x:out)power+=x*x;
    }
    double rms=std::sqrt(power/(98*160));
    REQ(rms<.005);
    std::printf("RATE_ALIAS_PASS rms=%.8f\n",rms);
}
