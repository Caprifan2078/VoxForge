#pragma once
#include <atomic>
#include <cassert>

namespace voxlab {
// One RT reader, one serialized non-RT writer. All reclamation on writer.
// Sequential consistency makes the hazard publication/revalidation ordering
// explicit. A contested acquire returns no host rather than spinning.
class HostSlot {
    std::atomic<void*> current_{nullptr}, hazard_{nullptr};
    void* retired_=nullptr;
    static_assert(std::atomic<void*>::is_always_lock_free,"RT pointer operations must be lock-free");
public:
    HostSlot()=default;
    HostSlot(const HostSlot&)=delete;
    HostSlot& operator=(const HostSlot&)=delete;
    ~HostSlot(){assert(!current_.load()&&!hazard_.load()&&!retired_);}
    class Read {
        HostSlot& slot_;
        void* value_=nullptr;
    public:
        explicit Read(HostSlot& slot)noexcept:slot_(slot){
            value_=slot_.current_.load();
            slot_.hazard_.store(value_);
            if(value_!=slot_.current_.load()){
                slot_.hazard_.store(nullptr);value_=nullptr;
            }
        }
        ~Read(){slot_.hazard_.store(nullptr);}
        Read(const Read&)=delete;
        Read& operator=(const Read&)=delete;
        void* get()const noexcept{return value_;}
        bool current()const noexcept{return value_&&value_==slot_.current_.load();}
    };
    template<class Destroy> void reclaim(Destroy destroy)noexcept{
        if(retired_&&retired_!=hazard_.load()){
            auto old=retired_;retired_=nullptr;destroy(old);
        }
    }
    template<class Destroy> void replace(void* next,Destroy destroy)noexcept{
        reclaim(destroy);
        auto old=current_.exchange(next);
        if(old&&old!=next){
            if(old==hazard_.load()){
                // One reader cannot pin two objects. The previous retired
                // object, if any, is unreachable and no longer protected.
                if(retired_){destroy(retired_);retired_=nullptr;}
                retired_=old;
            }else destroy(old);
        }
        reclaim(destroy);
    }
};
}
