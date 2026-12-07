package org.voxforge.lab;
import java.io.*;
import java.nio.file.*;
import java.util.HashSet;
import java.util.Set;

/** Only app-private, explicitly named Studio temporary files. No recursive deletion. */
final class StudioCache {
    private static final Set<Path> ACTIVE=new HashSet<>();
    private static boolean sessionName(String name){return name.matches("vox-studio-[0-9]+");}
    private static boolean knownFile(String name){
        return name.equals("capture.pcm")||name.equals("original.wav")||
            name.equals("processed.wav")||name.equals("render.tmp")||name.equals("neural.tmp")||
            name.matches("take-[0-9]+\\.(pcm|wav)")||name.matches("vox-codec-[0-9]+\\.audio");
    }
    static synchronized File open(File cache)throws IOException {
        Path parent=cache.getCanonicalFile().toPath();
        try(DirectoryStream<Path> entries=Files.newDirectoryStream(parent,"vox-studio-*")){
            for(Path entry:entries){
                if(sessionName(entry.getFileName().toString())&&!ACTIVE.contains(entry))
                    clean(entry);
            }
        }
        Path path=Files.createTempDirectory(parent,"vox-studio-");
        ACTIVE.add(path);return path.toFile();
    }
    static synchronized void release(File directory){
        if(directory==null)return;
        Path path=directory.toPath().toAbsolutePath().normalize();
        if(!ACTIVE.remove(path))return;
        clean(path);
    }
    private static void clean(Path path){
        if(!sessionName(path.getFileName().toString())||
           !Files.isDirectory(path,LinkOption.NOFOLLOW_LINKS))return;
        try(DirectoryStream<Path> children=Files.newDirectoryStream(path)){
            for(Path child:children){
                if(knownFile(child.getFileName().toString())&&
                   Files.isRegularFile(child,LinkOption.NOFOLLOW_LINKS)){
                    try{Files.deleteIfExists(child);}catch(IOException ignored){}
                }
            }
        }catch(IOException ignored){}
        // Unknown files or symlinks are deliberately retained.
        try{Files.deleteIfExists(path);}catch(IOException ignored){}
    }
}
