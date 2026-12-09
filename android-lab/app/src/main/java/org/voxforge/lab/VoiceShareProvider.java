package org.voxforge.lab;
import android.content.ContentProvider;
import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;
import java.io.*;
import java.util.UUID;

/** Read-only, per-file URI grants for explicit shares. No access to studio originals. */
public final class VoiceShareProvider extends ContentProvider {
    private static final long LIMIT=44L+StudioWav.LIMIT*2L, TTL=24*60*60*1000L;
    private static final int MAX_FILES=8;
    private static File folder(Context c){return new File(c.getCacheDir(),"voice-shares");}
    private static String authority(Context c){return c.getPackageName()+".share";}
    private static boolean expired(File file,long now){long modified=file.lastModified();return modified<=0||modified>now||now-modified>TTL;}
    private static Uri uriFor(Context c,String name){return new Uri.Builder().scheme("content").authority(authority(c)).appendPath(name).build();}
    private static File resolve(Context c,Uri uri)throws FileNotFoundException{
        if(uri==null||!"content".equals(uri.getScheme())||!authority(c).equals(uri.getAuthority())||
           uri.getPathSegments().size()!=1||uri.getQuery()!=null||uri.getFragment()!=null)
            throw new FileNotFoundException("Invalid share URI");
        String name=uri.getLastPathSegment();
        if(name==null||!name.matches("[a-f0-9]{32}\\.wav"))throw new FileNotFoundException("Invalid share name");
        File file=new File(folder(c),name);
        try{
            File canonical=file.getCanonicalFile();
            File expected=new File(folder(c).getCanonicalFile(),name);
            if(!canonical.equals(expected)||!file.isFile()||
                file.length()<44||file.length()>LIMIT||expired(file,System.currentTimeMillis()))
                throw new FileNotFoundException("Share expired or unavailable");
        }catch(IOException ex){throw new FileNotFoundException("Share unavailable");}
        return file;
    }
    static synchronized Uri snapshot(Context c,File source)throws IOException{return snapshot(c,source,()->false);}
    static synchronized Uri snapshot(Context c,File source,StudioWav.Cancel cancel)throws IOException{
        StudioTransfer.check(cancel);
        File dir=folder(c);
        if(!dir.isDirectory()&&!dir.mkdirs())throw new IOException("Cache unavailable");
        File[] files=dir.listFiles();
        if(files==null)throw new IOException("Cache unavailable");
        long now=System.currentTimeMillis();
        int retained=0;
        for(File file:files){
            if(!file.getName().matches("[a-f0-9]{32}\\.(wav|tmp)"))continue;
            if(expired(file,now))remove(c,file);
            if(file.exists())retained++;
        }
        if(retained>=MAX_FILES)throw new IOException("Достигнут лимит временных отправок. Сохраните WAV вместо отправки.");
        long size=source.length();
        if(!source.isFile()||size<44||size>LIMIT)throw new IOException("Invalid WAV size");
        String id=UUID.randomUUID().toString().replace("-","");
        File temp=new File(dir,id+".tmp"),target=new File(dir,id+".wav");
        try{
            if(!temp.createNewFile())throw new IOException("Cache collision");
            try(InputStream in=new FileInputStream(source);OutputStream out=new FileOutputStream(temp)){
                StudioTransfer.copyExact(in,out,size,cancel);
            }
            StudioTransfer.check(cancel);
            if(!temp.renameTo(target))throw new IOException("WAV snapshot failed");
            return uriFor(c,target.getName());
        }finally{temp.delete();}
    }
    private static boolean remove(Context c,File file){
        if(!file.getName().matches("[a-f0-9]{32}\\.(wav|tmp)")||
           !java.nio.file.Files.isRegularFile(file.toPath(),java.nio.file.LinkOption.NOFOLLOW_LINKS))return false;
        if(file.getName().endsWith(".wav"))
            c.revokeUriPermission(uriFor(c,file.getName()),android.content.Intent.FLAG_GRANT_READ_URI_PERMISSION);
        return file.delete();
    }
    static synchronized int purge(Context c)throws IOException{
        File dir=folder(c);
        if(!dir.exists())return 0;
        File[] files=dir.listFiles();if(files==null)throw new IOException("Cache unavailable");
        int removed=0;boolean failed=false;
        for(File file:files){
            if(!file.getName().matches("[a-f0-9]{32}\\.(wav|tmp)"))continue;
            if(remove(c,file))removed++;else failed=true;
        }
        if(failed)throw new IOException("Incomplete share cleanup");
        return removed;
    }
    static synchronized void discard(Context c,Uri uri){
        try{remove(c,resolve(c,uri));}catch(FileNotFoundException ignored){}
    }
    @Override public boolean onCreate(){return true;}
    @Override public String getType(Uri uri){try{resolve(getContext(),uri);return "audio/wav";}catch(FileNotFoundException ex){return null;}}
    @Override public ParcelFileDescriptor openFile(Uri uri,String mode)throws FileNotFoundException{
        if(!"r".equals(mode))throw new FileNotFoundException("Read only");
        return ParcelFileDescriptor.open(resolve(getContext(),uri),ParcelFileDescriptor.MODE_READ_ONLY);
    }
    @Override public Cursor query(Uri uri,String[] projection,String selection,String[] args,String sort){
        File file;try{file=resolve(getContext(),uri);}catch(FileNotFoundException ex){return null;}
        String[] columns=projection==null?new String[]{OpenableColumns.DISPLAY_NAME,OpenableColumns.SIZE}:projection;
        MatrixCursor cursor=new MatrixCursor(columns,1);
        Object[] values=new Object[columns.length];
        for(int i=0;i<columns.length;i++){
            if(OpenableColumns.DISPLAY_NAME.equals(columns[i]))values[i]="VoxForge.wav";
            else if(OpenableColumns.SIZE.equals(columns[i]))values[i]=file.length();
        }
        cursor.addRow(values);return cursor;
    }
    @Override public Uri insert(Uri uri,ContentValues values){throw new UnsupportedOperationException("Read only");}
    @Override public int update(Uri uri,ContentValues values,String selection,String[] args){throw new UnsupportedOperationException("Read only");}
    @Override public int delete(Uri uri,String selection,String[] args){throw new UnsupportedOperationException("Read only");}
}
