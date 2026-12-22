package com.freetv.backup;
import java.util.*;
final class LanguageIndex {
    static final String ALL="All languages";
    final SortedSet<String> names=new TreeSet<>(String.CASE_INSENSITIVE_ORDER);
    private final Map<String,Set<String>> byUrl=new HashMap<>(),byId=new HashMap<>();
    LanguageIndex(Collection<PlaylistParser.Channel> channels){
        for(PlaylistParser.Channel c:channels){
            names.addAll(c.groups);record(byUrl,c.url,c.groups);record(byId,c.id,c.groups);
        }
    }
    private static void record(Map<String,Set<String>> map,String key,Collection<String> groups){
        if(key==null||key.isEmpty())return;Set<String> set=map.get(key);
        if(set==null){set=new TreeSet<>(String.CASE_INSENSITIVE_ORDER);map.put(key,set);}set.addAll(groups);
    }
    boolean matches(PlaylistParser.Channel c,String language){
        if(ALL.equals(language))return true;
        Set<String> known=byUrl.get(c.url);
        if(known==null&&!c.id.isEmpty())known=byId.get(c.id);
        return known!=null&&known.contains(language);
    }
    static String iso(String label){
        if(label==null||ALL.equals(label))return "";
        for(String code:Locale.getISOLanguages())if(new Locale(code).getDisplayLanguage(Locale.ENGLISH).equalsIgnoreCase(label))return code;
        if("Panjabi".equalsIgnoreCase(label))return "pa";
        if("Mandarin Chinese".equalsIgnoreCase(label)||"Chinese".equalsIgnoreCase(label))return "zh";
        if("Cantonese".equalsIgnoreCase(label))return "yue";
        return "";
    }
}
