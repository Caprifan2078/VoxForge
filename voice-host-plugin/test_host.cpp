#include <algorithm>
#include <array>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstdint>
#include <vector>
#include <limits>
#include "capture_adapter.h"
#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#else
#include <dlfcn.h>
#define __cdecl
#endif
#include "vst.h"

#define REQ(x) do{if(!(x)){std::fprintf(stderr,"HOST_FAIL line %d: %s\n",__LINE__,#x);return 1;}}while(0)
int hostRate=48000;
intptr_t host(vst_effect*,VST_HOST_OPCODE op,int32_t,int64_t,void*,float){
    if(op==VST_HOST_OPCODE_01)return 2400;
    if(op==VST_HOST_OPCODE_10)return hostRate;
    if(op==VST_HOST_OPCODE_11)return 512;
    return 0;
}
using Main=vst_effect*(*)(vst_host_callback);
int main(int argc,char** argv){
    REQ(argc==3);
    const unsigned ch=std::atoi(argv[2]);REQ(ch==1||ch==2);
#ifdef _WIN32
    auto dll=LoadLibraryA(argv[1]);REQ(dll);
    auto mainFn=reinterpret_cast<Main>(GetProcAddress(dll,"VSTPluginMain"));
#else
    auto dll=dlopen(argv[1],RTLD_NOW|RTLD_LOCAL);if(!dll)std::fprintf(stderr,"%s\n",dlerror());
    REQ(dll);auto mainFn=reinterpret_cast<Main>(dlsym(dll,"VSTPluginMain"));
#endif
    REQ(mainFn);
    auto* e=mainFn(host);REQ(e);
    REQ(e->magic_number==VST_MAGICNUMBER&&e->num_inputs==int(ch)&&e->num_outputs==int(ch)&&e->num_params==4&&e->process_float);
    auto dispatch=[&](VST_EFFECT_OPCODE op,intptr_t value=0,float f=0.f){return e->control(e,op,0,value,nullptr,f);};
    dispatch(VST_EFFECT_OPCODE_INITIALIZE);
    dispatch(VST_EFFECT_OPCODE_SET_SAMPLE_RATE,0,48000.f);
    dispatch(VST_EFFECT_OPCODE_SET_BLOCK_SIZE,512);
    dispatch(VST_EFFECT_OPCODE_SUSPEND,1);
    dispatch(VST_EFFECT_OPCODE_PROCESS_BEGIN);
    voxlab::CaptureAdapter reference(voxlab::Mode::PitchFast);
    std::printf("HOST_LATENCY reported=%d native=%d\n",e->delay,reference.delaySamples());
    REQ(e->delay==reference.delaySamples());
    REQ(std::abs(e->get_parameter(e,0)-7.f/24.f)<.001f);
    constexpr unsigned count=48000;
    std::vector<float> in(count),out(count),right(count),expected(count);
    for(unsigned i=0;i<count;++i)in[i]=.22f*std::sin(6.28318530718*190*i/48000)+.09f*std::sin(6.28318530718*380*i/48000);
    REQ(reference.process(in.data(),expected.data(),count,-5,-3,0,0));
    const unsigned blocks[]={1,17,480,127,512,3,256};
    unsigned pos=0,part=0;
    while(pos<count){
        unsigned n=std::min(blocks[part++%7],count-pos);
        const float* src[]={in.data()+pos,right.data()+pos};
        float* dst[]={out.data()+pos,right.data()+pos};
        e->process_float(e,src,dst,n);pos+=n;
    }
    float g=0;double energy=0,diff=0;
    for(unsigned i=0;i<count;++i){
        g+=(.65f-g)*.0020811647f;
        REQ(std::isfinite(out[i])&&std::abs(out[i])<=.651f);
        REQ(std::abs(out[i]-expected[i]*g)<.0001f);
        if(ch==2)REQ(std::abs(right[i])<.0001f);
        energy+=out[i]*out[i];
        if(i>=unsigned(e->delay)){float d=out[i]-in[i-e->delay]*.65f;diff+=d*d;}
    }
    REQ(energy>1.&&diff>1.);
    // The effect must not leak previous audio after reactivation.
    dispatch(VST_EFFECT_OPCODE_PROCESS_END);dispatch(VST_EFFECT_OPCODE_SUSPEND,0);
    dispatch(VST_EFFECT_OPCODE_SUSPEND,1);dispatch(VST_EFFECT_OPCODE_PROCESS_BEGIN);
    std::array<float,512> zeros{},output{},output2{};
    const float* src[]={zeros.data(),zeros.data()};float* dst[]={output.data(),output2.data()};
    output.fill(1);output2.fill(1);e->process_float(e,src,dst,512);
    for(float v:output)REQ(v==0.f);
    if(ch==2)for(float v:output2)REQ(v==0.f);
    // Change the actual host parameter; verify a different fresh DSP result.
    dispatch(VST_EFFECT_OPCODE_PROCESS_END);dispatch(VST_EFFECT_OPCODE_SUSPEND,0);
    e->set_parameter(e,0,.75f);
    REQ(std::abs(e->get_parameter(e,0)-.75f)<.001f);
    dispatch(VST_EFFECT_OPCODE_SUSPEND,1);dispatch(VST_EFFECT_OPCODE_PROCESS_BEGIN);
    voxlab::CaptureAdapter higher(voxlab::Mode::PitchFast);
    REQ(higher.process(in.data(),expected.data(),count,6,-3,0,0));
    std::fill(right.begin(),right.end(),0.f);
    for(unsigned i=0;i<count;){
        unsigned n=std::min(512u,count-i);
        const float* a[]={in.data()+i,right.data()+i};float* b[]={out.data()+i,right.data()+i};
        e->process_float(e,a,b,n);i+=n;
    }
    g=0;energy=0;
    for(unsigned i=0;i<count;++i){
        g+=(.65f-g)*.0020811647f;
        REQ(std::abs(out[i]-expected[i]*g)<.0001f);
        energy+=out[i]*out[i];
    }
    REQ(energy>1.);
    // Unsupported formats are silent, never secretly expose raw voice.
    dispatch(VST_EFFECT_OPCODE_PROCESS_END);dispatch(VST_EFFECT_OPCODE_SUSPEND,0);
    hostRate=44100;
    dispatch(VST_EFFECT_OPCODE_SET_SAMPLE_RATE,0,44100.f);
    dispatch(VST_EFFECT_OPCODE_SUSPEND,1);dispatch(VST_EFFECT_OPCODE_PROCESS_BEGIN);
    zeros.fill(.2f);output.fill(1);output2.fill(1);e->process_float(e,src,dst,512);
    for(float v:output)REQ(v==0.f);
    if(ch==2)for(float v:output2)REQ(v==0.f);
    dispatch(VST_EFFECT_OPCODE_PROCESS_END);dispatch(VST_EFFECT_OPCODE_SUSPEND,0);
    dispatch(VST_EFFECT_OPCODE_DESTROY);
#ifdef _WIN32
    FreeLibrary(dll);
#else
    dlclose(dll);
#endif
    std::printf("VST_HOST_PASS channels=%u frames=%u energy=%.3f changed=%.3f; native DSP match, reset, unsupported rate\n",ch,count,energy,diff);
}
