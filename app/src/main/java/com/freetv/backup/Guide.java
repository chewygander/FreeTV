package com.freetv.backup;

import java.io.*;
import java.text.*;
import java.util.*;
import java.util.regex.*;
import java.util.zip.GZIPInputStream;
import javax.xml.parsers.SAXParserFactory;
import org.xml.sax.*;
import org.xml.sax.helpers.DefaultHandler;

final class Guide {
    static final long HOUR=3600000L;
    static final class Programme {
        final long start,end;final String title,desc;
        Programme(long s,long e,String t,String d){start=s;end=e;title=t;desc=d;}
    }
    static final class Station {
        final String id;final Set<String> names=new LinkedHashSet<>();String logo="";
        final List<Programme> programmes=new ArrayList<>();
        Station(String id){this.id=id;}
    }
    static final class Schedule {
        final List<Programme> programmes;final String logo,source;
        Schedule(List<Programme> p,String l,String s){programmes=p;logo=l;source=s;}
        Programme now(long t){for(Programme p:programmes){if(p.start<=t&&p.end>t)return p;if(p.start>t)break;}return null;}
        Programme next(long t){for(Programme p:programmes)if(p.start>t)return p;return null;}
    }
    static final class Index {
        final String name,country;
        final Map<String,Station> exact=new HashMap<>();
        final Map<String,Station> unique=new HashMap<>();
        final Set<String> ambiguous=new HashSet<>();
        Index(String n,String c){name=n;country=c;}
        void alias(String key,Station station){
            if(key.isEmpty()||ambiguous.contains(key))return;
            Station existing=unique.get(key);
            if(existing!=null&&existing!=station){unique.remove(key);ambiguous.add(key);}
            else unique.put(key,station);
        }
        void finish(){
            for(Station s:exact.values()){
                Collections.sort(s.programmes,(a,b)->Long.compare(a.start,b.start));
                alias(norm(s.id),s);
                alias(norm(s.id.replaceFirst("@[^@]+$","").replaceFirst("\\.[a-zA-Z]{2}$","")),s);
                for(String n:s.names)alias(norm(n),s);
            }
        }
        Station exactFor(PlaylistParser.Channel c){
            String channelId=c.id;if(channelId.isEmpty())return null;
            String r=countryOf(c);if(r.equals("gb"))r="uk";
            if(name.startsWith("Pluto TV ")&&!country.isEmpty()&&!r.isEmpty()&&!r.equals(country))return null;
            Station s=exact.get(channelId.toLowerCase(Locale.ROOT));
            if(s==null)s=exact.get(channelId.replaceFirst("@[^@]+$","").toLowerCase(Locale.ROOT));
            return s;
        }
        Station find(PlaylistParser.Channel c){
            Station s=exactFor(c);
            if(s!=null)return s;
            // Global Pluto guide must match its station ID, not a similar-looking name.
            if(name.equals("Pluto TV global"))return null;
            String r=countryOf(c);if(r.equals("gb"))r="uk";if(r.isEmpty())r=region(c.name);
            if(!r.isEmpty()&&!country.isEmpty()&&!r.equals(country))return null;
            return unique.get(norm(c.name));
        }
    }
    static String region(String n){
        String u=n.trim().toUpperCase(Locale.ROOT);
        if(u.matches("^(UK|GB|UNITED KINGDOM|GBR)\\s*[:|\\-]\\s*.*"))return "uk";
        if(u.matches("^(USA|US|UNITED STATES)\\s*[:|\\-]\\s*.*"))return "us";
        if(u.matches("^(IE|IRL|IRELAND)\\s*[:|\\-]\\s*.*"))return "ie";
        if(u.matches("^(CA|CANADA)\\s*[:|\\-]\\s*.*"))return "ca";
        return "";
    }
    static String cleanTitle(String n){
        if(n==null)return "";
        return n.replaceAll("(?i)\\s*\\((?:\\d{1,3}|backup|sd|hd|fhd|uhd|4k|\\d{3,4}p)\\)","")
            .replaceAll("(?i)(?:[\\s._-]+(?:backup|fhd|uhd|4k|hd|sd|1080p|720p))+$","").trim();
    }
    static String norm(String n){
        if(n==null)return "";
        String s=Normalizer.normalize(cleanTitle(n),Normalizer.Form.NFKD).replaceAll("\\p{M}","");
        s=s.toLowerCase(Locale.ROOT).replaceFirst("^(uk|gb|gbr|united kingdom|us|usa|united states|en|eng|english|ie|irl|ca|canada)\\s*[:|\\-]\\s*","");
        s=s.replaceAll("\\[[^]]*\\]","").replaceAll("\\((?:\\d{3,4}p|4k|uhd|hd|sd|fhd)\\)","");
        s=s.replaceAll("(?i)(?:[\\s._-]+(?:fhd|uhd|4k|hd|sd|1080p|720p))+$","");
        return s.replaceAll("[^a-z0-9]","");
    }
    static final Pattern DATE=Pattern.compile("^(\\d{14}|\\d{12})(?:\\s*([+-]\\d{4}))?$");
    static long parseDate(String value){
        if(value==null)return -1;
        String s=value.trim().replaceAll("\\s+"," ");
        if(s.length()<12)return -1;
        Matcher parts=DATE.matcher(s);
        if(!parts.matches())return -1;
        String date=parts.group(1),zone=parts.group(2)==null?"":parts.group(2);
        String pat=date.length()==14?"yyyyMMddHHmmss":"yyyyMMddHHmm";
        try{
            if(zone.matches("[+-]\\d{4}")){SimpleDateFormat fmt=new SimpleDateFormat(pat+" Z",Locale.US);fmt.setLenient(false);return fmt.parse(date+" "+zone).getTime();}
            SimpleDateFormat fmt=new SimpleDateFormat(pat,Locale.US);fmt.setLenient(false);fmt.setTimeZone(TimeZone.getTimeZone("UTC"));return fmt.parse(date).getTime();
        }catch(Exception x){return -1;}
    }
    static Index parse(File file,String name,String country,long now)throws Exception{
        Index out=new Index(name,country);
        InputStream raw=new BufferedInputStream(new FileInputStream(file));
        PushbackInputStream probe=new PushbackInputStream(raw,2);int a=probe.read(),b=probe.read();
        if(b>=0)probe.unread(b);if(a>=0)probe.unread(a);
        try(InputStream in=a==0x1f&&b==0x8b?new GZIPInputStream(probe,65536):probe){
            SAXParserFactory fac=SAXParserFactory.newInstance();fac.setNamespaceAware(false);
            try{fac.setFeature("http://xml.org/sax/features/external-general-entities",false);}catch(Exception ignored){}
            try{fac.setFeature("http://xml.org/sax/features/external-parameter-entities",false);}catch(Exception ignored){}
            try{fac.setFeature("http://apache.org/xml/features/nonvalidating/load-external-dtd",false);}catch(Exception ignored){}
            XMLReader reader=fac.newSAXParser().getXMLReader();
            reader.setEntityResolver((publicId,systemId)->new InputSource(new StringReader("")));
            reader.setContentHandler(new DefaultHandler(){
                Station station=null,programmeStation=null;
                long start,end;String title="",desc="";String field="";StringBuilder text=new StringBuilder();
                @Override public void startElement(String uri,String local,String tag,Attributes attrs)throws SAXException{
                    if(tag.equals("channel")){
                        String id=attrs.getValue("id");station=id==null?null:out.exact.get(id.toLowerCase(Locale.ROOT));
                        if(station==null&&id!=null&&out.exact.size()<15000){station=new Station(id);out.exact.put(id.toLowerCase(Locale.ROOT),station);}
                    }else if(tag.equals("programme")){
                        String id=attrs.getValue("channel");start=parseDate(attrs.getValue("start"));end=parseDate(attrs.getValue("stop"));
                        programmeStation=id!=null&&end>now-6*HOUR&&start<now+36*HOUR&&start>=0&&end>start?out.exact.get(id.toLowerCase(Locale.ROOT)):null;
                        title="";desc="";
                    }else if(tag.equals("icon")&&station!=null&&station.logo.isEmpty()){
                        String url=attrs.getValue("src");if(url!=null&&(url.startsWith("https://")||url.startsWith("http://")))station.logo=url;
                    }else if(tag.equals("display-name")&&station!=null||programmeStation!=null&&(tag.equals("title")||tag.equals("desc"))){
                        field=tag;text.setLength(0);
                    }
                }
                @Override public void characters(char[] ch,int s,int n){if(!field.isEmpty()&&text.length()<1200)text.append(ch,s,Math.min(n,1200-text.length()));}
                @Override public void endElement(String uri,String local,String tag){
                    if(tag.equals(field)){
                        String v=text.toString().trim();
                        if(tag.equals("display-name")&&station!=null&&!v.isEmpty())station.names.add(v);
                        if(tag.equals("title")&&title.isEmpty())title=v;
                        if(tag.equals("desc")&&desc.isEmpty())desc=v;
                        field="";
                    }
                    if(tag.equals("channel"))station=null;
                    if(tag.equals("programme")){
                        if(programmeStation!=null&&!title.isEmpty()&&programmeStation.programmes.size()<1500)
                            programmeStation.programmes.add(new Programme(start,end,title,desc));
                        programmeStation=null;
                    }
                }
            });
            reader.parse(new InputSource(new BoundedInputStream(in,200L*1024*1024)));
        }
        out.finish();return out;
    }
    static final class BoundedInputStream extends FilterInputStream{
        final long limit;long count;
        BoundedInputStream(InputStream i,long n){super(i);limit=n;}
        public int read()throws IOException{int v=in.read();if(v>=0&&++count>limit)throw new IOException("Guide size limit");return v;}
        public int read(byte[] b,int off,int len)throws IOException{int n=in.read(b,off,len);if(n>0&&(count+=n)>limit)throw new IOException("Guide size limit");return n;}
    }
    static String countryOf(PlaylistParser.Channel c){
        Matcher m=Pattern.compile("\\.([A-Za-z]{2})(?:@[^@]+)?$").matcher(c.id);
        if(!m.find())return "";String code=m.group(1).toLowerCase(Locale.ROOT);return code.equals("gb")?"uk":code;
    }
}
