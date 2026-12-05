// Offline, deterministic evaluation tool. Raw 48 kHz mono little-endian PCM16.
#include "processor.h"
#include <array>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <cmath>
int main(int argc,char** argv){
    try{
        if(argc!=7&&argc!=8)throw std::runtime_error("usage: render mode pitch formants noiseMix input.pcm output.pcm");
        int mode=std::stoi(argv[1]);
        if(mode<0||mode>11)throw std::runtime_error("bad mode");
        float pitch=std::stof(argv[2]),formants=std::stof(argv[3]),mix=std::stof(argv[4]);
        if(!std::isfinite(pitch)||!std::isfinite(formants)||!std::isfinite(mix))throw std::runtime_error("nonfinite parameters");
        std::ifstream in(argv[5],std::ios::binary);
        std::ofstream out(argv[6],std::ios::binary|std::ios::trunc);
        if(!in||!out)throw std::runtime_error("open failed");
        voxlab::Processor p(static_cast<voxlab::Mode>(mode),1337);
        std::array<int16_t,voxlab::frame> a{},b{};
        while(in.read(reinterpret_cast<char*>(a.data()),sizeof(a))||in.gcount()){
            if(in.gcount()!=sizeof(a))throw std::runtime_error("input must be padded to 480 samples");
            p.process(a.data(),b.data(),pitch,formants,mix,argc==8?std::stoi(argv[7]):0);
            out.write(reinterpret_cast<const char*>(b.data()),sizeof(b));
            if(!out)throw std::runtime_error("write failed");
        }
        if(!in.eof())throw std::runtime_error("read failed");
        std::cout<<p.delaySamples()<<"\n";
    }catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}
}
