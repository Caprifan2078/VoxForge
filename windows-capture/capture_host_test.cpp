#include "capture_host.h"
#include <algorithm>
#include <array>
#include <cmath>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <thread>
#include <atomic>

static void require(bool ok,const char* message){if(!ok)throw std::runtime_error(message);}
using Handle=std::unique_ptr<void,decltype(&vox_capture_destroy)>;
static Handle open(int mode=4){return Handle(vox_capture_create(mode,48000,1,480),vox_capture_destroy);}
int main(){
    try {
        require(vox_capture_version()==2,"ABI version");
        for(auto mode:{-1,12})require(!vox_capture_create(mode,48000,1,480),"bad mode");
        require(!vox_capture_create(4,44100,1,480),"bad rate");
        require(!vox_capture_create(4,48000,3,480),"bad channels");
        require(!vox_capture_create(4,48000,1,0),"zero max frames");
        require(!vox_capture_create(4,48000,1,4097),"oversized max");
        std::array<float,480> x{},y{};
        for(int i=0;i<480;++i)x[i]=.4f*std::sin(6.28318530718f*180*i/48000);
        auto h=open();require(bool(h),"create");
        require(vox_capture_delay(h.get())==2880,"fast delay including adapter");
        require(vox_capture_configure(h.get(),-50,-30,0,1),"configure");
        require(!vox_capture_configure(h.get(),121,0,0,0),"invalid config");
        require(vox_capture_process(h.get(),x.data(),y.data(),480,0),"first block");
        require(std::all_of(y.begin(),y.end(),[](float v){return v==0;}),"initial silence");
        for(int k=0;k<100;++k)require(vox_capture_process(h.get(),x.data(),y.data(),480,0),"process");
        require(std::any_of(y.begin(),y.end(),[](float v){return std::abs(v)>.001f;}),"no signal");
        require(vox_capture_process(h.get(),nullptr,y.data(),480,1),"explicit silence");
        vox_capture_stop(h.get());
        require(!vox_capture_configure(h.get(),0,0,0,0),"stop undone");
        y.fill(1);require(!vox_capture_process(h.get(),x.data(),y.data(),480,0),"stopped");
        require(std::all_of(y.begin(),y.end(),[](float v){return v==0;}),"stop leaked signal");
        h=open();require(bool(h),"reopen");
        y.fill(1);require(!vox_capture_process(h.get(),x.data(),y.data(),481,0),"oversize");
        require(std::all_of(y.begin(),y.end(),[](float v){return v==1;}),"oversize touched buffer");
        require(!vox_capture_process(h.get(),x.data(),y.data(),480,0),"oversize not terminal");
        h=open();require(bool(h),"reopen");
        require(!vox_capture_process(h.get(),nullptr,y.data(),480,0),"missing input");
        require(!vox_capture_process(h.get(),nullptr,y.data(),480,1),"bad buffer not terminal");
        h=open();require(bool(h),"reopen");
        std::atomic<bool> done{false};
        std::thread writer([&](){
            for(int i=0;i<50000&&!done.load();++i)
                vox_capture_configure(h.get(),i%241-120,i%121-60,i%101,i%13);
        });
        bool valid=true;
        for(int k=0;k<2000;++k){
            valid=valid&&vox_capture_process(h.get(),x.data(),y.data(),480,0);
            valid=valid&&std::all_of(y.begin(),y.end(),[](float v){return std::isfinite(v)&&std::abs(v)<=1;});
        }
        vox_capture_stop(h.get());done.store(true);writer.join();
        require(valid,"concurrent configuration");
        require(!vox_capture_configure(h.get(),0,0,0,0),"concurrent stop undone");
        // Stereo packet processing must be identical to independent mono DSPs.
        for(int mode:{0,4,8,10}){
            Handle stereo(vox_capture_create(mode,48000,2,480),vox_capture_destroy);
            auto left=open(mode),right=open(mode);
            require(stereo&&left&&right,"stereo create");
            for(auto* h:{stereo.get(),left.get(),right.get()})
                require(vox_capture_configure(h,-50,-30,0,1),"stereo configure");
            std::array<float,960> interleaved{},out{};
            std::array<float,480> r{},lout{},rout{};
            for(int i=0;i<480;++i)r[i]=.3f*std::cos(6.28318530718f*220*i/48000);
            for(int k=0;k<200;++k){
                const uint32_t n=k%3==0?127:480;
                for(uint32_t i=0;i<n;++i){interleaved[2*i]=x[i];interleaved[2*i+1]=r[i];}
                const int silent=k%7==0?1:0;
                require(vox_capture_process(left.get(),silent?nullptr:x.data(),lout.data(),n,silent),"mono left");
                require(vox_capture_process(right.get(),silent?nullptr:r.data(),rout.data(),n,silent),"mono right");
                if(k%2==0){
                    require(vox_capture_process(stereo.get(),silent?nullptr:interleaved.data(),interleaved.data(),n,silent),"stereo inplace");
                    out=interleaved;
                }else require(vox_capture_process(stereo.get(),silent?nullptr:interleaved.data(),out.data(),n,silent),"stereo split");
                for(uint32_t i=0;i<n;++i)require(out[2*i]==lout[i]&&out[2*i+1]==rout[i],"stereo channel mismatch");
            }
            vox_capture_stop(stereo.get());out.fill(1);
            require(!vox_capture_process(stereo.get(),interleaved.data(),out.data(),480,0),"stereo stopped");
            require(std::all_of(out.begin(),out.end(),[](float v){return v==0;}),"stereo stop not silent");
        }
        std::cout<<"CAPTURE_STEREO_PASS: four modes, independent channels, in-place, silent packets, terminal stop\n";
        std::cout<<"CAPTURE_HOST_PASS: format, lifecycle, terminal stop, concurrent controls\n";
        return 0;
    }catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}
}
