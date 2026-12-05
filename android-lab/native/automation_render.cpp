// Host-only QA. Exactly the same input and schedule for both linked cores.
#include "processor.h"
#include <array>
#include <fstream>
#include <iostream>
#include <stdexcept>
int main(int argc,char** argv){
    try{
        if(argc!=3)throw std::runtime_error("usage: automation_render input.pcm output.pcm");
        std::ifstream in(argv[1],std::ios::binary);
        std::ofstream out(argv[2],std::ios::binary|std::ios::trunc);
        if(!in||!out)throw std::runtime_error("open failed");
        voxlab::Processor p(voxlab::Mode::PitchFast,1337);
        std::array<int16_t,voxlab::frame> a{},b{};
        const float pitch[]={-7,5,-2,8},formant[]={-3,3,1,-4};
        int block=0;
        while(in.read(reinterpret_cast<char*>(a.data()),sizeof(a))||in.gcount()){
            if(in.gcount()!=sizeof(a)||block>=6100)throw std::runtime_error("invalid input length");
            int preset=(block/30)%4;
            p.process(a.data(),b.data(),pitch[preset],formant[preset],0,0);
            out.write(reinterpret_cast<const char*>(b.data()),sizeof(b));
            if(!out)throw std::runtime_error("write failed");
            ++block;
        }
        if(!in.eof()||block==0)throw std::runtime_error("invalid input");
        std::cout<<p.delaySamples()<<"\n";
    }catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}
}
