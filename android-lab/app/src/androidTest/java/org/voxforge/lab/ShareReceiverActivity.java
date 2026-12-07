package org.voxforge.lab;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Bundle;
import android.os.Process;
import android.widget.TextView;
import java.io.*;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;

/** Debug instrumentation APK only: receiver runs as the separate test package UID. */
public final class ShareReceiverActivity extends Activity {
    private static void require(boolean value,String text){if(!value)throw new AssertionError(text);}
    @Override public void onCreate(Bundle state){
        super.onCreate(state);
        TextView result=new TextView(this);result.setTextSize(18);result.setGravity(android.view.Gravity.CENTER);
        result.setText("Checking read-only WAV…");setContentView(result);
        new Thread(()->{
            String message;
            try{
                require(getPackageName().endsWith(".test"),"not the test package");
                require(Process.myUid()!=getPackageManager().getApplicationInfo("org.voxforge.lab",0).uid,"same UID");
                Intent intent=getIntent();
                require(Intent.ACTION_SEND.equals(intent.getAction())&&"audio/wav".equals(intent.getType()),"wrong intent");
                Uri uri=intent.getParcelableExtra(Intent.EXTRA_STREAM);
                require(uri!=null&&"org.voxforge.lab.share".equals(uri.getAuthority()),"wrong URI");
                require(checkUriPermission(uri,Process.myPid(),Process.myUid(),Intent.FLAG_GRANT_READ_URI_PERMISSION)==PackageManager.PERMISSION_GRANTED,"no read grant");
                require(checkUriPermission(uri,Process.myPid(),Process.myUid(),Intent.FLAG_GRANT_WRITE_URI_PERMISSION)==PackageManager.PERMISSION_DENIED,"write grant");
                long bytes;
                try(android.database.Cursor cursor=getContentResolver().query(uri,null,null,null,null)){
                    require(cursor!=null&&cursor.moveToFirst(),"missing metadata");
                    bytes=cursor.getLong(cursor.getColumnIndexOrThrow(android.provider.OpenableColumns.SIZE));
                    require(bytes>44&&bytes<=2880044,"size out of bounds");
                }
                try(DataInputStream in=new DataInputStream(getContentResolver().openInputStream(uri))){
                    byte[] header=new byte[44];in.readFully(header);
                    ByteBuffer b=ByteBuffer.wrap(header).order(ByteOrder.LITTLE_ENDIAN);
                    require(b.getInt(0)==0x46464952&&b.getInt(8)==0x45564157,"not RIFF WAV");
                    require(b.getShort(20)==1&&b.getShort(22)==1&&b.getInt(24)==48000&&b.getShort(34)==16,"unexpected PCM format");
                    require(b.getInt(40)==bytes-44&&b.getInt(4)==bytes-8,"size mismatch");
                    byte[] buffer=new byte[8192];long count=44;int n;boolean nonzero=false;
                    while((n=in.read(buffer))!=-1){count+=n;require(count<=bytes,"oversized data");for(int i=0;i<n;i++)nonzero|=buffer[i]!=0;}
                    require(count==bytes&&nonzero,"missing audio bytes");
                }
                try(android.os.ParcelFileDescriptor ignored=getContentResolver().openFileDescriptor(uri,"rw")){throw new AssertionError("writable share");}
                catch(SecurityException|FileNotFoundException expected){}
                Uri other=uri.buildUpon().path("/00000000000000000000000000000000.wav").build();
                require(checkUriPermission(other,Process.myPid(),Process.myUid(),Intent.FLAG_GRANT_READ_URI_PERMISSION)==PackageManager.PERMISSION_DENIED,"neighbor read grant");
                try(android.os.ParcelFileDescriptor ignored=getContentResolver().openFileDescriptor(other,"r")){throw new AssertionError("ungranted read");}
                catch(SecurityException expected){}
                message="SHARE_RECEIVER_PASS · "+bytes+" bytes";
            }catch(Throwable failure){message="SHARE_RECEIVER_FAIL · "+failure.getClass().getSimpleName()+": "+failure.getMessage();}
            final String report=message;
            android.util.Log.i("VoxShareQA",report);
            runOnUiThread(()->result.setText(report));
        },"VoxShareReceiverQA").start();
    }
}
