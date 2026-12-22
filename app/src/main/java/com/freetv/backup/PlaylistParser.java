package com.freetv.backup;

import java.io.*;
import java.util.*;
import java.util.regex.*;

public final class PlaylistParser {
    public static final class Channel {
        public final String name,id,logo,url;
        public final Set<String> groups;
        public final Map<String,String> headers;
        Channel(String name,String id,String logo,String url,Collection<String> groups,Map<String,String> headers) {
            this.name=name; this.id=id; this.logo=logo; this.url=url;
            this.groups=new LinkedHashSet<>(groups);
            this.headers=new LinkedHashMap<>(headers);
        }
        public String groupLine() {
            StringBuilder b=new StringBuilder();
            for(String g:groups){if(b.length()>0)b.append(" • ");b.append(g);}
            return b.toString();
        }
        public String key(){return url;}
    }

    private static final Pattern ATTR=Pattern.compile("([\\w-]+)\\s*=\\s*\"([^\"]*)\"");

    private static int commaOutsideQuotes(String s) {
        boolean quoted=false;
        for(int i=0;i<s.length();i++){
            char c=s.charAt(i);
            if(c=='"')quoted=!quoted;
            else if(c==','&&!quoted)return i;
        }
        return -1;
    }
    static String attr(Map<String,String> m,String key){ String s=m.get(key); return s==null?"":s.trim(); }
    public static List<Channel> parse(Reader reader) throws IOException {
        BufferedReader in=new BufferedReader(reader);
        Map<String,Channel> channels=new LinkedHashMap<>();
        Map<String,String> attrs=new HashMap<>(),headers=new LinkedHashMap<>();
        String title=null,line;
        while((line=in.readLine())!=null){
            line=line.trim();
            if(line.startsWith("\uFEFF"))line=line.substring(1);
            if(line.startsWith("#EXTINF:")){
                attrs.clear();headers.clear();
                int split=commaOutsideQuotes(line);
                String left=split<0?line:line.substring(0,split);
                Matcher m=ATTR.matcher(left);
                while(m.find())attrs.put(m.group(1).toLowerCase(Locale.ROOT),m.group(2));
                title=split<0?"":line.substring(split+1).trim();
                if(title.isEmpty())title=attr(attrs,"tvg-name");
            }else if(title!=null&&line.startsWith("#EXTVLCOPT:")){
                int eq=line.indexOf('=');
                if(eq>0&&eq<line.length()-1){
                    String k=line.substring(11,eq).trim().toLowerCase(Locale.ROOT);
                    String value=line.substring(eq+1).trim();
                    if(k.equals("http-user-agent"))headers.put("User-Agent",value);
                    else if(k.equals("http-referrer")||k.equals("http-referer"))headers.put("Referer",value);
                    else if(k.equals("http-origin"))headers.put("Origin",value);
                }
            }else if(title!=null&&!line.isEmpty()&&!line.startsWith("#")){
                String url=line;
                if(url.startsWith("http://")||url.startsWith("https://")){
                    Set<String> groups=new LinkedHashSet<>();
                    for(String g:attr(attrs,"group-title").split(";"))if(!g.trim().isEmpty())groups.add(g.trim());
                    if(groups.isEmpty())groups.add("Uncategorized");
                    Channel prior=channels.get(url);
                    if(prior!=null){
                        prior.groups.addAll(groups);
                        for(Map.Entry<String,String> header:headers.entrySet())if(!prior.headers.containsKey(header.getKey()))prior.headers.put(header.getKey(),header.getValue());
                    } else {
                        channels.put(url,new Channel(title.isEmpty()?url:title,attr(attrs,"tvg-id"),attr(attrs,"tvg-logo"),url,groups,headers));
                    }
                }
                title=null;attrs.clear();headers.clear();
            }
        }
        List<Channel> list=new ArrayList<>(channels.values());
        Collections.sort(list,(a,b)->a.name.compareToIgnoreCase(b.name));
        return list;
    }
}
