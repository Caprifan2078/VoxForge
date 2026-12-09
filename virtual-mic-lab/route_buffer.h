#pragma once
// Portable, allocation-free bridge. All calls serialized by the host.
// 48kHz stereo signed LE PCM16 input, stereo signed LE PCM32 output.
// A route exists only while matching render and capture sessions are active.
namespace voxmic {
class RouteBuffer {
    static constexpr unsigned capacity=2880; // 60 ms
    unsigned char data_[capacity*4]{};
    unsigned head_=0,count_=0;
    const void* adapter_=nullptr;
    const void* render_=nullptr;
    const void* capture_=nullptr;
    // Erase occupied slots, not only their indices. Consumed slots are
    // cleared in pull; this is in-memory hygiene, not a forensic wipe.
    void clear() noexcept {
        while(count_){
            const unsigned src=head_*4;
            for(unsigned j=0;j<4;++j)data_[src+j]=0;
            head_=(head_+1)%capacity;--count_;
        }
        head_=0;
    }
    bool active(const void* adapter) const noexcept {
        return adapter&&adapter==adapter_&&render_&&capture_;
    }
public:
    bool start(const void* adapter,const void* stream,bool capture) noexcept {
        if(!adapter||!stream||(adapter_&&adapter_!=adapter))return false;
        auto& slot=capture?capture_:render_;
        if(slot==stream)return true;
        if(slot||stream==(capture?render_:capture_))return false;
        adapter_=adapter;slot=stream;clear();return true;
    }
    void stop(const void* stream) noexcept {
        if(!stream)return;
        bool changed=false;
        if(render_==stream){render_=nullptr;changed=true;}
        if(capture_==stream){capture_=nullptr;changed=true;}
        if(changed)clear();
        if(!render_&&!capture_)adapter_=nullptr;
    }
    void discard(const void* adapter,const void* stream) noexcept {
        if(adapter&&adapter==adapter_&&stream&&(stream==render_||stream==capture_))clear();
    }
    unsigned push(const void* adapter,const void* stream,const unsigned char* src,unsigned bytes) noexcept {
        if(!active(adapter)||stream!=render_)return 0;
        if(!src||bytes%4||bytes/4>capacity){clear();return 0;}
        const unsigned frames=bytes/4;
        if(frames>capacity-count_)clear(); // drop stale backlog, not newest audio
        for(unsigned i=0;i<frames;++i){
            const unsigned dest=((head_+count_)%capacity)*4;
            for(unsigned j=0;j<4;++j)data_[dest+j]=src[i*4+j];
            ++count_;
        }
        return frames;
    }
    unsigned pull(const void* adapter,const void* stream,unsigned char* dst,unsigned bytes) noexcept {
        if(!dst||bytes%8||bytes/8>capacity){
            if(active(adapter)&&stream==capture_)clear();
            return 0; // caller must handle invalid packet
        }
        for(unsigned i=0;i<bytes;++i)dst[i]=0;
        if(!active(adapter)||stream!=capture_)return 0;
        const unsigned frames=bytes/8;
        const unsigned available=frames<count_?frames:count_;
        for(unsigned i=0;i<available;++i){
            const unsigned src=head_*4;
            // Exact sign-preserving PCM16->PCM32 conversion by byte placement.
            dst[i*8+2]=data_[src];dst[i*8+3]=data_[src+1];
            dst[i*8+6]=data_[src+2];dst[i*8+7]=data_[src+3];
            for(unsigned j=0;j<4;++j)data_[src+j]=0;
            head_=(head_+1)%capacity;--count_;
        }
        return available;
    }
};
}
