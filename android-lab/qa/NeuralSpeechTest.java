package org.voxforge.lab;
import java.io.*;
import java.nio.file.*;
import java.util.Arrays;
public final class NeuralSpeechTest {
    static void req(boolean ok,String msg){if(!ok)throw new AssertionError(msg);}
    public static void main(String[] args)throws Exception{
        byte[] model;
        try(InputStream in=new FileInputStream(args[0])){model=NeuralSpeech.readModel(in);}
        File dir=Files.createTempDirectory("vox-neural").toFile();
        File raw=new File(dir,"input.pcm"),wav=new File(dir,"result.wav");
        try{
            int n;
            try(InputStream in=new FileInputStream(args[1])){n=WavImport.convert(in,raw,()->false);}
            short[] pcm=new short[n+96000];
            try(DataInputStream d=new DataInputStream(new BufferedInputStream(new FileInputStream(raw)))){
                for(int i=0;i<n;i++)pcm[48000+i]=StudioWav.readSample(d);
            }
            try{NeuralSpeech.readModel(new ByteArrayInputStream(model),()->true);throw new AssertionError("cancelled model read");}catch(InterruptedIOException expected){}
            try{NeuralSpeech.readModel(new ByteArrayInputStream(new byte[8]));throw new AssertionError("short model accepted");}catch(IOException expected){}
            try(NeuralSpeech net=new NeuralSpeech(model)){
                long start=System.nanoTime();float[] p=net.analyze(pcm,()->false);
                double ms=(System.nanoTime()-start)/1e6;
                float speech=0,silence=0;
                for(int i=0;i<p.length;i++){
                    if(i<15)silence=Math.max(silence,p[i]);
                    if(i>=32&&i*NeuralSpeech.WINDOW<48000+n)speech=Math.max(speech,p[i]);
                }
                req(speech>.5&&silence<.35,"speech/silence: "+speech+"/"+silence);
                req(Arrays.equals(p,net.analyze(pcm,()->false)),"reset not deterministic");
                try{net.analyze(pcm,()->true);throw new AssertionError("cancel accepted");}catch(InterruptedIOException expected){}
                Arrays.fill(pcm,0,48000,(short)1000);
                NeuralSpeech.suppressPauses(pcm,p,()->false);
                req(Math.abs(pcm[10000])<=130,"pause attenuation");
                System.out.printf(java.util.Locale.ROOT,"REAL SILERO JVM: speech=%.4f silence=%.4f audio=%.2fs inference=%.1fms%n",speech,silence,pcm.length/48000.,ms);
            }
            NeuralSpeech.render(model,raw,wav,n,()->false);
            req(wav.length()==44L+n*2,"render length");
            try{NeuralSpeech.render(model,raw,wav,n,()->true);throw new AssertionError("cancel accepted");}catch(InterruptedIOException expected){}
            System.out.println("Neural render, state reset, cancellation and WAV duration PASS");
        }finally{raw.delete();wav.delete();dir.delete();}
    }
}
