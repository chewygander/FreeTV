package com.freetv.backup;
import java.util.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
public class UpgradeTest{
 static void check(boolean b,String m){if(!b)throw new AssertionError(m);}
 static List<PlaylistParser.Channel> read(String file)throws Exception{try(Reader r=new InputStreamReader(new FileInputStream(file),StandardCharsets.UTF_8)){return PlaylistParser.parse(r);}}
 public static void main(String[] args)throws Exception{
  String language="#EXTM3U\n#EXTINF:-1 tvg-id=\"Example1.uk\" group-title=\"English\",Example One\nhttps://example.com/one.m3u8\n#EXTINF:-1 tvg-id=\"Example2.fr\" group-title=\"French\",Example Two\nhttps://example.com/two.m3u8\n";
  String category=language.replace("English","News").replace("French","Culture");
  String country=language.replace("English","United Kingdom").replace("French","France");
  LanguageIndex idx=new LanguageIndex(PlaylistParser.parse(new StringReader(language)));
  check(idx.names.contains("English")&&idx.names.contains("French"),"language choices");
  for(String fixture:new String[]{category,country,language}){
   List<PlaylistParser.Channel> rows=PlaylistParser.parse(new StringReader(fixture));
   check(rows.size()==2,"fixture count");
   check(rows.stream().filter(c->idx.matches(c,"English")).count()==1,"language filter");
   check(rows.stream().allMatch(c->idx.matches(c,LanguageIndex.ALL)),"all languages");
  }
  check(PlaylistParser.parse(new StringReader("#EXTM3U\n")).isEmpty(),"empty initial catalogue");
  check(LanguageIndex.iso("English").equals("en"),"audio language ISO");check(LanguageIndex.iso("All languages").isEmpty(),"all languages audio default");
  check(Arrays.equals(VideoSizing.dimensions(1920,1080,640,480,1,0),new int[]{1440,1080}),"fit");
  check(Arrays.equals(VideoSizing.dimensions(1920,1080,640,480,1,1),new int[]{1920,1080}),"stretch");
  check(Arrays.equals(VideoSizing.dimensions(1920,1080,640,480,1,2),new int[]{1920,1440}),"zoom");
  long now=Guide.parseDate("20261222180000 +0000");check(now>0,"date parse");
  PlaylistParser.Channel c=new PlaylistParser.Channel("BBC One","BBCOne.uk@SD","","https://example.com/a",Collections.singleton("English"),Collections.emptyMap());
  check(Guide.countryOf(c).equals("uk"),"country id");
  File xml=new File("build/guide-test.xml");
  try(Writer w=new FileWriter(xml)){w.write("<tv><channel id=\"BBCOne.uk\"><display-name>BBC One</display-name></channel><programme channel=\"BBCOne.uk\" start=\"20261222173000 +0000\" stop=\"20261222183000 +0000\"><title>Current</title></programme><programme channel=\"BBCOne.uk\" start=\"20261222183000 +0000\" stop=\"20261222190000 +0000\"><title>Upcoming</title></programme></tv>");}
  Guide.Index guide=Guide.parse(xml,"test","uk",now);
  Guide.Station st=guide.exactFor(c);check(st!=null,"channel id guide match");
  Guide.Schedule schedule=new Guide.Schedule(st.programmes,"","test");
  check(schedule.now(now).title.equals("Current"),"now");
  check(schedule.next(now).title.equals("Upcoming"),"next");
  System.out.println("Language index, audio mapping, sizing, and XMLTV Now/Next checks passed.");
 }
}
