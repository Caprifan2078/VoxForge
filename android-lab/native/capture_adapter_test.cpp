#include "capture_adapter.h"
#include <iostream>
#include <vector>
#include <limits>
#include <stdexcept>
using namespace voxlab;
static void require(bool good,const char* msg){if(!good)throw std::runtime_error(msg);}
int main(){
    try {
        const std::size_t n=frame*200+137;
        std::vector<float> x(n),a(n),b(n);
        for(std::size_t i=0;i<n;++i)x[i]=float(int(i%163)-81)/128.f;
        const std::size_t sizes[]={1,7,127,479,480,481,960,2048,37};
        for(Mode mode:{Mode::Dry,Mode::PitchFast,Mode::PitchTracked,Mode::PitchBalanced}){
            CaptureAdapter whole(mode,42),split(mode,42),inplace(mode,42);
            require(whole.delaySamples()>=frame,"invalid delay");
            require(whole.process(x.data(),a.data(),n,-5,-3,0,1),"whole failed");
            std::size_t offset=0,k=0;
            while(offset<n){
                auto count=std::min(sizes[k++%9],n-offset);
                require(split.process(x.data()+offset,b.data()+offset,count,-5,-3,0,1),"split failed");
                offset+=count;
            }
            require(a==b,"packet segmentation altered result");
            b=x;
            require(inplace.process(b.data(),b.data(),n,-5,-3,0,1),"in-place failed");
            require(a==b,"in-place altered result");
            require(std::all_of(a.begin(),a.begin()+frame,[](float v){return v==0;}),"startup not silent");
            require(std::all_of(a.begin(),a.end(),[](float v){return std::isfinite(v)&&std::abs(v)<=1;}),"out of bounds");
            if(mode==Mode::Dry){
                require(whole.delaySamples()==frame,"dry latency");
                require(std::equal(x.begin(),x.end()-frame,a.begin()+frame),"dry ordering");
            }else require(a!=x,"effect not processed");
        }
        CaptureAdapter bad(Mode::Dry);
        std::vector<float> invalid(frame*2,0.25f),out(invalid.size());
        invalid[0]=std::numeric_limits<float>::quiet_NaN();
        invalid[1]=std::numeric_limits<float>::infinity();
        invalid[2]=2.f;invalid[3]=-2.f;
        require(bad.process(invalid.data(),out.data(),out.size()),"invalid sample recovery");
        require(out[frame]==0&&out[frame+1]==0&&out[frame+2]==32767.f/32768.f&&out[frame+3]==-1.f,"invalid sample handling");
        require(!bad.process(invalid.data(),out.data(),out.size(),99),"bad params accepted");
        require(std::all_of(out.begin(),out.end(),[](float v){return v==0;}),"failure not silent");
        require(!bad.process(invalid.data(),out.data(),out.size()),"failure not sticky");
        require(bad.process(nullptr,nullptr,0),"empty packet");
        std::cout<<"CAPTURE_ADAPTER_PASS: 4 modes, variable packets, in-place, bounds, sticky failure\n";
        return 0;
    }catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}
}
