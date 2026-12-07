package org.voxforge.lab;
import android.media.*;
import java.io.*;
import java.nio.*;
/** Local decoder with bounded source, PCM and processing time. No network or new permissions. */
final class AudioImport {
    static final long MAX_BYTES=16L*1024*1024;
    interface Progress{void update(String phase,long bytes);}
    static int convert(InputStream source,File raw,StudioWav.Cancel cancel)throws IOException{return convert(source,raw,cancel,(phase,bytes)->{});}
    static int convert(InputStream source,File raw,StudioWav.Cancel cancel,Progress progress)throws IOException{
        StudioTransfer.check(cancel);
        BufferedInputStream in=new BufferedInputStream(source);
        in.mark(12);byte[] magic=new byte[4];int got=0;
        while(got<4){StudioTransfer.check(cancel);int n=in.read(magic,got,4-got);if(n<0)break;if(n==0)throw new IOException("Источник не отвечает");got+=n;}
        in.reset();
        if(got==4&&magic[0]=='R'&&magic[1]=='I'&&magic[2]=='F'&&magic[3]=='F'){
            progress.update("wav",0);return WavImport.convert(in,raw,cancel);
        }
        progress.update("copy",0);
        File tmp=File.createTempFile("vox-codec-",".audio",raw.getParentFile());
        try{
            try(OutputStream out=new BufferedOutputStream(new FileOutputStream(tmp))){
                byte[] b=new byte[65536];long total=0,reported=0;int n;
                while(true){
                    StudioTransfer.check(cancel);
                    n=in.read(b);
                    if(n<0)break;
                    if(n==0)throw new IOException("Источник не отвечает");
                    StudioTransfer.check(cancel);
                    total+=n;if(total>MAX_BYTES)throw new IOException("Файл больше 16 МБ");
                    out.write(b,0,n);
                    if(total-reported>=524288){reported=total;progress.update("copy",total);}
                }
            }
            StudioTransfer.check(cancel);progress.update("decode",0);
            return decode(tmp,raw,cancel);
        }finally{tmp.delete();}
    }
    static int decode(File source,File raw,StudioWav.Cancel cancel)throws IOException{
        MediaExtractor extractor=new MediaExtractor();MediaCodec codec=null;
        try{
            if(cancel.cancelled())throw new InterruptedIOException("Импорт отменён");
            extractor.setDataSource(source.getAbsolutePath());
            int track=-1;MediaFormat format=null;String mime=null;
            for(int i=0;i<extractor.getTrackCount();i++){
                MediaFormat candidate=extractor.getTrackFormat(i);String type=candidate.getString(MediaFormat.KEY_MIME);
                if(type!=null&&type.startsWith("audio/")){track=i;format=candidate;mime=type;break;}
            }
            if(track<0||format==null)throw new IOException("Нет звуковой дорожки");
            if(format.containsKey(MediaFormat.KEY_DURATION)&&format.getLong(MediaFormat.KEY_DURATION)>30_100_000L)
                throw new IOException("Аудио длиннее 30 секунд");
            extractor.selectTrack(track);
            codec=MediaCodec.createDecoderByType(mime);
            format.setInteger(MediaFormat.KEY_PCM_ENCODING,AudioFormat.ENCODING_PCM_16BIT);
            codec.configure(format,null,null,0);codec.start();
            short[] mono=new short[StudioWav.LIMIT];int count=0,rate=0,channels=0;
            boolean inputEnd=false,outputEnd=false;
            MediaCodec.BufferInfo info=new MediaCodec.BufferInfo();
            long started=System.nanoTime(),last=started;
            while(!outputEnd){
                long now=System.nanoTime();
                if(cancel.cancelled())throw new InterruptedIOException("Импорт отменён");
                if(now-started>30_000_000_000L||now-last>5_000_000_000L)throw new IOException("Декодер не отвечает");
                if(!inputEnd){
                    int index=codec.dequeueInputBuffer(5000);
                    if(index>=0){
                        ByteBuffer b=codec.getInputBuffer(index);if(b==null)throw new IOException("Нет буфера декодера");b.clear();
                        int n=extractor.readSampleData(b,0);
                        if(n<0){codec.queueInputBuffer(index,0,0,0,MediaCodec.BUFFER_FLAG_END_OF_STREAM);inputEnd=true;}
                        else{
                            if((extractor.getSampleFlags()&MediaExtractor.SAMPLE_FLAG_ENCRYPTED)!=0)throw new IOException("Защищённое аудио не поддерживается");
                            codec.queueInputBuffer(index,0,n,extractor.getSampleTime(),0);extractor.advance();
                        }
                        last=System.nanoTime();
                    }
                }
                int index=codec.dequeueOutputBuffer(info,5000);
                if(index==MediaCodec.INFO_OUTPUT_FORMAT_CHANGED){
                    MediaFormat out=codec.getOutputFormat();
                    int newRate=out.getInteger(MediaFormat.KEY_SAMPLE_RATE),newChannels=out.getInteger(MediaFormat.KEY_CHANNEL_COUNT);
                    int encoding=out.containsKey(MediaFormat.KEY_PCM_ENCODING)?out.getInteger(MediaFormat.KEY_PCM_ENCODING):AudioFormat.ENCODING_PCM_16BIT;
                    if((newRate!=44100&&newRate!=48000)||(newChannels!=1&&newChannels!=2)||encoding!=AudioFormat.ENCODING_PCM_16BIT)
                        throw new IOException("Нужен декодированный PCM16, моно/стерео, 44,1/48 кГц");
                    if(count>0&&(rate!=newRate||channels!=newChannels))throw new IOException("Формат изменился внутри файла");
                    rate=newRate;channels=newChannels;last=System.nanoTime();
                }else if(index>=0){
                    try{
                        if(info.size>0&&(info.flags&MediaCodec.BUFFER_FLAG_CODEC_CONFIG)==0){
                            ByteBuffer b=codec.getOutputBuffer(index);
                            if(rate==0||channels==0||b==null||info.offset<0||info.size%(channels*2)!=0||info.offset>(long)b.capacity()-info.size)
                                throw new IOException("Некорректный PCM буфер");
                            b.clear();b.position(info.offset);b.limit(info.offset+info.size);b.order(ByteOrder.nativeOrder());
                            int n=info.size/(channels*2);
                            if(n>rate*30L-count)throw new IOException("Аудио длиннее 30 секунд");
                            for(int i=0;i<n;i++){
                                int a=b.getShort();mono[count++]=(short)(channels==1?a:Math.round((a+b.getShort())/2f));
                            }
                        }
                        outputEnd=(info.flags&MediaCodec.BUFFER_FLAG_END_OF_STREAM)!=0;
                        last=System.nanoTime();
                    }finally{codec.releaseOutputBuffer(index,false);}
                }
            }
            return WavImport.writeMono(mono,count,rate,raw,cancel);
        }catch(RuntimeException e){throw new IOException("Формат не поддерживается или повреждён: "+e.getMessage(),e);}
        finally{
            if(codec!=null){try{codec.stop();}catch(RuntimeException ignored){}try{codec.release();}catch(RuntimeException ignored){}}
            extractor.release();
        }
    }
}
