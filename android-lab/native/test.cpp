#include "processor.h"
#include "speech_color.h"
#include "pitch_tracker.h"
#include "parameter_ramp.h"
#include "capture_ring.h"
#include <thread>
#include <atomic>
#include <array>
#include <chrono>
#include <cmath>
#include <iostream>
#include <stdexcept>
#include <vector>
#include <algorithm>
#include <limits>
using namespace voxlab;
constexpr double pi=3.141592653589793;
void require(bool ok,const char* msg){if(!ok)throw std::runtime_error(msg);}
double power(const std::vector<double>& x,double hz){
    double re=0,im=0;
    for(size_t i=0;i<x.size();i++){double a=2*pi*hz*i/rate;re+=x[i]*cos(a);im+=x[i]*sin(a);}
    return re*re+im*im;
}
int main(){
    {
        ParameterRamp pitch,formant;
        require(pitch.update(-12,12)==-12,"initial pitch immediate");
        require(formant.update(6,6)==6,"initial formant immediate");
        for(int i=1;i<=5;i++){
            require(std::abs(pitch.update(12,12)-(-12+24.f*i/5))<.0001f,"pitch transition");
            require(std::abs(formant.update(-6,6)-(6-12.f*i/5))<.0001f,"formant transition");
        }
        for(int i=0;i<1000;i++)require(pitch.update(12,12)==12,"steady parameter exact");
        const float before=pitch.update(-12,12);
        require(std::abs(pitch.update(0,12)-before*.8f)<.0001f,"retarget from current");
        uint32_t seed=17;
        for(int i=0;i<100000;i++){
            seed=seed*1664525u+1013904223u;
            const float target=i%19==0?std::numeric_limits<float>::quiet_NaN():float(int(seed>>16)%101-50);
            const float v=pitch.update(target,12);
            require(std::isfinite(v)&&v>=-12.00001f&&v<=12.00001f,"pitch ramp bounded");
        }
        for(int i=0;i<5;i++)pitch.update(std::numeric_limits<float>::infinity(),12);
        require(pitch.update(0,12)==0,"invalid target recovery");
        std::cout<<"Parameter ramp: 100000 retargets, exact endpoints, 50 ms settling passed\n";
    }
    CaptureRing<8> small;
    int16_t seq[]={1,2,3,4,5,6,7,8,9}, dest[9]{};
    require(small.push(seq,8)&&!small.push(seq,1),"overflow rejection");
    require(small.pop(dest,3)==3&&dest[2]==3,"partial read");
    require(small.push(seq+8,1)&&small.pop(dest,8)==6&&dest[0]==4&&dest[5]==9,"wrap and FIFO");
    CaptureRing<4096> fifo;
    constexpr int count=1000000;
    std::atomic<bool> good{true};
    std::thread producer([&]{
        int16_t chunk[64];
        for(int i=0;i<count;){
            int n=std::min(64,count-i);
            for(int j=0;j<n;j++)chunk[j]=static_cast<int16_t>((i+j)%30000);
            if(fifo.push(chunk,n))i+=n;else std::this_thread::yield();
        }
    });
    for(int i=0;i<count;){
        int16_t chunk[113];
        auto n=fifo.pop(chunk,113);
        for(size_t j=0;j<n;j++)if(chunk[j]!=static_cast<int16_t>((i+j)%30000))good=false;
        i+=n;if(!n)std::this_thread::yield();
    }
    producer.join();
    require(good,"concurrent FIFO order");
    std::cout<<"1000000 samples: concurrent capture ring OK\\n";
    std::array<int16_t,frame> in{},out{};
    Processor dry(Mode::Dry);
    for(int i=0;i<frame;i++)in[i]=static_cast<int16_t>(i*133-31920);
    dry.process(in.data(),out.data(),0);
    require(in==out,"dry path not bit exact");
    // Zero wet mix must keep the original waveform, aligned by one frame.
    Processor blend(Mode::Clean);
    std::array<int16_t,frame> previous{};
    for(int b=0;b<50;b++){
        for(int i=0;i<frame;i++)in[i]=static_cast<int16_t>(12000*sin(2*pi*193*(b*frame+i)/rate));
        blend.process(in.data(),out.data(),0,0,0);
        for(int i=0;i<frame;i++)require(std::abs(int(out[i])-int(previous[i]))<=1,"zero noise mix alignment");
        previous=in;
    }
    // Three identical RNNoise states: verify a 0→100% blend is continuous and aligned.
    Processor wetRef(Mode::Clean),dryRef(Mode::Clean),ramped(Mode::Clean);
    std::array<int16_t,frame> wetBlock{},dryBlock{},rampBlock{};
    uint32_t mixRng=777;
    for(int k=0;k<120;k++){
        for(int i=0;i<frame;i++){
            mixRng=mixRng*1664525u+1013904223u;
            in[i]=static_cast<int16_t>(int(mixRng>>16)%12000-6000);
        }
        wetRef.process(in.data(),wetBlock.data(),0,0,1);
        dryRef.process(in.data(),dryBlock.data(),0,0,0);
        ramped.process(in.data(),rampBlock.data(),0,0,k<100?0:1);
        if(k==100){
            double difference=0;
            for(int i=0;i<frame;i++){
                double m=double(i+1)/frame;
                double expected=wetBlock[i]*m+dryBlock[i]*(1-m);
                require(std::abs(rampBlock[i]-expected)<=2.1,"noise mix ramp regression");
                difference+=std::abs(int(wetBlock[i])-int(dryBlock[i]));
            }
            require(difference>1000,"nontrivial noise mix fixture");
        }
    }
    // The ported anti-alias pitch tracker must reject alias tones and track low/high fundamentals.
    for(float hz:{65.f,100.f,160.f,240.f,320.f,440.f,600.f}){
        PitchTracker tracker(48000);
        for(int i=0;i<48000;i++)tracker.push(.2f*std::sin(2*pi*hz*i/rate));
        require(std::abs(tracker.hz()-hz)<2.f,"tracked F0 error");
    }
    for(float hz:{7780.f,8220.f}){
        PitchTracker tracker(48000);
        for(int i=0;i<48000;i++)tracker.push(.65f*std::sin(2*pi*hz*i/rate));
        require(tracker.hz()==0,"false pitch from alias");
    }
    std::cout<<"Pitch tracker: seven fundamentals, two alias rejection cases passed\n";
    // Weak fundamentals must not be mistaken for their dominant second harmonic.
    for(float hz:{90.f,100.f,160.f,220.f,290.f})for(float a:{.08f,.12f,.16f,.2f}){
        PitchTracker tracker(rate);
        for(int i=0;i<rate;i++){
            const double phase=2*pi*hz*i/rate;
            tracker.push(a*std::sin(phase)+.6*std::sin(2*phase));
        }
        require(std::abs(tracker.hz()-hz)<2.f,"octave doubling on dominant harmonic");
    }
    // A dense sweep catches octave halving from overly strict discrete peak selection.
    for(int hz=65;hz<=600;hz+=5)for(float noise:{0.f,.02f,.08f}){
        PitchTracker tracker(rate);uint32_t rng=123;
        for(int i=0;i<rate/2;i++){
            rng=rng*1664525u+1013904223u;
            const float n=((rng>>16)/65535.f-.5f)*noise;
            tracker.push(.2*std::sin(2*pi*hz*i/rate)+n);
        }
        require(std::abs(tracker.hz()-hz)<2.f,"frequency sweep error");
    }
    {
        PitchTracker tracker(rate);
        for(int i=0;i<rate;i++)tracker.push(.2*std::sin(2*pi*160*i/rate));
        tracker.push(std::numeric_limits<float>::quiet_NaN());
        tracker.push(std::numeric_limits<float>::infinity());
        for(int i=0;i<rate;i++)tracker.push(.2*std::sin(2*pi*160*i/rate));
        require(std::abs(tracker.hz()-160)<2.f,"pitch tracker did not recover from invalid samples");
    }
    std::cout<<"Pitch tracker: 324 sweep cases, 20 dominant-harmonic cases and invalid-input recovery passed\n";
    // Independent direct-path protection test against legacy ring and bitcrush.
    for(int effect:{13,14}){
        SpeechColor color;double dot=0,energy=0,delta=0,legacyDelta=0;
        float held=0;unsigned phase=0;
        for(int i=0;i<rate*3;i++){
            const float x=.55f*std::sin(2*pi*173*i/rate)+.2f*std::sin(2*pi*1700*i/rate);
            const float y=color.process(x,effect);
            require(std::isfinite(y)&&std::abs(y)<=1.f,"speech color bounds");
            float legacy;
            if(effect==13){legacy=x*(.32f+.68f*std::sin(2*pi*phase/480));phase=(phase+1)%480;}
            else{if(i%6==0)held=std::round(x*63.f)/63.f;legacy=held;}
            dot+=x*y;energy+=x*x;delta+=(x-y)*(x-y);legacyDelta+=(x-legacy)*(x-legacy);
        }
        require(dot/energy>.65&&delta>1&&delta<legacyDelta*.5,"direct speech path lost");
        for(int i=0;i<rate;i++)color.process(0,effect);
        require(std::abs(color.process(0,effect))<1e-6f,"stale speech color");
        for(int i=0;i<100000;i++)require(std::abs(color.process(i%2?-1.f:1.f,effect))<=1.f,"speech color full scale");
    }
    // Each special effect must actually alter PCM, remain bounded and retain energy.
    for(int effect=1;effect<=14;effect++){
        Processor plain(Mode::PitchFast),fx(Mode::PitchFast);
        std::array<int16_t,frame> normal{},styled{};
        double delta=0, energy=0;
        for(int k=0;k<200;k++){
            for(int i=0;i<frame;i++)in[i]=static_cast<int16_t>(9000*sin(2*pi*220*(k*frame+i)/rate)+3000*sin(2*pi*1700*(k*frame+i)/rate));
            plain.process(in.data(),normal.data(),0,0,1);
            fx.process(in.data(),styled.data(),0,0,1,effect);
            if(k>100)for(int i=0;i<frame;i++){
                require(std::abs(int(styled[i]))<=32114,"effect clipping");
                delta+=double(styled[i]-normal[i])*(styled[i]-normal[i]);
                energy+=double(styled[i])*styled[i];
            }
        }
        require(energy>1&&delta>100000,"effect does not affect signal");
    }
    std::cout<<"14 special effects: 2800 frames, bounded distinct audio passed\n";
    // Switching filters must not reuse stale memory or introduce a hard cut.
    {
        Processor mixed(Mode::PitchFast,1337),old(Mode::PitchFast,1337),next(Mode::PitchFast,1337);
        std::array<int16_t,frame> a{},b{},c{};
        for(int k=0;k<90;k++){
            for(int i=0;i<frame;i++)in[i]=static_cast<int16_t>(9000*sin(2*pi*193*(k*frame+i)/rate));
            mixed.process(in.data(),a.data(),0,0,0,k<50?2:7);
            old.process(in.data(),b.data(),0,0,0,2);
            next.process(in.data(),c.data(),0,0,0,k<50?2:7);
            require(a==c,"deterministic transition");
            if(k==50)require(std::abs(int(a[0])-int(b[0]))<=100,"hard cut at effect switch");
        }
    }
    // Spectre retains a direct path and adds a decaying, spectrally colored reflection.
    {
        Processor p(Mode::PitchFast,1337),dry(Mode::PitchFast,1337);
        std::array<int16_t,frame> a{},b{};
        double direct=0,styled=0,late=0,delta=0;
        for(int k=0;k<300;k++){
            for(int i=0;i<frame;i++)in[i]=k<60?static_cast<int16_t>(7000*sin(2*pi*193*(k*frame+i)/rate)+1600*sin(2*pi*2100*(k*frame+i)/rate)):0;
            p.process(in.data(),a.data(),-3,-4,0,6);dry.process(in.data(),b.data(),-3,-4,0,0);
            for(int i=0;i<frame;i++){
                require(std::abs(int(a[i]))<=32114,"spectre clipping");
                if(k>=20&&k<60){direct+=double(b[i])*b[i];styled+=double(a[i])*a[i];delta+=double(a[i]-b[i])*(a[i]-b[i]);}
                if(k>=280)late+=double(a[i])*a[i];
            }
        }
        require(direct>1&&styled>direct*.15&&delta>direct*.01,"spectre direct path and coloration");
        require(late<styled*.00001,"spectre tail did not decay");
        require(p.delaySamples()==dry.delaySamples(),"spectre latency changed");
    }
    // The dry presence layer must change coloration without adding a buffer.
    {
        Processor p(Mode::PitchFast,1337),old(Mode::PitchFast,1337);
        std::array<int16_t,frame> a{},b{};
        double energy=0,delta=0,late=0;
        for(int k=0;k<200;k++){
            for(int i=0;i<frame;i++)in[i]=k<80?static_cast<int16_t>(7000*sin(2*pi*193*(k*frame+i)/rate)+1600*sin(2*pi*2100*(k*frame+i)/rate)):0;
            p.process(in.data(),a.data(),-4,-4,0,12);old.process(in.data(),b.data(),-4,-4,0,7);
            for(int i=0;i<frame;i++){
                require(std::abs(int(a[i]))<=32114,"presence clipping");
                if(k>=20&&k<80){energy+=double(a[i])*a[i];delta+=double(a[i]-b[i])*(a[i]-b[i]);}
                if(k>=180)late+=double(a[i])*a[i];
            }
        }
        require(energy>1&&delta>energy*.001,"presence layer distinctness");
        require(late<energy*.00001,"presence tail");
        require(p.delaySamples()==old.delaySamples(),"presence latency changed");
    }
    // Echo and room must produce a bounded tail, then decay rather than stick.
    for(int effect:{8,9}){
        Processor p(Mode::PitchFast,1337);double tail=0,late=0;
        for(int k=0;k<300;k++){
            for(int i=0;i<frame;i++)in[i]=k<30?static_cast<int16_t>(9000*sin(2*pi*220*(k*frame+i)/rate)):0;
            p.process(in.data(),out.data(),0,0,0,effect);
            for(auto x:out){if(k>=40&&k<70)tail+=double(x)*x;if(k>=280)late+=double(x)*x;require(std::abs(int(x))<=32114,"delay effect bound");}
        }
        require(tail>1&&late<tail*.001,"delay tail decay");
    }
    // New character layers must preserve direct speech harmonics better than
    // the original generic ring effect. Identical seed, pitch and source.
    {
        Processor plain(Mode::PitchFast,1337),ring(Mode::PitchFast,1337),helmetFx(Mode::PitchFast,1337),metalFx(Mode::PitchFast,1337);
        std::array<int16_t,frame> a{},b{},c{},d{};
        std::vector<double> base,old,newA,newB;
        for(int k=0;k<200;k++){
            for(int i=0;i<frame;i++)in[i]=static_cast<int16_t>(7000*sin(2*pi*220*(k*frame+i)/rate)+1600*sin(2*pi*1760*(k*frame+i)/rate));
            plain.process(in.data(),a.data(),0,0,0,0);
            ring.process(in.data(),b.data(),0,0,0,1);
            helmetFx.process(in.data(),c.data(),0,0,0,10);
            metalFx.process(in.data(),d.data(),0,0,0,11);
            if(k>=100)for(int i=0;i<frame;i++){base.push_back(a[i]);old.push_back(b[i]);newA.push_back(c[i]);newB.push_back(d[i]);}
        }
        for(double hz:{220.,1760.}){
            double ref=power(base,hz),generic=power(old,hz);
            require(ref>1,"character harmonic fixture");
            require(power(newA,hz)>ref*.35&&power(newB,hz)>ref*.35,"direct speech harmonic loss");
            require(power(newA,hz)>generic&&power(newB,hz)>generic,"generic ring loses less harmonic energy");
        }
        require(newA!=newB,"character layers indistinguishable");
    }
    // Random rapid switching under loud and silent input; no stale delay tails
    // or out-of-range PCM may survive a prolonged zero input.
    {
        Processor p(Mode::PitchFast,1337);uint32_t rng=73;
        for(int k=0;k<1600;k++){
            for(int i=0;i<frame;i++){rng=rng*1664525u+1013904223u;in[i]=k<1200?static_cast<int16_t>(rng>>16):0;}
            int effect=k<1200?int((rng>>16)%15):14;
            p.process(in.data(),out.data(),0,0,0,effect);
            for(auto v:out){require(std::abs(int(v))<=32114,"rapid switch clipped");if(k>=1550)require(std::abs(int(v))<=1,"stale character tail");}
        }
    }
    // Simultaneous pitch/formant automation under rapid effect switching.
    {
        Processor p(Mode::PitchFast,1337);const int latency=p.delaySamples();
        uint32_t rng=37;
        for(int k=0;k<2000;k++){
            rng=rng*1664525u+1013904223u;
            const float pitch=float(int((rng>>16)%25)-12),formant=float(int((rng>>8)%13)-6);
            for(int i=0;i<frame;i++)in[i]=static_cast<int16_t>(9000*sin(2*pi*193*(k*frame+i)/rate));
            p.process(in.data(),out.data(),pitch,formant,0,int(rng%15));
            for(auto x:out)require(std::abs(int(x))<=32114,"automation output bound");
            require(p.delaySamples()==latency,"automation added buffer");
        }
        std::cout<<"DSP automation: 2000 blocks, bounded PCM and unchanged declared latency passed\n";
    }
    // Formant controls must change a harmonic-rich signal, not its target pitch.
    Processor f1(Mode::Pitch), f2(Mode::Pitch);
    std::array<int16_t,frame> a{},b{};
    double delta=0, energy=0;
    for(int k=0;k<200;k++){
        for(int i=0;i<frame;i++){
            double t=2*pi*160*(k*frame+i)/rate,v=0;
            for(int h=1;h<=12;h++)v+=sin(h*t)*(h==7?2500:500);
            in[i]=static_cast<int16_t>(v);
        }
        f1.process(in.data(),a.data(),3,-5,1);
        f2.process(in.data(),b.data(),3,5,1);
        if(k>100)for(int i=0;i<frame;i++){delta+=double(a[i]-b[i])*(a[i]-b[i]);energy+=double(a[i])*a[i];}
    }
    require(energy>1&&delta>energy*.001,"formant parameter must affect audio");
    int normalDelay=Processor(Mode::Pitch).delaySamples();
    require(Processor(Mode::PitchFast).delaySamples()<normalDelay,"fast mode must reduce delay");
    require(Processor(Mode::PitchBalanced).delaySamples()==4320,"balanced latency");
    require(Processor(Mode::BothBalanced).delaySamples()==4800,"balanced hybrid latency");
    for(auto mode:{Mode::Clean,Mode::Pitch,Mode::Both,Mode::PitchFast,Mode::BothFast,Mode::PitchAdaptive,Mode::BothAdaptive,Mode::PitchTracked,Mode::BothTracked,Mode::PitchBalanced,Mode::BothBalanced}){
        Processor p(mode); require(p.delaySamples()>=0,"invalid latency");
        std::vector<double> samples,ms; samples.reserve(rate);
        uint32_t rng=12345;
        double total=0;
        for(int b=0;b<3000;b++){
            const float shift=b<200?7.f:static_cast<float>((b/40)%25-12);
            for(int i=0;i<frame;i++){
                rng=rng*1664525u+1013904223u;
                double n=(mode==Mode::Pitch||mode==Mode::PitchFast||mode==Mode::PitchAdaptive||mode==Mode::PitchTracked||mode==Mode::PitchBalanced)?0:((rng>>16)/65535.0-.5)*1400;
                in[i]=static_cast<int16_t>(7000*sin(2*pi*220*(b*frame+i)/rate)+n);
            }
            auto t=std::chrono::steady_clock::now();
            p.process(in.data(),out.data(),shift);
            double dt=std::chrono::duration<double,std::milli>(std::chrono::steady_clock::now()-t).count();
            ms.push_back(dt);
            for(auto x:out){require(std::abs(int(x))<=32114,"clipping bound");total+=double(x)*x;if(b>=100&&b<200)samples.push_back(x);}
        }
        require(total>1,"silent processor");
        if(mode==Mode::Pitch||mode==Mode::PitchFast||mode==Mode::PitchAdaptive||mode==Mode::PitchTracked||mode==Mode::PitchBalanced){
            double target=220*std::pow(2.,7./12.);
            require(power(samples,target)>power(samples,220)*10,"pitch target not dominant");
        }
        p.process(in.data(),out.data(),std::numeric_limits<float>::quiet_NaN(),std::numeric_limits<float>::infinity(),std::numeric_limits<float>::quiet_NaN());
        std::sort(ms.begin(),ms.end());
        std::cout<<"mode "<<int(mode)<<" algorithm samples "<<p.delaySamples()<<" p95 ms "<<ms[ms.size()*95/100]<<" max ms "<<ms.back()<<"\n";
    }
    std::cout<<"33000 processed frames; dry, pitch, noise, mixed and invalid-pitch checks passed\n";
}
