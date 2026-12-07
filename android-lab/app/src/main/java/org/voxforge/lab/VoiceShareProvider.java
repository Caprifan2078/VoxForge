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
                file.length()<44||file.length()>LIMIT||System.currentTimeMillis()-file.lastModified()>TTL)
                throw new FileNotFoundException("Share expired or unavailable");
        }catch(IOException ex){throw new FileNotFoundException("Share unavailable");}
        return file;
    }
    static synchronized Uri snapshot(Context c,File source)throws IOException{
        File dir=folder(c);
        if(!dir.isDirectory()&&!dir.mkdirs())throw new IOException("Cache unavailable");
        File[] files=dir.listFiles();
        if(files==null)throw new IOException("Cache unavailable");
        long now=System.currentTimeMillis();
        int retained=0;
        for(File file:files){
            if(!file.getName().matches("[a-f0-9]{32}\\.(wav|tmp)"))continue;
            if(now-file.lastModified()>TTL)file.delete();
            if(file.exists())retained++;
        }
        if(retained>=MAX_FILES)throw new IOException("Достигнут лимит временных отправок. Сохраните WAV вместо отправки.");
        long size=source.length();
        if(!source.isFile()||size<44||size>LIMIT)throw new IOException("Invalid WAV size");
        String id=UUID.randomUUID().toString().replace("-","");
        File temp=new File(dir,id+".tmp"),target=new File(dir,id+".wav");
        try{
            if(!temp.createNewFile())throw new IOException("Cache collision");
            long count=0;
            try(InputStream in=new FileInputStream(source);OutputStream out=new FileOutputStream(temp)){
                byte[] buffer=new byte[8192];int n;
                while((n=in.read(buffer))!=-1){count+=n;if(count>size)throw new IOException("WAV changed");out.write(buffer,0,n);}
            }
            if(count!=size||!temp.renameTo(target))throw new IOException("WAV snapshot failed");
            return new Uri.Builder().scheme("content").authority(authority(c)).appendPath(target.getName()).build();
        }finally{temp.delete();}
    }
    static void discard(Context c,Uri uri){try{resolve(c,uri).delete();}catch(FileNotFoundException ignored){}}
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
