#include "host_slot.h"
#include <atomic>
#include <thread>
#include <cstdio>
#include <cstdlib>
struct Engine{const unsigned marker; explicit Engine(unsigned x):marker(x){}};
#define REQ(x) do{if(!(x)){std::printf("HOST_SLOT_FAIL line %d\n",__LINE__);return 1;}}while(0)
int main(){
    voxlab::HostSlot slot;
    unsigned created=0,destroyed=0;
    auto create=[&](unsigned x){++created;return new Engine(x);};
    auto destroy=[&](void* p){++destroyed;delete static_cast<Engine*>(p);};
    slot.replace(create(1),destroy);
    {
        voxlab::HostSlot::Read read(slot);REQ(read.get()&&read.current());
        slot.replace(create(2),destroy);
        REQ(!read.current()&&static_cast<Engine*>(read.get())->marker==1&&destroyed==0);
        slot.replace(create(3),destroy);
        REQ(destroyed==1&&static_cast<Engine*>(read.get())->marker==1);
    }
    slot.reclaim(destroy);REQ(destroyed==2);
    std::atomic<bool> go{false},stop{false},bad{false};
    std::atomic<unsigned> reads{0};
    std::thread reader([&]{
        while(!go.load())std::this_thread::yield();
        do {
            voxlab::HostSlot::Read r(slot);
            if(auto* x=static_cast<Engine*>(r.get())){
                const auto marker=x->marker;
                if(marker<3||marker>50003)bad.store(true);
                if((marker&7)==0)std::this_thread::yield();
                if(x->marker!=marker)bad.store(true);
                ++reads;
            }
        }while(!stop.load());
    });
    go.store(true);
    while(!reads.load())std::this_thread::yield();
    for(unsigned i=4;i<=50003;++i)slot.replace(create(i),destroy);
    stop.store(true);reader.join();
    slot.replace(nullptr,destroy);slot.reclaim(destroy);
    REQ(!bad.load()&&reads.load()>0&&created==destroyed);
    std::printf("HOST_SLOT_PASS: %u engines, %u concurrent reader acquisitions, all reclaimed\n",created,reads.load());
}
