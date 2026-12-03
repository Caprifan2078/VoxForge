#include <jni.h>
#include "processor.h"
#include <array>

extern "C" JNIEXPORT jlong JNICALL Java_org_voxforge_lab_MainActivity_create(JNIEnv*,jclass,jint mode) {
    try { return reinterpret_cast<jlong>(new voxlab::Processor(static_cast<voxlab::Mode>(mode))); }
    catch (...) { return 0; }
}
extern "C" JNIEXPORT jint JNICALL Java_org_voxforge_lab_MainActivity_delay(JNIEnv*,jclass,jlong h) {
    auto* p=reinterpret_cast<voxlab::Processor*>(h);
    return p?p->delaySamples():-1;
}
extern "C" JNIEXPORT void JNICALL Java_org_voxforge_lab_MainActivity_destroy(JNIEnv*,jclass,jlong h) {
    delete reinterpret_cast<voxlab::Processor*>(h);
}
extern "C" JNIEXPORT jboolean JNICALL Java_org_voxforge_lab_MainActivity_process(JNIEnv* env,jclass,jlong h,jshortArray src,jshortArray dst,jfloat pitch,jfloat formants,jfloat noiseMix) {
    auto* p=reinterpret_cast<voxlab::Processor*>(h);
    if(!p||!src||!dst||env->GetArrayLength(src)!=voxlab::frame||env->GetArrayLength(dst)!=voxlab::frame) return JNI_FALSE;
    std::array<int16_t,voxlab::frame> in{},out{};
    env->GetShortArrayRegion(src,0,voxlab::frame,in.data());
    if(env->ExceptionCheck()) return JNI_FALSE;
    try { p->process(in.data(),out.data(),pitch,formants,noiseMix); } catch(...) { return JNI_FALSE; }
    env->SetShortArrayRegion(dst,0,voxlab::frame,out.data());
    return env->ExceptionCheck()?JNI_FALSE:JNI_TRUE;
}

extern "C" JNIEXPORT jboolean JNICALL Java_org_voxforge_lab_MainActivity_processStyled(JNIEnv* env,jclass,jlong h,jshortArray src,jshortArray dst,jfloat pitch,jfloat formants,jfloat noiseMix,jint effect) {
    auto* p=reinterpret_cast<voxlab::Processor*>(h);
    if(!p||!src||!dst||env->GetArrayLength(src)!=voxlab::frame||env->GetArrayLength(dst)!=voxlab::frame) return JNI_FALSE;
    std::array<int16_t,voxlab::frame> in{},out{};
    env->GetShortArrayRegion(src,0,voxlab::frame,in.data());
    if(env->ExceptionCheck()) return JNI_FALSE;
    try { p->process(in.data(),out.data(),pitch,formants,noiseMix,effect); } catch(...) { return JNI_FALSE; }
    env->SetShortArrayRegion(dst,0,voxlab::frame,out.data());
    return env->ExceptionCheck()?JNI_FALSE:JNI_TRUE;
}
