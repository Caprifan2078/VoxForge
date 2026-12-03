#include "capture_ring.h"
#include "processor.h"
#include <oboe/Oboe.h>
#include <jni.h>
#include <memory>
#include <array>
namespace {
struct State final : oboe::AudioStreamDataCallback, oboe::AudioStreamErrorCallback {
    voxlab::CaptureRing<4096> ring;
    std::atomic<bool> failed{false};
    oboe::DataCallbackResult onAudioReady(oboe::AudioStream*,void* data,int32_t count) override {
        if(count<0||!ring.push(static_cast<const int16_t*>(data),static_cast<size_t>(count))){
            failed.store(true,std::memory_order_release);
            return oboe::DataCallbackResult::Stop;
        }
        return oboe::DataCallbackResult::Continue;
    }
    bool onError(oboe::AudioStream*,oboe::Result) override {
        // Only the owning worker stops/closes the stream.
        failed.store(true,std::memory_order_release);
        return true;
    }
};
struct Capture {
    std::shared_ptr<State> state=std::make_shared<State>();
    std::shared_ptr<oboe::AudioStream> stream;
    ~Capture(){if(stream){stream->requestStop();stream->close();}}
    bool open(){
        oboe::AudioStreamBuilder b;
        b.setDirection(oboe::Direction::Input)
         ->setFormat(oboe::AudioFormat::I16)
         ->setChannelCount(1)
         ->setSampleRate(voxlab::rate)
         ->setInputPreset(oboe::InputPreset::VoiceRecognition)
         ->setPerformanceMode(oboe::PerformanceMode::LowLatency)
         ->setSharingMode(oboe::SharingMode::Shared)
         ->setDataCallback(state)
         ->setErrorCallback(state);
        if(b.openStream(stream)!=oboe::Result::OK||!stream)return false;
        if(stream->getSampleRate()!=voxlab::rate||stream->getChannelCount()!=1||stream->getFormat()!=oboe::AudioFormat::I16)return false;
        return true;
    }
};
}
extern "C" JNIEXPORT jlong JNICALL Java_org_voxforge_lab_MainActivity_openOboe(JNIEnv*,jclass){
    try{auto c=std::make_unique<Capture>();if(!c->open())return 0;return reinterpret_cast<jlong>(c.release());}catch(...){return 0;}
}
extern "C" JNIEXPORT jint JNICALL Java_org_voxforge_lab_MainActivity_readOboe(JNIEnv* env,jclass,jlong h,jshortArray dst,jint offset,jint count){
    auto* c=reinterpret_cast<Capture*>(h);
    if(!c||!dst||offset<0||count<0||count>voxlab::frame||offset>env->GetArrayLength(dst)-count||c->state->failed.load(std::memory_order_acquire))return -1;
    std::array<int16_t,voxlab::frame> tmp{};
    auto n=c->state->ring.pop(tmp.data(),count);
    if(n)env->SetShortArrayRegion(dst,offset,n,tmp.data());
    return env->ExceptionCheck()?-1:static_cast<jint>(n);
}
extern "C" JNIEXPORT void JNICALL Java_org_voxforge_lab_MainActivity_closeOboe(JNIEnv*,jclass,jlong h){delete reinterpret_cast<Capture*>(h);}

extern "C" JNIEXPORT jboolean JNICALL Java_org_voxforge_lab_MainActivity_startOboe(JNIEnv*,jclass,jlong h){
    auto* c=reinterpret_cast<Capture*>(h);
    return c&&c->stream&&c->stream->requestStart()==oboe::Result::OK?JNI_TRUE:JNI_FALSE;
}
