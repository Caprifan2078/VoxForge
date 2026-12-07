#include "capture_adapter.h"
#include <iostream>
#include <vector>
#include <limits>
#include <stdexcept>
#include <chrono>
#include <cstdlib>
#include <new>
#ifdef _WIN32
#include <malloc.h>
#endif
// Count global C++ new calls on this thread, not malloc or OS allocations.
namespace {
thread_local bool tracking=false;
thread_local std::size_t allocations=0;
void* allocate(std::size_t n){
    if(tracking)++allocations;
    if(auto p=std::malloc(n?n:1))return p;throw std::bad_alloc();
}
void* alignedAllocate(std::size_t n,std::size_t alignment){
    if(tracking)++allocations;
#ifdef _WIN32
    auto p=_aligned_malloc(n?n:1,alignment);
#else
    void* p=nullptr;
    if(posix_memalign(&p,alignment,n?n:1)!=0)p=nullptr;
#endif
    if(p)return p;throw std::bad_alloc();
}
void alignedFree(void* p) noexcept {
#ifdef _WIN32
    _aligned_free(p);
#else
    std::free(p);
#endif
}
}
void* operator new(std::size_t n){return allocate(n);}
void* operator new[](std::size_t n){return allocate(n);}
void operator delete(void* p) noexcept{std::free(p);}
void operator delete[](void* p) noexcept{std::free(p);}
void operator delete(void* p,std::size_t) noexcept{std::free(p);}
void operator delete[](void* p,std::size_t) noexcept{std::free(p);}
void* operator new(std::size_t n,std::align_val_t a){return alignedAllocate(n,static_cast<std::size_t>(a));}
void* operator new[](std::size_t n,std::align_val_t a){return alignedAllocate(n,static_cast<std::size_t>(a));}
void operator delete(void* p,std::align_val_t) noexcept{alignedFree(p);}
void operator delete[](void* p,std::align_val_t) noexcept{alignedFree(p);}
void operator delete(void* p,std::size_t,std::align_val_t) noexcept{alignedFree(p);}
void operator delete[](void* p,std::size_t,std::align_val_t) noexcept{alignedFree(p);}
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
        for(int mode=0;mode<12;++mode){
            CaptureAdapter left(static_cast<Mode>(mode)),right(static_cast<Mode>(mode));
            std::array<float,frame> tone{},zeros{},o1{},o2{};
            for(int i=0;i<frame;++i)tone[i]=.4f*std::sin(6.28318530718f*180*i/rate);
            for(int k=0;k<20;++k){
                require(left.process(tone.data(),o1.data(),frame,-4,-2,.5f,8),"tail warmup");
                require(right.process(tone.data(),o2.data(),frame,-4,-2,.5f,8),"tail warmup");
            }
            for(int k=0;k<40;++k){
                require(left.processSilence(o1.data(),frame,-4,-2,.5f,8),"silent packet");
                require(right.process(zeros.data(),o2.data(),frame,-4,-2,.5f,8),"zero packet");
                require(o1==o2,"silent packet changed tail");
            }
        }
        CaptureAdapter missing(Mode::Dry);
        std::fill(out.begin(),out.end(),1.f);
        require(!missing.process(nullptr,out.data(),out.size()),"missing input accepted");
        require(std::all_of(out.begin(),out.end(),[](float v){return v==0;}),"missing input not silenced");
        require(!missing.processSilence(out.data(),out.size()),"missing input failure not sticky");
        CaptureAdapter missingOut(Mode::Dry);
        require(!missingOut.process(invalid.data(),nullptr,out.size()),"missing output accepted");
        require(!missingOut.process(invalid.data(),out.data(),out.size()),"missing output failure not sticky");
        std::size_t totalAlloc=0;
        for(int mode=0;mode<12;++mode){
            CaptureAdapter host(static_cast<Mode>(mode));
            std::array<float,frame> input{},output{};
            std::array<double,1200> times{};
            std::size_t late=0;bool success=true;
            allocations=0;tracking=true;
            for(std::size_t k=0;k<times.size();++k){
                for(int i=0;i<frame;++i)
                    input[i]=.3f*std::sin(6.28318530718f*(120.+k%200)*(i+double(k)*frame)/rate);
                const auto start=std::chrono::steady_clock::now();
                const auto pitch=float(int(k%25)-12),formant=float(int(k%13)-6);
                const auto effect=int((k/30)%13);
                bool ok=(k%11==0)?host.processSilence(output.data(),frame,pitch,formant,.5f,effect):
                    host.process(input.data(),output.data(),frame,pitch,formant,.5f,effect);
                times[k]=std::chrono::duration<double,std::milli>(std::chrono::steady_clock::now()-start).count();
                late+=times[k]>10.;
                success=success&&ok&&std::all_of(output.begin(),output.end(),[](float v){return std::isfinite(v)&&std::abs(v)<=1;});
            }
            tracking=false;
            const auto count=allocations;totalAlloc+=count;
            std::sort(times.begin(),times.end());
            std::cout<<"CAPTURE_RT mode="<<mode<<" blocks="<<times.size()
                     <<" cpp_new="<<count<<" p95_ms="<<times[1139]<<" max_ms="<<times.back()
                     <<" over_10ms="<<late<<std::endl;
            require(success,"realtime host processing failed");
        }
        require(totalAlloc==0,"global C++ allocations during processing");
        std::cout<<"CAPTURE_ADAPTER_PASS: 4 modes, variable packets, in-place, bounds, sticky failure\n";
        return 0;
    }catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}
}
