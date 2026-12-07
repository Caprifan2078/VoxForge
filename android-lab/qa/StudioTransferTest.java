package org.voxforge.lab;
import java.io.*;
import java.nio.file.*;
import java.util.Arrays;
import java.util.concurrent.atomic.AtomicInteger;
public final class StudioTransferTest {
    static void req(boolean x,String msg){if(!x)throw new AssertionError(msg);}
    interface Action{void run()throws IOException;}
    static void fails(Action a,Class<? extends IOException> type)throws IOException{
        try{a.run();throw new AssertionError("expected "+type.getName());}
        catch(IOException e){req(type.isInstance(e),"unexpected "+e);}
    }
    public static void main(String[] args)throws Exception{
        byte[] bytes=new byte[20001];new java.util.Random(42).nextBytes(bytes);
        ByteArrayOutputStream out=new ByteArrayOutputStream();
        StudioTransfer.copyExact(new ByteArrayInputStream(bytes),out,bytes.length,()->false);
        req(Arrays.equals(bytes,out.toByteArray()),"exact bytes");
        out.reset();
        fails(()->StudioTransfer.copyExact(new ByteArrayInputStream(bytes),out,bytes.length,()->true),InterruptedIOException.class);
        req(out.size()==0,"pre-cancel output");
        AtomicInteger checks=new AtomicInteger();
        fails(()->StudioTransfer.copyExact(new ByteArrayInputStream(bytes),out,bytes.length,()->checks.incrementAndGet()>=4),InterruptedIOException.class);
        req(out.size()==8192,"cancel after one block");
        out.reset();
        fails(()->StudioTransfer.copyExact(new ByteArrayInputStream(bytes),out,bytes.length+1,()->false),EOFException.class);
        fails(()->StudioTransfer.copyExact(new ByteArrayInputStream(bytes),out,bytes.length-1,()->false),IOException.class);
        fails(()->StudioTransfer.copyExact(new ByteArrayInputStream(bytes),out,StudioTransfer.MAX_BYTES+1,()->false),IOException.class);
        OutputStream failing=new OutputStream(){public void write(int v)throws IOException{throw new IOException("disk full");}};
        fails(()->StudioTransfer.copyExact(new ByteArrayInputStream(bytes),failing,bytes.length,()->false),IOException.class);
        Path root=Files.createTempDirectory("vox-cache-test-");
        try{
            Path orphan=Files.createDirectory(root.resolve("vox-studio-123"));
            Files.write(orphan.resolve("processed.wav"),bytes);
            Files.write(orphan.resolve("vox-codec-123.audio"),bytes);
            Path unknown=Files.createDirectory(root.resolve("vox-studio-456"));
            Files.write(unknown.resolve("user-keep.txt"),bytes);
            Path other=Files.write(root.resolve("keep.wav"),bytes);
            File a=StudioCache.open(root.toFile());
            req(!Files.exists(orphan)&&Files.exists(unknown)&&Files.exists(other),"orphan isolation");
            Files.write(a.toPath().resolve("take-42.pcm"),bytes);
            File b=StudioCache.open(root.toFile());
            req(Files.exists(a.toPath().resolve("take-42.pcm")),"active session protected");
            StudioCache.release(a);StudioCache.release(b);
            req(!a.exists()&&!b.exists(),"active release");
            Files.delete(unknown.resolve("user-keep.txt"));Files.delete(unknown);Files.delete(other);
        }finally{Files.delete(root);}
        System.out.println("STUDIO_TRANSFER_PASS: exact copy, cancellation, short/long/oversized input, disk failure, orphan and active cache isolation");
    }
}
