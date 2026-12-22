package com.freetv.backup;

import android.app.*;
import android.content.*;
import android.graphics.*;
import android.net.Uri;
import android.os.*;
import android.text.*;
import android.view.*;
import android.view.inputmethod.InputMethodManager;
import android.widget.*;
import android.util.LruCache;
import org.json.*;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.concurrent.*;
import static com.freetv.backup.Ui.*;

public class MainActivity extends Activity {
    private static final String BASE="https://iptv-org.github.io/iptv/index.";
    private static final String[] MODES={"Category","Country","Language"};
    private static final String[] SLUGS={"category","country","language"};
    private static final String ALL="All groups";
    private String preferredLanguage=LanguageIndex.ALL;
    private LanguageIndex languageIndex=new LanguageIndex(Collections.emptyList());
    private ScrollMenus menus;
    private TextView languageBtn;
    private boolean firstLanguagePrompt;
    private final ExecutorService downloads=Executors.newFixedThreadPool(2);
    private final ExecutorService images=new ThreadPoolExecutor(3,3,0L,TimeUnit.MILLISECONDS,
            new ArrayBlockingQueue<Runnable>(80),new ThreadPoolExecutor.DiscardPolicy());
    private final LruCache<String,Bitmap> logoCache=new LruCache<String,Bitmap>(8*1024*1024){
        @Override protected int sizeOf(String k,Bitmap v){return v.getByteCount();}
    };
    private final Set<String> missingLogos=Collections.synchronizedSet(new HashSet<>());
    private final Map<String,PlaylistParser.Channel> favorites=new LinkedHashMap<>();
    private List<PlaylistParser.Channel> library=new ArrayList<>(),shown=new ArrayList<>();
    private final TreeMap<String,Integer> groups=new TreeMap<>(String.CASE_INSENSITIVE_ORDER);
    private int mode=0,generation=0;
    private String group=ALL,loadStatus="Connecting…";
    private boolean favoriteTab=false,loading=false,showLogos=true;
    private SharedPreferences prefs;
    private LinearLayout root,filters;
    private TextView refresh,tabAll,tabFav,sourceBtn,groupBtn,results,status,emptyTitle,emptyBody;
    private EditText search;
    private ProgressBar progress;
    private ListView list;
    private ChannelAdapter adapter;

    @Override public void onCreate(Bundle b){
        super.onCreate(b);
        prefs=getSharedPreferences("channel_harbor",MODE_PRIVATE);
        mode=Math.max(0,Math.min(2,prefs.getInt("mode",0)));
        showLogos=prefs.getBoolean("logos",true);
        preferredLanguage=prefs.getString("preferred_language",LanguageIndex.ALL);
        firstLanguagePrompt=!prefs.contains("preferred_language");
        group=prefs.getString("group_"+mode,ALL);
        restoreFavorites();
        buildUi();
        load(false);
    }

    private void buildUi(){
        root=vertical(this);root.setBackgroundColor(BG);root.setPadding(dp(this,16),dp(this,9),dp(this,16),0);
        setContentView(root);
        ScrollMenus.Panel panel=new ScrollMenus.Panel(this);root.addView(panel,lp(-1,-2));LinearLayout chrome=panel.content;

        LinearLayout toolbar=horizontal(this);
        LinearLayout identity=vertical(this);
        TextView title=text(this,"freeTV",25,TEXT,true);
        identity.addView(title);languageBtn=text(this,preferredLanguage+" ▾",14,ACCENT,true);languageBtn.setPadding(0,dp(this,5),dp(this,8),dp(this,5));languageBtn.setFocusable(true);languageBtn.setOnClickListener(v->chooseLanguage());identity.addView(languageBtn);
        toolbar.addView(identity,weighted(-2));
        refresh=button(this,"↻",false);refresh.setTextSize(22);refresh.setContentDescription("Refresh channel playlist");
        toolbar.addView(refresh,lp(dp(this,47),dp(this,47)));margin(this,refresh,6,0,0,0);
        TextView info=button(this,"⋯",false);info.setTextSize(22);info.setContentDescription("App information and settings");
        toolbar.addView(info,lp(dp(this,44),dp(this,47)));margin(this,info,6,0,0,0);
        chrome.addView(toolbar,lp(-1,-2));
        refresh.setOnClickListener(v->load(true));info.setOnClickListener(v->showAbout());

        space(this,chrome,16);
        LinearLayout tabs=horizontal(this);
        tabAll=button(this,"Browse",true);tabFav=button(this,"Favorites",false);
        tabs.addView(tabAll,weighted(dp(this,45)));tabs.addView(tabFav,weighted(dp(this,45)));margin(this,tabFav,8,0,0,0);
        chrome.addView(tabs);
        tabAll.setOnClickListener(v->switchTab(false));tabFav.setOnClickListener(v->switchTab(true));

        space(this,chrome,13);
        LinearLayout searchBox=horizontal(this);searchBox.setBackground(outline(this,SURFACE,LINE,14));
        TextView magnify=text(this,"⌕",25,MUTED,true);magnify.setGravity(Gravity.CENTER);
        searchBox.addView(magnify,lp(dp(this,43),dp(this,51)));
        search=new EditText(this);search.setSingleLine(true);search.setTextSize(16);
        search.setTextColor(TEXT);search.setHintTextColor(MUTED);search.setHint("Search channels");
        search.setContentDescription("Search channels");
        search.setBackgroundColor(Color.TRANSPARENT);search.setPadding(0,0,0,0);
        search.setImeOptions(android.view.inputmethod.EditorInfo.IME_ACTION_SEARCH);
        searchBox.addView(search,weighted(dp(this,51)));
        TextView clear=button(this,"×",false);clear.setTextSize(22);clear.setContentDescription("Clear search");
        searchBox.addView(clear,lp(dp(this,42),dp(this,46)));margin(this,clear,0,0,4,0);
        clear.setOnClickListener(v->search.setText(""));
        chrome.addView(searchBox,lp(-1,-2));

        filters=horizontal(this);sourceBtn=button(this,"",false);groupBtn=button(this,"",false);
        filters.addView(sourceBtn,lp(-2,dp(this,46)));filters.addView(groupBtn,weighted(dp(this,46)));margin(this,groupBtn,8,0,0,0);
        sourceBtn.setOnClickListener(v->chooseSource());groupBtn.setOnClickListener(v->chooseGroup());
        groupBtn.setSingleLine(true);groupBtn.setEllipsize(TextUtils.TruncateAt.END);
        chrome.addView(filters,lp(-1,-2));margin(this,filters,0,10,0,0);

        LinearLayout meta=horizontal(this);results=text(this,"Channels",15,TEXT,true);
        meta.addView(results,weighted(-2));status=text(this,"Connecting…",11,MUTED,false);status.setGravity(Gravity.RIGHT);
        status.setMaxLines(2);meta.addView(status,lp(-2,-2));
        progress=new ProgressBar(this,null,android.R.attr.progressBarStyleSmall);
        meta.addView(progress,lp(dp(this,20),dp(this,20)));margin(this,progress,8,0,0,0);
        chrome.addView(meta,lp(-1,-2));margin(this,meta,2,15,2,8);

        FrameLayout content=new FrameLayout(this);
        list=new ListView(this);list.setDivider(null);list.setDividerHeight(0);
        list.setCacheColorHint(Color.TRANSPARENT);list.setClipToPadding(false);
        list.setPadding(0,0,0,dp(this,14));list.setItemsCanFocus(false);
        list.setSelector(outline(this,0x18b9f269,ACCENT,12));list.setDrawSelectorOnTop(true);
        adapter=new ChannelAdapter();list.setAdapter(adapter);
        content.addView(list,new FrameLayout.LayoutParams(-1,-1));
        LinearLayout empty=vertical(this);empty.setGravity(Gravity.CENTER);empty.setPadding(dp(this,24),dp(this,24),dp(this,24),dp(this,24));
        emptyTitle=text(this,"Loading channels",21,TEXT,true);emptyTitle.setGravity(Gravity.CENTER);
        emptyBody=text(this,"Connecting to the public playlist…",14,MUTED,false);emptyBody.setGravity(Gravity.CENTER);
        empty.addView(emptyTitle);space(this,empty,10);empty.addView(emptyBody);
        content.addView(empty,new FrameLayout.LayoutParams(-1,-1));list.setEmptyView(empty);
        root.addView(content,new LinearLayout.LayoutParams(-1,0,1));
        menus=new ScrollMenus(this,()->{hideKeyboard();if(search.hasFocus()){search.clearFocus();list.requestFocus();}},panel);
        list.setOnItemClickListener((parent,view,pos,id)->{if(pos>=0&&pos<shown.size())openPlayer(shown.get(pos));});
        list.setOnItemLongClickListener((parent,view,pos,id)->{if(pos>=0&&pos<shown.size()){toggleFavorite(shown.get(pos));return true;}return false;});
        search.addTextChangedListener(new TextWatcher(){public void beforeTextChanged(CharSequence s,int a,int c,int f){}public void onTextChanged(CharSequence s,int a,int before,int count){applyFilter(true);} public void afterTextChanged(Editable e){}});
        search.setOnEditorActionListener((v,action,event)->{hideKeyboard();list.requestFocus();return true;});
        root.setFocusableInTouchMode(true);root.requestFocus();
        updateButtons();applyFilter(false);
    }

    private void hideKeyboard(){((InputMethodManager)getSystemService(INPUT_METHOD_SERVICE)).hideSoftInputFromWindow(search.getWindowToken(),0);}
    private void switchTab(boolean favorite){
        favoriteTab=favorite;hideKeyboard();if(menus!=null)menus.open();updateButtons();applyFilter(true);
    }
    private void updateButtons(){
        tabAll.setTextColor(favoriteTab?TEXT:ACCENT_DARK);clickable(this,tabAll,favoriteTab?SURFACE:ACCENT,12);
        tabFav.setTextColor(favoriteTab?ACCENT_DARK:TEXT);clickable(this,tabFav,favoriteTab?ACCENT:SURFACE,12);
        tabFav.setText("Favorites ("+favorites.size()+")");
        filters.setVisibility(favoriteTab?View.GONE:View.VISIBLE);
        sourceBtn.setText(MODES[mode]+" ▾");
        languageBtn.setText(preferredLanguage+" ▾");
        groupBtn.setText(mode==2?preferredLanguage+" ▾":(ALL.equals(group)?"All "+(mode==0?"categories":mode==1?"countries":"languages"):group)+" ▾");
        refresh.setEnabled(!loading);refresh.setAlpha(loading?0.5f:1f);
        progress.setVisibility(loading?View.VISIBLE:View.GONE);
        status.setText(favoriteTab?"Saved on this device":loadStatus);
    }
    private void chooseSource(){
        hideKeyboard();
        new AlertDialog.Builder(this).setTitle("Browse by").setSingleChoiceItems(MODES,mode,(d,i)->{
            d.dismiss();
            if(i!=mode){mode=i;group=prefs.getString("group_"+mode,ALL);prefs.edit().putInt("mode",mode).apply();load(false);}
        }).setNegativeButton("Cancel",null).show();
    }
    private void chooseGroup(){
        if(mode==2){chooseLanguage();return;}
        hideKeyboard();
        List<String> keys=new ArrayList<>();keys.add(ALL);keys.addAll(groups.keySet());
        String[] labels=new String[keys.size()];
        labels[0]="All ("+library.size()+")";
        for(int i=1;i<keys.size();i++)labels[i]=keys.get(i)+"  ·  "+groups.get(keys.get(i));
        new AlertDialog.Builder(this).setTitle("Choose "+MODES[mode].toLowerCase(Locale.ROOT))
            .setSingleChoiceItems(labels,Math.max(0,keys.indexOf(group)),(d,i)->{
                group=keys.get(i);prefs.edit().putString("group_"+mode,group).apply();d.dismiss();updateButtons();applyFilter(true);
            }).setNegativeButton("Cancel",null).show();
    }

    private void applyFilter(boolean top){
        if(adapter==null)return;
        String q=search.getText().toString().trim().toLowerCase(Locale.ROOT);
        List<PlaylistParser.Channel> filtered=new ArrayList<>();
        Collection<PlaylistParser.Channel> input=favoriteTab?favorites.values():library;
        for(PlaylistParser.Channel c:input){
            if(!favoriteTab&&!languageIndex.matches(c,preferredLanguage))continue;
            if(!favoriteTab&&mode!=2&&!ALL.equals(group)&&!c.groups.contains(group))continue;
            if(q.isEmpty()||c.name.toLowerCase(Locale.ROOT).contains(q)||c.id.toLowerCase(Locale.ROOT).contains(q)||c.groupLine().toLowerCase(Locale.ROOT).contains(q))filtered.add(c);
        }
        shown=filtered;
        results.setText(String.format(Locale.getDefault(),"%,d %s",shown.size(),shown.size()==1?"channel":"channels"));
        adapter.notifyDataSetChanged();
        if(top&&shown.size()>0)list.setSelection(0);
        if(shown.isEmpty()){
            if(menus!=null)menus.open();
            if(favoriteTab&&favorites.isEmpty()){
                emptyTitle.setText("No favorites yet");emptyBody.setText("Tap the star next to any channel to save it here.");
            }else if(loading&&!favoriteTab&&library.isEmpty()){
                emptyTitle.setText("Loading channels");emptyBody.setText("Downloading the public IPTV-org playlist.");
            }else if(!favoriteTab&&library.isEmpty()&&q.isEmpty()){
                emptyTitle.setText("Playlist unavailable");emptyBody.setText("Check your internet connection and tap refresh to try again.");
            }else {
                emptyTitle.setText("No matching channels");emptyBody.setText("Try another search, language or group.");
            }
        }
    }

    private File cacheFile(int i){return new File(getFilesDir(),"playlist-"+SLUGS[i]+".m3u");}
    private List<PlaylistParser.Channel> readPlaylist(File f)throws IOException{
        try(InputStreamReader r=new InputStreamReader(new FileInputStream(f),StandardCharsets.UTF_8)){return PlaylistParser.parse(r);}
    }
    private List<PlaylistParser.Channel> snapshot(int idx){
        try{File f=cacheFile(idx);if(f.isFile()){List<PlaylistParser.Channel> rows=readPlaylist(f);if(!rows.isEmpty())return rows;}}catch(Exception ignored){}
        return Collections.emptyList();
    }
    private boolean fresh(int idx){File f=cacheFile(idx);return f.isFile()&&System.currentTimeMillis()-f.lastModified()<6*60*60*1000L;}
    private List<PlaylistParser.Channel> fetch(int idx,int serial)throws IOException{
        File tmp=new File(getFilesDir(),"playlist-"+SLUGS[idx]+"-"+serial+".tmp");
        HttpURLConnection conn=null;
        try{
            conn=(HttpURLConnection)new URL(BASE+SLUGS[idx]+".m3u").openConnection();
            conn.setConnectTimeout(15000);conn.setReadTimeout(25000);conn.setRequestProperty("User-Agent","freeTV/1.1.1 Android");
            if(conn.getResponseCode()!=200)throw new IOException("HTTP "+conn.getResponseCode());
            long total=0;
            try(InputStream in=conn.getInputStream();OutputStream out=new FileOutputStream(tmp)){
                byte[] buf=new byte[16384];int n;
                while((n=in.read(buf))!=-1){total+=n;if(total>40*1024*1024L)throw new IOException("Playlist too large");out.write(buf,0,n);}
            }
            List<PlaylistParser.Channel> parsed=readPlaylist(tmp);
            if(parsed.isEmpty())throw new IOException("Empty playlist");
            if(!tmp.renameTo(cacheFile(idx)))throw new IOException("Unable to save playlist");
            return parsed;
        }finally{if(conn!=null)conn.disconnect();if(tmp.exists())tmp.delete();}
    }
    private void load(boolean force){
        final int idx=mode,serial=++generation;
        if(!force){library=new ArrayList<>();groups.clear();}
        loading=true;loadStatus="Connecting…";updateButtons();applyFilter(true);
        downloads.execute(()->{
            List<PlaylistParser.Channel> cached=snapshot(idx);
            LanguageIndex langs=new LanguageIndex(idx==2?cached:snapshot(2));
            boolean update=force||!fresh(idx),updateLanguage=idx!=2&&(force||!fresh(2));
            publish(serial,cached,langs,cached.isEmpty()?"Downloading channels…":update||updateLanguage?"Saved list • updating":"Saved list",update||updateLanguage);
            List<PlaylistParser.Channel> rows=cached;String state="Saved list";
            if(update){try{rows=fetch(idx,serial);if(idx==2)langs=new LanguageIndex(rows);state="Up to date";}catch(Exception e){state=rows.isEmpty()?"Connection failed":"Offline • saved list";}}
            if(updateLanguage){publish(serial,rows,langs,"Updating languages…",true);try{langs=new LanguageIndex(fetch(2,serial));}catch(Exception ignored){}}
            publish(serial,rows,langs,state,false);
        });
    }
    private void publish(int serial,List<PlaylistParser.Channel> rows,LanguageIndex languages,String state,boolean busy){
        runOnUiThread(()->{
            if(serial!=generation||isFinishing()||isDestroyed())return;
            library=rows;languageIndex=languages;loadStatus=state;loading=busy;
            rebuildGroups();updateButtons();applyFilter(false);
            if(firstLanguagePrompt&&!languageIndex.names.isEmpty()){firstLanguagePrompt=false;chooseLanguage();}
        });
    }
    private void rebuildGroups(){
        groups.clear();
        for(PlaylistParser.Channel c:library)if(languageIndex.matches(c,preferredLanguage))for(String g:c.groups)groups.put(g,groups.containsKey(g)?groups.get(g)+1:1);
        if(mode!=2&&!ALL.equals(group)&&!groups.containsKey(group))group=ALL;
    }
    private void chooseLanguage(){
        hideKeyboard();if(menus!=null)menus.open();
        if(languageIndex.names.isEmpty()){Toast.makeText(this,"Language list is loading",Toast.LENGTH_SHORT).show();return;}
        List<String> names=new ArrayList<>();names.add(LanguageIndex.ALL);names.addAll(languageIndex.names);
        if(!names.contains(preferredLanguage))names.add(preferredLanguage);
        AlertDialog dialog=new AlertDialog.Builder(this).setTitle("Choose viewing language").setSingleChoiceItems(names.toArray(new String[0]),Math.max(0,names.indexOf(preferredLanguage)),(d,n)->{
            preferredLanguage=names.get(n);prefs.edit().putString("preferred_language",preferredLanguage).apply();
            d.dismiss();rebuildGroups();updateButtons();applyFilter(true);
        }).setNegativeButton("Keep current",(d,n)->prefs.edit().putString("preferred_language",preferredLanguage).apply()).create();
        dialog.setOnCancelListener(d->prefs.edit().putString("preferred_language",preferredLanguage).apply());dialog.show();
    }
    @Override public boolean dispatchTouchEvent(MotionEvent e){if(menus!=null)menus.touch(e,list);return super.dispatchTouchEvent(e);}
    @Override public boolean dispatchGenericMotionEvent(MotionEvent e){if(menus!=null)menus.wheel(e,list);return super.dispatchGenericMotionEvent(e);}
    @Override public boolean dispatchKeyEvent(KeyEvent e){if(menus!=null)menus.key(e,list);return super.dispatchKeyEvent(e);}
    @Override public void onBackPressed(){if(menus!=null&&!menus.expanded()){menus.open();return;}super.onBackPressed();}

    private void restoreFavorites(){
        try{
            JSONArray array=new JSONArray(prefs.getString("favorites","[]"));
            for(int i=0;i<array.length();i++){
                JSONObject j=array.getJSONObject(i);
                List<String> gs=new ArrayList<>();JSONArray g=j.optJSONArray("groups");
                if(g!=null)for(int p=0;p<g.length();p++)gs.add(g.getString(p));
                Map<String,String> headers=new LinkedHashMap<>();JSONObject h=j.optJSONObject("headers");
                if(h!=null){Iterator<String> keys=h.keys();while(keys.hasNext()){String k=keys.next();headers.put(k,h.getString(k));}}
                PlaylistParser.Channel c=new PlaylistParser.Channel(j.getString("name"),j.optString("id"),j.optString("logo"),j.getString("url"),gs,headers);
                favorites.put(c.key(),c);
            }
        }catch(JSONException ignored){}
    }
    private void saveFavorites(){
        JSONArray a=new JSONArray();
        for(PlaylistParser.Channel c:favorites.values()){
            try{
                JSONObject j=new JSONObject();j.put("name",c.name);j.put("id",c.id);j.put("logo",c.logo);j.put("url",c.url);
                j.put("groups",new JSONArray(c.groups));j.put("headers",new JSONObject(c.headers));a.put(j);
            }catch(JSONException ignored){}
        }
        prefs.edit().putString("favorites",a.toString()).apply();
    }
    private void toggleFavorite(PlaylistParser.Channel c){
        boolean added=!favorites.containsKey(c.key());
        if(added)favorites.put(c.key(),c);else favorites.remove(c.key());
        saveFavorites();updateButtons();applyFilter(false);
        Toast.makeText(this,added?"Added to favorites":"Removed from favorites",Toast.LENGTH_SHORT).show();
    }
    private void openPlayer(PlaylistParser.Channel c){
        hideKeyboard();
        Intent i=new Intent(this,PlayerActivity.class);
        i.putExtra("name",c.name);i.putExtra("url",c.url);i.putExtra("group",c.groupLine());
        Bundle headers=new Bundle();for(Map.Entry<String,String> h:c.headers.entrySet())headers.putString(h.getKey(),h.getValue());
        i.putExtra("headers",headers);i.putExtra("language",LanguageIndex.iso(preferredLanguage));i.putExtra("languageName",preferredLanguage);
        PlayerActivity.setChannelList(shown,c);startActivity(i);
    }

    private void showAbout(){
        String message="freeTV streams the public links listed by IPTV-org. It does not host any TV content or collect account information.\n\n"+
                "Channel and logo availability is controlled by their providers. Some streams may be offline, restricted by region, or unsupported by your device. Use only streams you are authorized to access.\n\n"+
                "The first launch downloads the public channel catalogue; it is then cached for faster browsing. Playback requires internet. Some channels use unencrypted HTTP. Channel logos, if enabled, are downloaded from their source hosts.";
        new AlertDialog.Builder(this).setTitle("About freeTV").setMessage(message)
            .setPositiveButton("Close",null)
            .setNeutralButton(showLogos?"Disable logos":"Enable logos",(d,w)->{
                showLogos=!showLogos;prefs.edit().putBoolean("logos",showLogos).apply();adapter.notifyDataSetChanged();
            })
            .setNegativeButton("IPTV-org",(d,w)->{
                try{startActivity(new Intent(Intent.ACTION_VIEW,Uri.parse("https://github.com/iptv-org/iptv")));}catch(ActivityNotFoundException e){Toast.makeText(this,"No browser installed",Toast.LENGTH_SHORT).show();}
            }).show();
    }
    private String initials(String name){
        String[] words=name.trim().split("\\s+");String out="";
        for(String w:words){if(!w.isEmpty()&&Character.isLetterOrDigit(w.charAt(0)))out+=w.substring(0,1).toUpperCase(Locale.ROOT);if(out.length()>=2)break;}
        return out.isEmpty()?"TV":out;
    }
    private static int sampleSize(BitmapFactory.Options opts,int target){
        int size=1;while(Math.max(opts.outWidth,opts.outHeight)/(size*2)>target)size*=2;return size;
    }
    private void loadLogo(String url,ImageView target,TextView fallback){
        target.setTag(url);target.setImageDrawable(null);target.setVisibility(View.INVISIBLE);fallback.setVisibility(View.VISIBLE);
        if(!showLogos||url==null||!url.startsWith("https://")||missingLogos.contains(url))return;
        Bitmap cached=logoCache.get(url);
        if(cached!=null){target.setImageBitmap(cached);target.setVisibility(View.VISIBLE);fallback.setVisibility(View.INVISIBLE);return;}
        images.execute(()->{
            HttpURLConnection connection=null;
            try{
                connection=(HttpURLConnection)new URL(url).openConnection();
                connection.setConnectTimeout(4500);connection.setReadTimeout(4500);
                connection.setRequestProperty("User-Agent","ChannelHarbor/1.0");
                if(connection.getResponseCode()!=200)throw new IOException();
                ByteArrayOutputStream bytes=new ByteArrayOutputStream();
                try(InputStream input=connection.getInputStream()){
                    byte[] buf=new byte[8192];int n;
                    while((n=input.read(buf))!=-1){bytes.write(buf,0,n);if(bytes.size()>1024*1024)throw new IOException("Large logo");}
                }
                byte[] data=bytes.toByteArray();
                BitmapFactory.Options options=new BitmapFactory.Options();options.inJustDecodeBounds=true;
                BitmapFactory.decodeByteArray(data,0,data.length,options);
                if(options.outWidth<=0||options.outHeight<=0)throw new IOException("Unsupported logo");
                options.inSampleSize=sampleSize(options,160);options.inJustDecodeBounds=false;
                Bitmap bitmap=BitmapFactory.decodeByteArray(data,0,data.length,options);
                if(bitmap==null)throw new IOException("Unsupported logo");
                logoCache.put(url,bitmap);
                runOnUiThread(()->{
                    if(!isDestroyed()&&showLogos&&url.equals(target.getTag())){target.setImageBitmap(bitmap);target.setVisibility(View.VISIBLE);fallback.setVisibility(View.INVISIBLE);}
                });
            }catch(Exception e){missingLogos.add(url);}
            finally{if(connection!=null)connection.disconnect();}
        });
    }

    private final class ChannelAdapter extends BaseAdapter{
        @Override public int getCount(){return shown.size();}
        @Override public Object getItem(int p){return shown.get(p);}
        @Override public long getItemId(int p){return p;}
        @Override public View getView(int position,View convert,ViewGroup parent){
            RowHolder h;
            if(convert==null){
                LinearLayout outer=vertical(MainActivity.this);outer.setPadding(0,0,0,dp(MainActivity.this,6));
                LinearLayout row=horizontal(MainActivity.this);row.setGravity(Gravity.CENTER_VERTICAL);
                row.setPadding(dp(MainActivity.this,10),dp(MainActivity.this,8),dp(MainActivity.this,8),dp(MainActivity.this,8));
                row.setBackground(shape(MainActivity.this,SURFACE,14));row.setMinimumHeight(dp(MainActivity.this,74));
                FrameLayout thumb=new FrameLayout(MainActivity.this);thumb.setBackground(outline(MainActivity.this,0xff263642,LINE,12));
                TextView letters=text(MainActivity.this,"TV",17,ACCENT,true);letters.setGravity(Gravity.CENTER);
                thumb.addView(letters,new FrameLayout.LayoutParams(-1,-1));
                ImageView logo=new ImageView(MainActivity.this);logo.setScaleType(ImageView.ScaleType.FIT_CENTER);
                logo.setPadding(dp(MainActivity.this,5),dp(MainActivity.this,5),dp(MainActivity.this,5),dp(MainActivity.this,5));
                thumb.addView(logo,new FrameLayout.LayoutParams(-1,-1));row.addView(thumb,lp(dp(MainActivity.this,54),dp(MainActivity.this,54)));
                LinearLayout copy=vertical(MainActivity.this);
                TextView channel=text(MainActivity.this,"",15,TEXT,true);channel.setMaxLines(2);channel.setEllipsize(TextUtils.TruncateAt.END);
                TextView sub=text(MainActivity.this,"",12,MUTED,false);sub.setSingleLine(true);sub.setEllipsize(TextUtils.TruncateAt.END);
                copy.addView(channel);space(MainActivity.this,copy,3);copy.addView(sub);
                row.addView(copy,weighted(-2));margin(MainActivity.this,copy,12,0,8,0);
                TextView star=text(MainActivity.this,"☆",24,MUTED,false);star.setGravity(Gravity.CENTER);
                star.setBackground(new android.graphics.drawable.RippleDrawable(android.content.res.ColorStateList.valueOf(0x33b9f269),null,shape(MainActivity.this,0xffffffff,9)));
                star.setClickable(true);star.setFocusable(false);row.addView(star,lp(dp(MainActivity.this,44),dp(MainActivity.this,48)));
                outer.addView(row,lp(-1,-2));h=new RowHolder(row,letters,logo,channel,sub,star);outer.setTag(h);convert=outer;
            }else h=(RowHolder)convert.getTag();
            PlaylistParser.Channel c=shown.get(position);
            h.name.setText(c.name);h.sub.setText(c.groupLine());h.letters.setText(initials(c.name));
            boolean saved=favorites.containsKey(c.key());
            h.star.setText(saved?"★":"☆");h.star.setTextColor(saved?ACCENT:MUTED);
            h.star.setContentDescription((saved?"Remove from favorites: ":"Add to favorites: ")+c.name);
            h.star.setOnClickListener(v->toggleFavorite(c));
            loadLogo(c.logo,h.logo,h.letters);
            return convert;
        }
    }
    private static final class RowHolder {
        final LinearLayout row;final TextView letters,name,sub,star;final ImageView logo;
        RowHolder(LinearLayout r,TextView a,ImageView i,TextView n,TextView s,TextView f){row=r;letters=a;logo=i;name=n;sub=s;star=f;}
    }
    @Override protected void onDestroy(){
        if(menus!=null)menus.dispose();downloads.shutdownNow();images.shutdownNow();super.onDestroy();
    }
}
