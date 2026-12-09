#include "route_buffer.h"
#include <array>
#include <algorithm>
#include <cstdio>
#include <random>
#include <deque>
#define REQ(x) do{if(!(x)){std::printf("FAIL line %d\n",__LINE__);return 1;}}while(0)
int main(){
    voxmic::RouteBuffer r;int a=1,b=2,w=3,c=4,other=5;
    unsigned char in[4]={0x00,0x80,0xff,0x7f};unsigned char out[16];
    const unsigned char expected[8]={0,0,0,0x80,0,0,0xff,0x7f};
    REQ(r.start(&a,&w,false));REQ(!r.start(&b,&other,true));
    REQ(!r.push(&a,&w,in,4));REQ(r.start(&a,&c,true));
    REQ(!r.start(&a,&other,false));REQ(!r.start(&a,&w,true));
    REQ(r.push(&a,&w,in,4)==1);REQ(!r.push(&a,&other,in,4));
    REQ(r.pull(&a,&c,out,16)==1);REQ(std::equal(out,out+8,expected));REQ(std::all_of(out+8,out+16,[](auto x){return x==0;}));
    REQ(r.push(&a,&w,in,4)==1);r.stop(&w);REQ(r.start(&a,&w,false));REQ(!r.pull(&a,&c,out,8));REQ(std::all_of(out,out+8,[](auto x){return x==0;}));
    REQ(r.push(&a,&w,in,4)==1);r.discard(&b,&w);REQ(r.pull(&a,&c,out,8)==1);
    REQ(r.push(&a,&w,in,4)==1);r.discard(&a,&w);REQ(!r.pull(&a,&c,out,8));
    REQ(r.push(&a,&w,in,4)==1);REQ(!r.push(&a,&w,in,3));REQ(!r.pull(&a,&c,out,8));
    std::array<unsigned char,2880*4> full{};full.fill(0x77);
    REQ(r.push(&a,&w,full.data(),full.size())==2880);REQ(r.push(&a,&w,in,4)==1);REQ(r.pull(&a,&c,out,8)==1);REQ(std::equal(out,out+8,expected));REQ(!r.pull(&a,&c,out,8));
    REQ(!r.push(&a,&w,in,2881*4));REQ(!r.pull(&a,&c,out,7));
    r.stop(&c);r.stop(&w);REQ(r.start(&b,&other,true));REQ(!r.start(&a,&w,false));r.stop(&other);
    REQ(r.start(&a,&w,false));REQ(r.start(&a,&c,true));
    // Inspect object representation in a controlled test, not arbitrary memory.
    std::array<unsigned char,128> marker{};marker.fill(0xA7);
    auto retained=[&]{
        auto begin=reinterpret_cast<const unsigned char*>(&r);
        return std::search(begin,begin+sizeof(r),marker.begin(),marker.end())!=begin+sizeof(r);
    };
    std::array<unsigned char,256> copied{};
    REQ(r.push(&a,&w,marker.data(),marker.size())==32);REQ(retained());
    REQ(r.pull(&a,&c,copied.data(),copied.size())==32);REQ(!retained());
    REQ(r.push(&a,&w,marker.data(),marker.size())==32);r.stop(&w);REQ(!retained());
    REQ(r.start(&a,&w,false));
    REQ(r.push(&a,&w,marker.data(),marker.size())==32);r.discard(&a,&c);REQ(!retained());
    REQ(r.push(&a,&w,marker.data(),marker.size())==32);REQ(!r.pull(&a,&other,out,7));REQ(retained());
    REQ(!r.pull(&a,&c,out,7));REQ(!retained());REQ(!r.pull(&a,&c,out,8));
    std::mt19937 rng(42);std::deque<std::array<unsigned char,4>> reference;
    std::array<unsigned char,480*4> src{};std::array<unsigned char,480*8> dst{};
    unsigned long long transferred=0;
    for(unsigned k=0;k<100000;++k){
        unsigned n=1+rng()%480;
        if(rng()%2){
            for(unsigned i=0;i<n*4;++i)src[i]=static_cast<unsigned char>(rng());
            if(reference.size()+n>2880)reference.clear();
            for(unsigned i=0;i<n;++i)reference.push_back({src[i*4],src[i*4+1],src[i*4+2],src[i*4+3]});
            REQ(r.push(&a,&w,src.data(),n*4)==n);
        }else{
            const unsigned available=static_cast<unsigned>(std::min<size_t>(n,reference.size()));
            REQ(r.pull(&a,&c,dst.data(),n*8)==available);
            for(unsigned i=0;i<n;++i){
                std::array<unsigned char,4> v{};if(i<available){v=reference.front();reference.pop_front();}
                REQ(dst[i*8]==0&&dst[i*8+1]==0&&dst[i*8+2]==v[0]&&dst[i*8+3]==v[1]);
                REQ(dst[i*8+4]==0&&dst[i*8+5]==0&&dst[i*8+6]==v[2]&&dst[i*8+7]==v[3]);
            }
            transferred+=available;
        }
    }
    std::printf("ROUTE_BUFFER_PASS: 100000 randomized operations, %llu verified frames, lifecycle and adapter isolation\n",transferred);
}
