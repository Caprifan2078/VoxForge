package org.voxforge.lab;

import ai.onnxruntime.*;
import java.io.*;
import java.nio.LongBuffer;
import java.nio.FloatBuffer;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.Arrays;
import java.util.HashMap;
import java.util.Map;

/** Local Silero VAD v6.2. Neural speech detection, not a speaker conversion model.
 * One session per offline job; no inference on the UI or LIVE audio thread.
 */
final class NeuralSpeech implements AutoCloseable {
    static final int WINDOW=1536; // 32 ms of 48 kHz audio, resampled to 512 samples.
    private final OrtEnvironment env=OrtEnvironment.getEnvironment();
    private final OrtSession session;
    private static final double[] FIR=kernel();
    private final float[] input=new float[576];
    private final FloatBuffer inputBuffer=direct(576),stateBuffer=direct(256);
    private static FloatBuffer direct(int size){return ByteBuffer.allocateDirect(size*4).order(ByteOrder.nativeOrder()).asFloatBuffer();}
    NeuralSpeech(byte[] model)throws OrtException{
        try(OrtSession.SessionOptions options=new OrtSession.SessionOptions()){
            options.setIntraOpNumThreads(1);options.setInterOpNumThreads(1);
            session=env.createSession(model,options);
        }
    }
    private static double[] kernel(){
        double[] h=new double[63];double sum=0;
        for(int i=0;i<h.length;i++){
            int n=i-31;double cutoff=7000./48000;
            h[i]=(n==0?2*cutoff:Math.sin(2*Math.PI*cutoff*n)/(Math.PI*n))*(.42+.5*Math.cos(Math.PI*n/31)+.08*Math.cos(2*Math.PI*n/31));
            sum+=h[i];
        }
        for(int i=0;i<h.length;i++)h[i]/=sum;
        return h;
    }
    private float probability(short[] pcm,int offset,Map<String,OnnxTensor> feeds)throws OrtException,IOException{
        for(int i=0;i<512;i++){
            int center=offset+3*i;double value=0;
            // Most samples are interior: avoid 63 per-tap bounds branches.
            int first=Math.max(0,31-center),last=Math.min(FIR.length,pcm.length-center+31);
            for(int j=first;j<last;j++)value+=pcm[center+j-31]*FIR[j];
            input[64+i]=(float)Math.max(-1,Math.min(1,value/32768.));
        }
        inputBuffer.clear();inputBuffer.put(input);inputBuffer.rewind();
        try(OrtSession.Result result=session.run(feeds)){
            float p=((float[][])result.get("output").get().getValue())[0][0];
            float[][][] state=(float[][][])result.get("stateN").get().getValue();
            stateBuffer.clear();stateBuffer.put(state[0][0]);stateBuffer.put(state[1][0]);stateBuffer.rewind();
            if(!Float.isFinite(p)||p<0||p>1)throw new IOException("Invalid neural probability");
            System.arraycopy(input,512,input,0,64);
            return p;
        }
    }
    private static void check(StudioWav.Cancel cancel)throws InterruptedIOException{
        if(cancel.cancelled())throw new InterruptedIOException("Отменено");
    }
    float[] analyze(short[] pcm,StudioWav.Cancel cancel)throws IOException,OrtException{
        if(pcm.length<=0||pcm.length>StudioWav.LIMIT)throw new IOException("Invalid audio duration");
        check(cancel);Arrays.fill(input,0);
        inputBuffer.clear();inputBuffer.put(input);inputBuffer.rewind();
        stateBuffer.clear();for(int i=0;i<256;i++)stateBuffer.put(0f);stateBuffer.rewind();
        float[] p=new float[(pcm.length+WINDOW-1)/WINDOW];
        // Direct buffers are shared with the tensors. One set per analysis,
        // not three native tensor allocations for every 32 ms window.
        try(OnnxTensor x=OnnxTensor.createTensor(env,inputBuffer,new long[]{1,576});
            OnnxTensor st=OnnxTensor.createTensor(env,stateBuffer,new long[]{2,1,128});
            OnnxTensor sr=OnnxTensor.createTensor(env,LongBuffer.wrap(new long[]{16000}),new long[0])){
            Map<String,OnnxTensor> feeds=new HashMap<>();
            feeds.put("input",x);feeds.put("state",st);feeds.put("sr",sr);
            for(int i=0;i<p.length;i++){check(cancel);p[i]=probability(pcm,i*WINDOW,feeds);}
        }
        check(cancel);return p;
    }
    static void suppressPauses(short[] pcm,float[] p,StudioWav.Cancel cancel)throws IOException{
        SpeechMask.apply(pcm,p,18,cancel);
    }
    static byte[] readModel(InputStream in)throws IOException{
        return readModel(in,()->false);
    }
    static byte[] readModel(InputStream in,StudioWav.Cancel cancel)throws IOException{
        byte[] model=new byte[2327524];
        int offset=0;
        while(offset<model.length){
            check(cancel);
            int n=in.read(model,offset,Math.min(65536,model.length-offset));
            if(n<=0)throw new IOException("Unexpected model size");
            offset+=n;
        }
        check(cancel);
        if(in.read()!=-1)throw new IOException("Unexpected model size");
        return model;
    }
    static void render(byte[] model,File raw,File wav,int samples,StudioWav.Cancel cancel)throws IOException,OrtException{
        render(model,raw,wav,samples,18,cancel);
    }
    static SpeechMask.Result render(byte[] model,File raw,File wav,int samples,int depthDb,StudioWav.Cancel cancel)throws IOException,OrtException{
        if(samples<=0||samples>StudioWav.LIMIT||raw.length()!=2L*samples)throw new IOException("Invalid recording");
        short[] pcm=new short[samples];
        try(DataInputStream d=new DataInputStream(new BufferedInputStream(new FileInputStream(raw)))){
            for(int i=0;i<samples;i++){if((i&4095)==0)check(cancel);pcm[i]=StudioWav.readSample(d);}
        }
        SpeechMask.Result stats;
        try(NeuralSpeech engine=new NeuralSpeech(model)){
            float[] p=engine.analyze(pcm,cancel);
            // No confident speech: leave the current result untouched rather than silently attenuating an entire clip.
            boolean speech=false;for(float v:p)speech|=v>=.5f;
            if(!speech)throw new IOException("Речь не обнаружена — результат сохранён без изменений");
            stats=SpeechMask.apply(pcm,p,depthDb,cancel);
        }
        try(DataOutputStream d=new DataOutputStream(new BufferedOutputStream(new FileOutputStream(wav)))){
            StudioWav.header(d,samples);
            for(int i=0;i<samples;i+=4096){check(cancel);StudioWav.writeSamples(d,pcm,i,Math.min(4096,samples-i));}
        }
        check(cancel);return stats;
    }
    @Override public void close()throws OrtException{session.close();}
}
