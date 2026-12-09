#pragma once
#include <memory>
#include <cstdint>

namespace voxlab {
constexpr int frame = 480;
constexpr int rate = 48000;
enum class Mode { Dry, Clean, Pitch, Both, PitchFast, BothFast, PitchAdaptive, BothAdaptive, PitchTracked, BothTracked, PitchBalanced, BothBalanced, PitchUltra, BothUltra };
class Processor {
public:
    explicit Processor(Mode mode);
    Processor(Mode mode,long seed);
    ~Processor();
    Processor(const Processor&) = delete;
    Processor& operator=(const Processor&) = delete;
    int delaySamples() const;
    void process(const int16_t* input, int16_t* output, float semitones, float formants=0.f, float noiseMix=1.f, int effect=0);
private:
    struct Impl;
    std::unique_ptr<Impl> p;
};
}
