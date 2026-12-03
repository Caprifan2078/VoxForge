package org.voxforge.lab;

import ai.onnxruntime.*;
import java.io.*;
import java.nio.LongBuffer;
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
    private float[][][] state=new float[2][1][128];
    private final float[][] input=new float[1][576];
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
    private float probability(short[] pcm,int offset)throws OrtException,IOException{
        for(int i=0;i<512;i++){
            int center=offset+3*i;double value=0;
            for(int j=0;j<FIR.length;j++){
                int at=center+j-31;if(at>=0&&at<pcm.length)value+=pcm[at]*FIR[j];
            }
            input[0][64+i]=(float)Math.max(-1,Math.min(1,value/32768.));
        }
        try(OnnxTensor x=OnnxTensor.createTensor(env,input);
            OnnxTensor st=OnnxTensor.createTensor(env,state);
            OnnxTensor sr=OnnxTensor.createTensor(env,LongBuffer.wrap(new long[]{16000}),new long[0])){
            Map<String,OnnxTensor> feeds=new HashMap<>();
            feeds.put("input",x);feeds.put("state",st);feeds.put("sr",sr);
            try(OrtSession.Result result=session.run(feeds)){
                float p=((float[][])result.get("output").get().getValue())[0][0];
                state=(float[][][])result.get("stateN").get().getValue();
                if(!Float.isFinite(p)||p<0||p>1)throw new IOException("Invalid neural probability");
                System.arraycopy(input[0],512,input[0],0,64);
                return p;
            }
        }
    }
    private static void check(StudioWav.Cancel cancel)throws InterruptedIOException{
        if(cancel.cancelled())throw new InterruptedIOException("Отменено");
    }
    float[] analyze(short[] pcm,StudioWav.Cancel cancel)throws IOException,OrtException{
        if(pcm.length<=0||pcm.length>StudioWav.LIMIT)throw new IOException("Invalid audio duration");
        state=new float[2][1][128];Arrays.fill(input[0],0);
        float[] p=new float[(pcm.length+WINDOW-1)/WINDOW];
        for(int i=0;i<p.length;i++){check(cancel);p[i]=probability(pcm,i*WINDOW);}
        check(cancel);return p;
    }
    // Keep 224 ms before/after detected speech. Use a gentle -18 dB floor and
    // ramp transitions instead of chopping words or deleting timing.
    static void suppressPauses(short[] pcm,float[] p,StudioWav.Cancel cancel)throws IOException{
        if(p.length!=(pcm.length+WINDOW-1)/WINDOW)throw new IOException("Invalid speech mask");
        boolean[] keep=new boolean[p.length];
        for(int i=0;i<p.length;i++){
            if(!Float.isFinite(p[i]))throw new IOException("Invalid speech probability");
            if(p[i]>=.35f)Arrays.fill(keep,Math.max(0,i-7),Math.min(keep.length,i+8),true);
        }
        float gain=keep[0]?1f:.126f;
        for(int i=0;i<pcm.length;i++){
            if((i&4095)==0)check(cancel);
            float target=keep[i/WINDOW]?1f:.126f;
            gain+=Math.max(-.001f,Math.min(.001f,target-gain));
            pcm[i]=(short)Math.round(pcm[i]*gain);
        }
        check(cancel);
    }
    static byte[] readModel(InputStream in)throws IOException{
        ByteArrayOutputStream bytes=new ByteArrayOutputStream();
        byte[] block=new byte[8192];int n;
        while((n=in.read(block))!=-1){if(n==0)continue;if(bytes.size()+n>4*1024*1024)throw new IOException("Model too large");bytes.write(block,0,n);}
        if(bytes.size()!=2327524)throw new IOException("Unexpected model size");
        return bytes.toByteArray();
    }
    static void render(byte[] model,File raw,File wav,int samples,StudioWav.Cancel cancel)throws IOException,OrtException{
        if(samples<=0||samples>StudioWav.LIMIT||raw.length()!=2L*samples)throw new IOException("Invalid recording");
        short[] pcm=new short[samples];
        try(DataInputStream d=new DataInputStream(new BufferedInputStream(new FileInputStream(raw)))){
            for(int i=0;i<samples;i++){if((i&4095)==0)check(cancel);pcm[i]=StudioWav.readSample(d);}
        }
        try(NeuralSpeech engine=new NeuralSpeech(model)){
            float[] p=engine.analyze(pcm,cancel);
            // No confident speech: leave the current result untouched rather than silently attenuating an entire clip.
            boolean speech=false;for(float v:p)speech|=v>=.5f;
            if(!speech)throw new IOException("Речь не обнаружена — результат сохранён без изменений");
            suppressPauses(pcm,p,cancel);
        }
        try(DataOutputStream d=new DataOutputStream(new BufferedOutputStream(new FileOutputStream(wav)))){
            StudioWav.header(d,samples);
            for(int i=0;i<samples;i+=4096){check(cancel);StudioWav.writeSamples(d,pcm,i,Math.min(4096,samples-i));}
        }
        check(cancel);
    }
    @Override public void close()throws OrtException{session.close();}
}
