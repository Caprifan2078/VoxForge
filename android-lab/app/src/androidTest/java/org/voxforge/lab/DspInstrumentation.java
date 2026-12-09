package org.voxforge.lab;
import android.app.Activity;
import android.app.Instrumentation;
import android.os.Bundle;
import java.io.*;
import java.util.Arrays;

/** On-device JNI/PCM/WAV smoke test; no actual microphone or output is used. */
public final class DspInstrumentation extends Instrumentation {
    @Override public void onCreate(Bundle args){super.onCreate(args);start();}
    static void req(boolean ok,String msg){if(!ok)throw new AssertionError(msg);}
    static double doubleSquare(double x){return x*x;}
    @Override public void onStart(){
        Bundle result=new Bundle();
        File dir=null;
        try{
            short[] in=new short[480],out=new short[480];
            for(int i=0;i<in.length;i++)in[i]=(short)(i*133-31920);
            long h=MainActivity.create(0);req(h!=0,"dry JNI create");
            try{req(MainActivity.delay(h)==0,"dry delay");req(MainActivity.process(h,in,out,0,0,0),"dry JNI process");req(Arrays.equals(in,out),"dry PCM exact");}
            finally{MainActivity.destroy(h);}
            for(int mode=1;mode<=11;mode++){
                h=MainActivity.create(mode);req(h!=0,"mode create "+mode);
                double energy=0, re=0,im=0, baseRe=0,baseIm=0;
                try{
                    int delay=MainActivity.delay(h);req(delay>=0&&delay<=48000,"delay");req(delay==VoiceCatalog.engineDelayMs(mode)*48,"displayed latency matches JNI");
                    for(int b=0;b<300;b++){
                        for(int i=0;i<480;i++)in[i]=(short)Math.round(7000*Math.sin(2*Math.PI*220*(b*480+i)/48000.));
                        req(MainActivity.process(h,in,out,7,0,1),"JNI process mode "+mode);
                        if(b>=200)for(int i=0;i<480;i++){
                            int j=b*480+i;double s=out[i],a=2*Math.PI*220*Math.pow(2,7./12)*j/48000.,c=2*Math.PI*220*j/48000.;
                            req(Math.abs(s)<=32114,"clipping");
                            energy+=s*s;re+=s*Math.cos(a);im+=s*Math.sin(a);baseRe+=s*Math.cos(c);baseIm+=s*Math.sin(c);
                        }
                    }
                    req(energy>1,"silent mode "+mode);
                    if(mode==2||mode==4||mode==6||mode==8||mode==10)req(re*re+im*im>10*(baseRe*baseRe+baseIm*baseIm),"target pitch");
                }finally{MainActivity.destroy(h);}
            }
            for(VoiceCatalog.Voice v:VoiceCatalog.ALL){
                android.media.MediaMetadataRetriever mm=new android.media.MediaMetadataRetriever();
                try(android.content.res.AssetFileDescriptor fd=getTargetContext().getAssets().openFd("voices/"+v.id+".wav")){
                    mm.setDataSource(fd.getFileDescriptor(),fd.getStartOffset(),fd.getLength());
                    req(Long.parseLong(mm.extractMetadata(android.media.MediaMetadataRetriever.METADATA_KEY_DURATION))>1000,"preview duration "+v.id);
                }finally{mm.release();}
            }
            dir=java.nio.file.Files.createTempDirectory(getTargetContext().getCacheDir().toPath(),"instrument-").toFile();
            File raw=new File(dir,"raw"),wav=new File(dir,"result.wav");
            for(String fixture:new String[]{"tone.mp3","tone.m4a"}){
                int decoded;
                try(InputStream source=getContext().getAssets().open(fixture)){decoded=AudioImport.convert(source,raw,()->false);}
                req(Math.abs(decoded-144000)<6000,"decoded duration "+fixture+": "+decoded);
                req(raw.length()==2L*decoded,"decoded length");
                double energy=0,re=0,im=0;
                try(DataInputStream d=new DataInputStream(new BufferedInputStream(new FileInputStream(raw)))){
                    for(int i=0;i<decoded;i++){
                        short x=StudioWav.readSample(d);
                        if(i>=4800&&i<decoded-4800){energy+=doubleSquare(x);double a=2*Math.PI*1000*i/48000.;re+=x*Math.cos(a);im+=x*Math.sin(a);}
                    }
                }
                req(energy>1e8&&(re*re+im*im)/(energy*(decoded-9600))>.35,"decoded 1kHz tone "+fixture);
                result.putString(fixture,"decoded "+decoded+" samples");
            }
            int count=48123;
            try(DataOutputStream d=new DataOutputStream(new BufferedOutputStream(new FileOutputStream(raw)))){
                for(int i=0;i<count;i++)StudioWav.le16(d,i%20000-10000);
            }
            h=MainActivity.create(0);req(h!=0,"render JNI create");
            try{
                final long engine=h;
                StudioWav.render(raw,wav,count,MainActivity.delay(h),(a,b)->{
                    if(!MainActivity.process(engine,a,b,0,0,0))throw new IOException("JNI render");
                },()->false);
            }finally{MainActivity.destroy(h);}
            req(wav.length()==44L+count*2,"WAV exact length");
            android.content.Context ctx=getTargetContext();
            android.net.Uri uri=VoiceShareProvider.snapshot(ctx,wav);
            try{
                req("audio/wav".equals(ctx.getContentResolver().getType(uri)),"share MIME");
                try(android.database.Cursor cursor=ctx.getContentResolver().query(uri,null,null,null,null)){
                    req(cursor!=null&&cursor.moveToFirst()&&cursor.getLong(1)==wav.length(),"share metadata");
                }
                try(InputStream shared=ctx.getContentResolver().openInputStream(uri);
                    InputStream original=new FileInputStream(wav)){
                    req(shared!=null,"share open");int value;
                    while((value=original.read())!=-1)req(shared.read()==value,"share bytes");
                    req(shared.read()==-1,"share EOF");
                }
                try{ctx.getContentResolver().openFileDescriptor(uri,"rw").close();throw new AssertionError("share writable");}
                catch(FileNotFoundException expected){}
                android.net.Uri bad=uri.buildUpon().path("/../original.wav").build();
                try{ctx.getContentResolver().openFileDescriptor(bad,"r").close();throw new AssertionError("share traversal");}
                catch(FileNotFoundException expected){}
            }finally{VoiceShareProvider.discard(ctx,uri);}
            result.putString("share","read-only WAV snapshot and traversal guard PASS");
            java.util.ArrayList<android.net.Uri> shares=new java.util.ArrayList<>();
            for(int j=0;j<8;j++)shares.add(VoiceShareProvider.snapshot(ctx,wav));
            try{VoiceShareProvider.snapshot(ctx,wav);throw new AssertionError("share cache limit");}
            catch(IOException expected){}
            req(VoiceShareProvider.purge(ctx)==8,"share purge count");
            for(android.net.Uri removed:shares){
                try{ctx.getContentResolver().openFileDescriptor(removed,"r").close();throw new AssertionError("share survived purge");}
                catch(FileNotFoundException expected){}
            }
            req(wav.isFile()&&wav.length()==44L+count*2,"purge removed original");
            try{VoiceShareProvider.snapshot(ctx,wav,()->true);throw new AssertionError("cancelled share accepted");}
            catch(InterruptedIOException expected){}
            req(VoiceShareProvider.purge(ctx)==0,"cancel left share file");
            result.putString("share_cleanup","8-file cap, cleanup, source preservation, cancelled snapshot PASS");
            try(DataInputStream d=new DataInputStream(new BufferedInputStream(new FileInputStream(wav)))){
                req(d.readInt()==0x52494646,"RIFF signature");d.skipBytes(40);
                for(int i=0;i<count;i++)req(StudioWav.readSample(d)==(short)(i%20000-10000),"PCM exact");
            }
            runOnMainSync(()->{
                VoicePicker picker=new VoicePicker(ctx,ignored->{});
                int initial=picker.paintCount();req(initial==VoiceCatalog.ALL.length,"initial catalog paint");
                picker.select(2);req(picker.paintCount()==initial+2,"only two changed voice cards");
                picker.select(2);req(picker.paintCount()==initial+2,"repeat selection no repaint");
                picker.setEnabled(false);req(picker.paintCount()==initial+2+VoiceCatalog.ALL.length,"disabled catalog refresh");
                picker.setEnabled(false);req(picker.paintCount()==initial+2+VoiceCatalog.ALL.length,"repeat disable no repaint");
            });
            result.putString("catalog_perf","46 initial cards, 2 changed, 0 unchanged PASS");
            byte[] model;
            try(InputStream source=getTargetContext().getAssets().open("models/silero_vad.onnx")){model=NeuralSpeech.readModel(source);}
            int nSpeech;
            try(InputStream source=getTargetContext().getAssets().open("voices/original.wav")){nSpeech=WavImport.convert(source,raw,()->false);}
            short[] padded=new short[nSpeech+96000];
            try(DataInputStream d=new DataInputStream(new BufferedInputStream(new FileInputStream(raw)))){
                for(int i=0;i<nSpeech;i++)padded[48000+i]=StudioWav.readSample(d);
            }
            try(NeuralSpeech engine=new NeuralSpeech(model)){
                long started=System.nanoTime();float[] probabilities=engine.analyze(padded,()->false);
                float max=0,quiet=0;
                for(int i=0;i<probabilities.length;i++){max=Math.max(max,probabilities[i]);if(i<15)quiet=Math.max(quiet,probabilities[i]);}
                req(max>.5f&&quiet<.35f,"neural speech/silence discrimination: "+max+"/"+quiet);
                float[] repeated=engine.analyze(padded,()->false);
                req(Arrays.equals(probabilities,repeated),"neural state reset");
                result.putString("neural","Silero real inference: speech "+max+", silence "+quiet+", two passes ms "+(System.nanoTime()-started)/1000000);
                try{engine.analyze(padded,()->true);throw new AssertionError("neural cancellation");}catch(InterruptedIOException expected){}
                Arrays.fill(padded,0,48000,(short)1000);
                NeuralSpeech.suppressPauses(padded,probabilities,()->false);
                req(Math.abs(padded[10000])<=130,"pause attenuation");
            }
            NeuralSpeech.render(model,raw,wav,nSpeech,()->false);
            req(wav.length()==44L+nSpeech*2,"neural render duration");
            result.putString("stream","\nVOXLAB_ANDROID_JNI_PASS: 3300 frames; twelve modes; all previews decoded; aligned WAV export\n"+result.getString("neural")+"\n");
            finish(Activity.RESULT_OK,result);
        }catch(Throwable e){
            result.putString("stream","\nVOXLAB_ANDROID_JNI_FAIL: "+e+"\n");
            finish(Activity.RESULT_CANCELED,result);
        }finally{if(dir!=null){File[] files=dir.listFiles();if(files!=null)for(File f:files)f.delete();dir.delete();}}
    }
}
