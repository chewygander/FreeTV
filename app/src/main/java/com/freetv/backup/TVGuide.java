package com.freetv.backup;
import android.app.Activity;
import java.io.*;
import java.net.*;
import java.util.*;
import java.util.concurrent.*;

final class TVGuide {
    private final ExecutorService worker=Executors.newSingleThreadExecutor();
    private final Map<String,List<Guide.Index>> indexes=new HashMap<>();
    private final Map<String,Long> attempted=new HashMap<>();
    private volatile boolean closed;
    private static final long AGE=6*Guide.HOUR;
    private static String region(PlaylistParser.Channel c){String r=Guide.countryOf(c);return r.isEmpty()?Guide.region(c.name):r;}
    Guide.Schedule schedule(PlaylistParser.Channel c){
        List<Guide.Index> guides=indexes.get(region(c));if(guides==null)return null;
        for(Guide.Index i:guides){Guide.Station st=i.exactFor(c);if(st!=null&&!st.programmes.isEmpty())return new Guide.Schedule(st.programmes,st.logo,i.name);}
        for(Guide.Index i:guides){Guide.Station st=i.find(c);if(st!=null&&!st.programmes.isEmpty())return new Guide.Schedule(st.programmes,st.logo,i.name);}
        return null;
    }
    void ensure(Activity activity,PlaylistParser.Channel c,Runnable update){
        String r=region(c);if(closed||r.isEmpty()||!r.matches("[a-z]{2}"))return;
        long now=System.currentTimeMillis();Long last=attempted.get(r);if(last!=null&&now-last<AGE)return;attempted.put(r,now);
        worker.execute(()->{
            List<Guide.Index> list=new ArrayList<>();
            if("uk".equals(r))read(activity,list,"freeview","https://raw.githubusercontent.com/dp247/Freeview-EPG/master/epg.xml","Freeview UK",r);
            if("us".equals(r))read(activity,list,"kanya-us","https://epg.kanya.io/us/guide.xml.gz","Kanya US",r);
            String code="uk".equals(r)?"GB":r.toUpperCase(Locale.ROOT);
            read(activity,list,"epg-"+code,"https://epg.pw/xmltv/epg_"+code+".xml.gz","EPG.PW "+code,r);
            if(!closed)activity.runOnUiThread(()->{if(!closed){indexes.put(r,list);if(list.isEmpty())attempted.put(r,System.currentTimeMillis()-AGE+15*60000L);update.run();}});
        });
    }
    private void read(Activity activity,List<Guide.Index> list,String name,String url,String source,String region){
        if(closed)return;
        File dir=new File(activity.getFilesDir(),"guide");dir.mkdirs();File file=new File(dir,name+".xml"),tmp=new File(dir,name+".tmp");
        if(!file.isFile()||System.currentTimeMillis()-file.lastModified()>AGE){
            HttpURLConnection conn=null;
            try{conn=(HttpURLConnection)new URL(url).openConnection();conn.setConnectTimeout(10000);conn.setReadTimeout(18000);conn.setRequestProperty("User-Agent","freeTV/1.1 Android");
                if(conn.getResponseCode()!=200)throw new IOException();try(InputStream in=conn.getInputStream();OutputStream out=new FileOutputStream(tmp)){byte[] buf=new byte[16384];int n;long size=0;while((n=in.read(buf))!=-1){if(closed||(size+=n)>40L*1024*1024)throw new IOException();out.write(buf,0,n);}}
                Guide.Index parsed=Guide.parse(tmp,source,region,System.currentTimeMillis());if(!parsed.exact.isEmpty()){tmp.renameTo(file);list.add(parsed);return;}
            }catch(Exception ignored){}finally{if(conn!=null)conn.disconnect();tmp.delete();}
        }
        if(file.isFile()&&!closed)try{list.add(Guide.parse(file,source,region,System.currentTimeMillis()));}catch(Exception ignored){}
    }
    void close(){closed=true;worker.shutdownNow();}
}
