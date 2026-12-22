package com.freetv.backup;
import android.app.Activity;
import android.graphics.*;
import android.util.LruCache;
import android.view.View;
import android.widget.*;
import java.io.*;
import java.net.*;
import java.util.*;
import java.util.concurrent.*;
final class ChannelLogos {
    private final ExecutorService pool=new ThreadPoolExecutor(2,2,0L,TimeUnit.MILLISECONDS,new ArrayBlockingQueue<>(50),new ThreadPoolExecutor.DiscardPolicy());
    private final LruCache<String,Bitmap> cache=new LruCache<String,Bitmap>(4*1024*1024){protected int sizeOf(String k,Bitmap b){return b.getByteCount();}};
    private final Set<String> missing=Collections.synchronizedSet(new HashSet<>());
    private volatile boolean closed;
    void load(Activity activity,String url,ImageView image,TextView backup){
        image.setTag(url);if(closed||url==null||!url.startsWith("https://")||missing.contains(url))return;
        Bitmap cached=cache.get(url);if(cached!=null){image.setImageBitmap(cached);backup.setVisibility(View.GONE);return;}
        pool.execute(()->{HttpURLConnection c=null;try{
            c=(HttpURLConnection)new URL(url).openConnection();c.setConnectTimeout(4500);c.setReadTimeout(4500);
            if(c.getResponseCode()!=200)throw new IOException();ByteArrayOutputStream bytes=new ByteArrayOutputStream();
            try(InputStream in=c.getInputStream()){byte[] b=new byte[8192];int n;while((n=in.read(b))!=-1){if(bytes.size()+n>1048576)throw new IOException();bytes.write(b,0,n);}}
            byte[] b=bytes.toByteArray();BitmapFactory.Options o=new BitmapFactory.Options();o.inJustDecodeBounds=true;BitmapFactory.decodeByteArray(b,0,b.length,o);o.inSampleSize=1;while(Math.max(o.outWidth,o.outHeight)/o.inSampleSize>256)o.inSampleSize*=2;o.inJustDecodeBounds=false;Bitmap result=BitmapFactory.decodeByteArray(b,0,b.length,o);if(result==null)throw new IOException();cache.put(url,result);
            activity.runOnUiThread(()->{if(!closed&&url.equals(image.getTag())){image.setImageBitmap(result);backup.setVisibility(View.GONE);}});
        }catch(Exception e){missing.add(url);}finally{if(c!=null)c.disconnect();}});
    }
    void close(){closed=true;pool.shutdownNow();}
}
