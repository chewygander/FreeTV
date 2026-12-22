package com.freetv.backup;

import android.app.*;
import android.content.*;
import android.content.pm.ActivityInfo;
import android.content.res.Configuration;
import android.content.res.ColorStateList;
import android.graphics.*;
import android.graphics.drawable.*;
import android.net.Uri;
import android.os.*;
import android.text.TextUtils;
import android.view.*;
import android.view.accessibility.AccessibilityManager;
import android.widget.*;
import java.util.*;
import androidx.media3.common.*;
import androidx.media3.common.util.UnstableApi;
import androidx.media3.common.text.Cue;
import androidx.media3.common.text.CueGroup;
import androidx.media3.datasource.*;
import androidx.media3.exoplayer.ExoPlayer;
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory;
import static com.freetv.backup.Ui.*;

@UnstableApi
public final class PlayerActivity extends Activity {
    private static final String[] ASPECTS={"Fit","Stretch","Zoom"};
    private static final long CHROME_TIMEOUT_MS=4000L;
    private static final int IMMERSIVE=View.SYSTEM_UI_FLAG_LAYOUT_STABLE|View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN|
        View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION|View.SYSTEM_UI_FLAG_FULLSCREEN|
        View.SYSTEM_UI_FLAG_HIDE_NAVIGATION|View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY;

    private ExoPlayer player;
    private TextureView surface;
    private FrameLayout stage,bottomChrome;
    private LinearLayout header,overlay;
    private TextView status,source,message,sub,channelTitle,channelGroup;
    private ProgressBar progress;
    private TextView retry;
    private Control play,aspect,audio,cc;
    private FrameLayout captions;private TextView captionText;private CaptionImages captionImages;private String subtitleLanguage="off";
    private AlertDialog activeDialog;
    private String title,preferred,languageName; private static List<PlaylistParser.Channel> pendingChannels=Collections.emptyList();
    private List<PlaylistParser.Channel> channels=Collections.emptyList();private PlaylistParser.Channel current;
    private LinearLayout picker; private FrameLayout previewSlot; private ListView channelList;private TextView pickerTitle,nowText,nextText;private ChannelRows channelRows;private boolean pickerVisible;
    private final TVGuide guide=new TVGuide();private final ChannelLogos logos=new ChannelLogos();
    private final ArrayList<Bundle> streams=new ArrayList<>();
    private int index,aspectMode;
    private VideoSize lastVideoSize;
    private boolean active,playingWanted=true,failed,firstReady,chromeVisible;
    private final Handler handler=new Handler(Looper.getMainLooper()),chromeHandler=new Handler(Looper.getMainLooper());
    private final Runnable autoHide=()->{if(active&&chromeVisible&&playingWanted&&firstReady&&!failed&&activeDialog==null)showChrome(false,false);};
    private long generation;

    static void setChannelList(List<PlaylistParser.Channel> rows,PlaylistParser.Channel selected){pendingChannels=new ArrayList<>(rows);if(!pendingChannels.contains(selected))pendingChannels.add(selected);}
    private void selectStream(PlaylistParser.Channel c){
        current=c;title=c.name;streams.clear();Bundle item=new Bundle(),headers=new Bundle();item.putString("url",c.url);item.putString("source","IPTV-org");for(Map.Entry<String,String> e:c.headers.entrySet())headers.putString(e.getKey(),e.getValue());item.putBundle("headers",headers);streams.add(item);
    }
    private int d(float n){return dp(this,n);}
    private TextView t(String s,float size,int color,boolean bold){return text(this,s,size,color,bold);}

    @Override public void onCreate(Bundle state){
        super.onCreate(state);
        title=getIntent().getStringExtra("name");if(title==null)title="Live channel";
        preferred=getIntent().getStringExtra("language");languageName=getIntent().getStringExtra("languageName");
        channels=pendingChannels;pendingChannels=Collections.emptyList();
        String url=getIntent().getStringExtra("url");if(url!=null&&(url.startsWith("https://")||url.startsWith("http://"))){
            for(PlaylistParser.Channel c:channels)if(c.url.equals(url)){current=c;break;}
            if(current==null){Bundle h=getIntent().getBundleExtra("headers");Map<String,String> headers=new HashMap<>();if(h!=null)for(String k:h.keySet())headers.put(k,h.getString(k));current=new PlaylistParser.Channel(title,"","",url,Collections.singleton(getIntent().getStringExtra("group")),headers);channels=Collections.singletonList(current);}
            selectStream(current);
        }
        if(streams.isEmpty()){finish();return;}
        subtitleLanguage=getSharedPreferences("channel_harbor",MODE_PRIVATE).getString("subtitle_language","off");
        aspectMode=Math.max(0,Math.min(2,getSharedPreferences("channel_harbor",MODE_PRIVATE).getInt("video_size_mode",0)));
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON|WindowManager.LayoutParams.FLAG_FULLSCREEN);
        getWindow().setStatusBarColor(Color.TRANSPARENT);getWindow().setNavigationBarColor(Color.TRANSPARENT);
        if(Build.VERSION.SDK_INT>=28){
            WindowManager.LayoutParams attrs=getWindow().getAttributes();
            attrs.layoutInDisplayCutoutMode=WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
            getWindow().setAttributes(attrs);
        }
        setRequestedOrientation(ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE);
        immersive();
        build();
    }

    private void immersive(){getWindow().getDecorView().setSystemUiVisibility(IMMERSIVE);}
    private GradientDrawable scrim(boolean top){
        return new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,
            top?new int[]{0xc8070b19,0x85070b19,0x00070b19}:new int[]{0x00070b19,0x92070b19,0xd9070b19});
    }

    private void build(){
        // The playback surface is the only sizing reference. All chrome is layered above it.
        stage=new FrameLayout(this);stage.setBackgroundColor(Color.BLACK);stage.setClipChildren(true);
        stage.setFocusable(true);stage.setFocusableInTouchMode(true);
        stage.setContentDescription("Live TV video. Tap to show or hide playback controls.");
        surface=new TextureView(this);
        stage.addView(surface,new FrameLayout.LayoutParams(-1,-1,Gravity.CENTER));
        captions=new FrameLayout(this);captions.setClickable(false);captions.setFocusable(false);
        captionImages=new CaptionImages();captions.addView(captionImages,new FrameLayout.LayoutParams(-1,-1));
        captionText=t("",19,Color.WHITE,true);captionText.setGravity(Gravity.CENTER);captionText.setShadowLayer(d(3),0,d(1),Color.BLACK);captionText.setPadding(d(8),d(3),d(8),d(3));captionText.setBackgroundColor(0xb9000000);captionText.setVisibility(View.GONE);captionText.setMaxWidth((int)(getResources().getDisplayMetrics().widthPixels*0.88f));
        FrameLayout.LayoutParams cp=new FrameLayout.LayoutParams(-2,-2,Gravity.BOTTOM|Gravity.CENTER_HORIZONTAL);cp.setMargins(d(20),0,d(20),d(20));captions.addView(captionText,cp);
        stage.addView(captions,new FrameLayout.LayoutParams(-1,-1));
        setContentView(stage);
        stage.setOnClickListener(v->showChrome(!chromeVisible,false));
        stage.addOnLayoutChangeListener((v,l,t,r,b,ol,ot,or,ob)->{
            if(r-l!=or-ol||b-t!=ob-ot)resizeVideo(lastVideoSize);
            if(source!=null)source.setVisibility(r-l>=d(630)?View.VISIBLE:View.GONE);
        });

        // Connection/retry feedback is also an overlay, never an allocated video row.
        overlay=vertical(this);overlay.setGravity(Gravity.CENTER);overlay.setPadding(d(24),d(20),d(24),d(20));overlay.setBackgroundColor(0xad050912);
        progress=new ProgressBar(this);progress.setIndeterminateTintList(ColorStateList.valueOf(ACCENT));overlay.addView(progress,lp(d(38),d(38)));space(this,overlay,9);
        message=t("Connecting",19,TEXT,true);message.setGravity(Gravity.CENTER);overlay.addView(message);
        sub=t("Connecting to the channel provider…",13,MUTED,false);sub.setGravity(Gravity.CENTER);overlay.addView(sub);space(this,overlay,10);
        retry=button(this,"Try again",true);retry.setOnClickListener(v->connect(index));overlay.addView(retry,lp(-2,d(42)));retry.setVisibility(View.GONE);
        stage.addView(overlay,new FrameLayout.LayoutParams(-1,-1));

        header=horizontal(this);header.setGravity(Gravity.CENTER_VERTICAL);header.setBackground(scrim(true));
        header.setPadding(d(14),d(9),d(14),d(12));
        ImageView back=new ImageView(this);back.setImageDrawable(new Glyph(Glyph.BACK,ACCENT));back.setScaleType(ImageView.ScaleType.CENTER_INSIDE);
        back.setBackground(outline(this,0x6610192c,ACCENT,22));back.setContentDescription("Back to TV guide");back.setFocusable(true);back.setOnClickListener(v->finish());
        header.addView(back,lp(d(46),d(42)));
        LinearLayout info=vertical(this);channelTitle=t(title,19,TEXT,true);channelTitle.setSingleLine(true);channelTitle.setEllipsize(TextUtils.TruncateAt.END);info.addView(channelTitle);
        channelGroup=t(current.groupLine(),12,TEXT,false);channelGroup.setSingleLine(true);channelGroup.setEllipsize(TextUtils.TruncateAt.END);info.addView(channelGroup);
        header.addView(info,weighted(-2));margin(this,info,10,0,10,0);
        status=t("● LIVE",13,PINK,true);status.setGravity(Gravity.END|Gravity.CENTER_VERTICAL);status.setSingleLine(true);header.addView(status,lp(-2,d(40)));
        stage.addView(header,new FrameLayout.LayoutParams(-1,-2,Gravity.TOP));

        bottomChrome=new FrameLayout(this);bottomChrome.setBackground(scrim(false));bottomChrome.setPadding(d(14),d(11),d(14),d(8));
        LinearLayout bottomContent=vertical(this);
        FrameLayout controlRow=new FrameLayout(this);LinearLayout strip=horizontal(this);strip.setGravity(Gravity.CENTER);
        play=new Control(Glyph.PAUSE,"Pause",ACCENT,this::togglePlay);
        aspect=new Control(Glyph.SIZE,ASPECTS[aspectMode],ACCENT,this::chooseAspect);
        audio=new Control(Glyph.AUDIO,"Audio",PINK,this::chooseAudio);
        cc=new Control(Glyph.CC,"CC",ACCENT,this::chooseSubtitles);
        Control more=new Control(Glyph.MORE,"More",PINK,this::chooseMore);
        Control channelsControl=new Control(Glyph.MORE,"Channels",ACCENT,()->showPicker(true));
        for(Control control:new Control[]{play,aspect,audio,cc,channelsControl,more})strip.addView(control,lp(d(56),d(61)));
        controlRow.addView(strip,new FrameLayout.LayoutParams(-2,-2,Gravity.CENTER_HORIZONTAL|Gravity.BOTTOM));
        source=t("Source 1/"+streams.size(),12,TEXT,false);source.setPadding(d(5),d(8),d(5),d(8));source.setFocusable(true);
        source.setContentDescription("Choose stream source");source.setOnClickListener(v->chooseSource());
        controlRow.addView(source,new FrameLayout.LayoutParams(-2,-2,Gravity.BOTTOM|Gravity.LEFT));bottomContent.addView(controlRow,lp(-1,d(61)));bottomChrome.addView(bottomContent,new FrameLayout.LayoutParams(-1,-2));
        stage.addView(bottomChrome,new FrameLayout.LayoutParams(-1,-2,Gravity.BOTTOM));

        stage.setOnApplyWindowInsetsListener((v,insets)->{
            int left=0,right=0,top=0,bottom=0;
            if(Build.VERSION.SDK_INT>=28&&insets.getDisplayCutout()!=null){
                DisplayCutout cutout=insets.getDisplayCutout();left=cutout.getSafeInsetLeft();right=cutout.getSafeInsetRight();top=cutout.getSafeInsetTop();bottom=cutout.getSafeInsetBottom();
            }
            header.setPadding(d(14)+left,d(9)+top,d(14)+right,d(12));
            bottomChrome.setPadding(d(14)+left,d(11),d(14)+right,d(8)+bottom);
            return insets;
        });
        stage.requestApplyInsets();
        buildPicker();showChrome(false,false);
    }

    private final class Control extends LinearLayout {
        final ImageView image;final TextView label;final int color;
        Control(int icon,String title,int color,Runnable action){
            super(PlayerActivity.this);this.color=color;setOrientation(VERTICAL);setGravity(Gravity.CENTER);
            setPadding(d(3),0,d(3),0);setFocusable(true);setClickable(true);
            StateListDrawable bg=new StateListDrawable();
            bg.addState(new int[]{android.R.attr.state_focused},outline(PlayerActivity.this,0x50213550,color,12));
            bg.addState(new int[]{},shape(PlayerActivity.this,Color.TRANSPARENT,12));
            setBackground(new RippleDrawable(ColorStateList.valueOf(0x4435dfff),bg,shape(PlayerActivity.this,Color.WHITE,12)));
            image=new ImageView(PlayerActivity.this);image.setScaleType(ImageView.ScaleType.CENTER_INSIDE);
            image.setImageDrawable(new Glyph(icon,color));image.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
            if(icon==Glyph.PAUSE||icon==Glyph.PLAY||icon==Glyph.MORE)image.setBackground(outline(PlayerActivity.this,0x44101826,color,22));
            addView(image,lp(d(42),d(42)));
            label=t(title,11,TEXT,true);label.setGravity(Gravity.CENTER);label.setSingleLine(true);label.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
            addView(label,lp(-1,d(17)));setContentDescription(title);
            setOnClickListener(v->{scheduleHide();action.run();});
        }
        void update(int icon,String name){image.setImageDrawable(new Glyph(icon,color));label.setText(name);setContentDescription(name);}
    }

    private final class Glyph extends Drawable {
        static final int PLAY=0,PAUSE=1,SIZE=2,AUDIO=3,MORE=4,BACK=5,CC=6;
        private final int kind,color;private final Paint paint=new Paint(Paint.ANTI_ALIAS_FLAG);
        Glyph(int kind,int color){this.kind=kind;this.color=color;}
        @Override public int getIntrinsicWidth(){return d(23);}
        @Override public int getIntrinsicHeight(){return d(23);}
        @Override public void draw(Canvas canvas){
            android.graphics.Rect b=getBounds();canvas.save();canvas.translate(b.left,b.top);canvas.scale(b.width()/24f,b.height()/24f);
            paint.setColor(color);paint.setStyle(Paint.Style.STROKE);paint.setStrokeWidth(2.1f);paint.setStrokeCap(Paint.Cap.ROUND);paint.setStrokeJoin(Paint.Join.ROUND);
            if(kind==PAUSE){paint.setStrokeWidth(3.3f);canvas.drawLine(8,5,8,19,paint);canvas.drawLine(16,5,16,19,paint);}
            else if(kind==PLAY){paint.setStyle(Paint.Style.FILL);Path p=new Path();p.moveTo(7,3);p.lineTo(20,12);p.lineTo(7,21);p.close();canvas.drawPath(p,paint);}
            else if(kind==SIZE){
                Path p=new Path();p.moveTo(3,8);p.lineTo(3,3);p.lineTo(8,3);p.moveTo(16,3);p.lineTo(21,3);p.lineTo(21,8);p.moveTo(21,16);p.lineTo(21,21);p.lineTo(16,21);p.moveTo(8,21);p.lineTo(3,21);p.lineTo(3,16);canvas.drawPath(p,paint);canvas.drawLine(8,12,16,12,paint);
            }else if(kind==AUDIO){int[] heights={5,12,19,23,13,7};for(int i=0;i<heights.length;i++){float h=heights[i]/2f;canvas.drawLine(2+i*4,12-h,2+i*4,12+h,paint);}}
            else if(kind==CC){canvas.drawRoundRect(2,5,22,19,2,2,paint);paint.setStyle(Paint.Style.FILL);paint.setTypeface(Typeface.create(Typeface.DEFAULT,Typeface.BOLD));paint.setTextSize(10);paint.setTextAlign(Paint.Align.CENTER);canvas.drawText("CC",12,15.5f,paint);}
            else if(kind==MORE){paint.setStyle(Paint.Style.FILL);for(int i=0;i<3;i++)canvas.drawCircle(5+i*7,12,1.7f,paint);}
            else if(kind==BACK){Path p=new Path();p.moveTo(15,5);p.lineTo(8,12);p.lineTo(15,19);canvas.drawPath(p,paint);}
            canvas.restore();
        }
        @Override public void setAlpha(int a){paint.setAlpha(a);invalidateSelf();}
        @Override public void setColorFilter(ColorFilter f){paint.setColorFilter(f);invalidateSelf();}
        @Override public int getOpacity(){return PixelFormat.TRANSLUCENT;}
    }

    private boolean accessibilityKeepsControls(){
        AccessibilityManager manager=(AccessibilityManager)getSystemService(ACCESSIBILITY_SERVICE);
        return manager!=null&&manager.isTouchExplorationEnabled();
    }
    private void showChrome(boolean visible,boolean focus){
        if(pickerVisible&&visible)return;chromeVisible=visible;
        if(header==null||bottomChrome==null)return;
        header.setVisibility(visible?View.VISIBLE:View.GONE);
        bottomChrome.setVisibility(visible?View.VISIBLE:View.GONE);
        if(captionText!=null){FrameLayout.LayoutParams p=(FrameLayout.LayoutParams)captionText.getLayoutParams();p.bottomMargin=d(visible?87:20);captionText.setLayoutParams(p);}
        if(visible&&focus)play.requestFocus();
        else if(!visible)stage.requestFocus();
        scheduleHide();
    }
    private void scheduleHide(){
        chromeHandler.removeCallbacks(autoHide);
        if(active&&chromeVisible&&playingWanted&&firstReady&&!failed&&activeDialog==null&&!accessibilityKeepsControls())chromeHandler.postDelayed(autoHide,CHROME_TIMEOUT_MS);
    }
    @Override public void onUserInteraction(){super.onUserInteraction();scheduleHide();}
    @Override public boolean dispatchKeyEvent(KeyEvent e){if(!pickerVisible&&e.getAction()==KeyEvent.ACTION_DOWN&&e.getKeyCode()==KeyEvent.KEYCODE_DPAD_DOWN&&activeDialog==null){showPicker(true);return true;}return super.dispatchKeyEvent(e);}
    @Override public boolean onKeyDown(int keyCode,KeyEvent event){
        if(keyCode==KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE){togglePlay();return true;}
        if(keyCode==KeyEvent.KEYCODE_MEDIA_PLAY){if(!playingWanted||failed)togglePlay();return true;}
        if(keyCode==KeyEvent.KEYCODE_MEDIA_PAUSE){if(player!=null&&playingWanted&&!failed)togglePlay();return true;}
        if(!pickerVisible&&keyCode==KeyEvent.KEYCODE_DPAD_DOWN){showPicker(true);return true;}
        if(pickerVisible)return super.onKeyDown(keyCode,event);
        if(!chromeVisible&&(keyCode==KeyEvent.KEYCODE_DPAD_CENTER||keyCode==KeyEvent.KEYCODE_ENTER||keyCode==KeyEvent.KEYCODE_DPAD_UP||keyCode==KeyEvent.KEYCODE_DPAD_DOWN||keyCode==KeyEvent.KEYCODE_DPAD_LEFT||keyCode==KeyEvent.KEYCODE_DPAD_RIGHT)){
            showChrome(true,true);return true;
        }
        return super.onKeyDown(keyCode,event);
    }
    @Override public void onWindowFocusChanged(boolean hasFocus){super.onWindowFocusChanged(hasFocus);if(hasFocus&&activeDialog==null)immersive();}
    @Override public void onConfigurationChanged(Configuration c){super.onConfigurationChanged(c);immersive();if(stage!=null){stage.requestApplyInsets();resizeVideo(lastVideoSize);}}
    @Override public void onBackPressed(){if(pickerVisible){showPicker(false);return;}finish();}

    @Override protected void onStart(){super.onStart();if(streams.isEmpty())return;active=true;connect(index);}
    @Override protected void onStop(){active=false;generation++;handler.removeCallbacksAndMessages(null);chromeHandler.removeCallbacksAndMessages(null);release();super.onStop();}
    private void release(){showCues(Collections.emptyList());if(player!=null){try{player.clearVideoTextureView(surface);player.release();}catch(Exception ignored){}player=null;}}
    private void togglePlay(){
        if(player==null||failed){connect(index);return;}
        playingWanted=!playingWanted;player.setPlayWhenReady(playingWanted);updatePlay();
        if(!playingWanted)status.setText("PAUSED");showChrome(true,false);
    }
    private void updatePlay(){play.update(playingWanted&&!failed?Glyph.PAUSE:Glyph.PLAY,failed?"Retry":playingWanted?"Pause":"Play");}
    private String playingLabel(){return "● LIVE";}
    private void connect(int at){
        if(!active||streams.isEmpty())return;
        index=Math.max(0,Math.min(at,streams.size()-1));long gen=++generation;handler.removeCallbacksAndMessages(null);release();
        lastVideoSize=null;resizeVideo(null);failed=false;firstReady=false;playingWanted=true;source.setText("Source "+(index+1)+"/"+streams.size());status.setText("CONNECTING");updatePlay();scheduleHide();
        display("Connecting","Source "+(index+1)+" · "+streams.get(index).getString("source","Public stream"),true,false);
        try{
            Bundle item=streams.get(index);String url=item.getString("url");Bundle h=item.getBundle("headers");String agent="freeTV/1.1 Android";
            if(h!=null){String a=h.getString("User-Agent");if(a!=null&&!a.contains("\r")&&!a.contains("\n"))agent=a;}
            DefaultHttpDataSource.Factory http=new DefaultHttpDataSource.Factory().setUserAgent(agent).setConnectTimeoutMs(12000).setReadTimeoutMs(18000).setAllowCrossProtocolRedirects(false);
            if(h!=null){Map<String,String> request=new HashMap<>();for(String k:new String[]{"Referer","Origin"}){String v=h.getString(k);if(v!=null&&!v.contains("\r")&&!v.contains("\n"))request.put(k,v);}http.setDefaultRequestProperties(request);}
            player=new ExoPlayer.Builder(this).setMediaSourceFactory(new DefaultMediaSourceFactory(new DefaultDataSource.Factory(this,http))).build();
            player.setVideoTextureView(surface);player.setAudioAttributes(new androidx.media3.common.AudioAttributes.Builder().setUsage(C.USAGE_MEDIA).setContentType(C.AUDIO_CONTENT_TYPE_MOVIE).build(),true);
            player.setHandleAudioBecomingNoisy(true);
            TrackSelectionParameters.Builder tracks=player.getTrackSelectionParameters().buildUpon();
            if(preferred!=null&&!preferred.isEmpty())tracks.setPreferredAudioLanguage(preferred);
            tracks.setTrackTypeDisabled(C.TRACK_TYPE_TEXT,"off".equals(subtitleLanguage));
            if(!"off".equals(subtitleLanguage)){if("auto".equals(subtitleLanguage))tracks.setPreferredTextLanguage(preferred==null||preferred.isEmpty()?Locale.getDefault().getLanguage():preferred);else tracks.setPreferredTextLanguage(subtitleLanguage);tracks.setSelectUndeterminedTextLanguage(true);}
            player.setTrackSelectionParameters(tracks.build());
            player.addListener(new Player.Listener(){
                @Override public void onPlaybackStateChanged(int state){
                    if(!active||gen!=generation)return;
                    if(state==Player.STATE_READY){firstReady=true;failed=false;overlay.setVisibility(View.GONE);if(pickerVisible)updateGuide();status.setText(playingWanted?playingLabel():"PAUSED");updatePlay();scheduleHide();}
                    else if(state==Player.STATE_BUFFERING){status.setText("BUFFERING");display(firstReady?"Buffering":"Connecting","Waiting for live stream…",true,false);}
                    else if(state==Player.STATE_ENDED){failure(gen);}
                }
                @Override public void onPlayWhenReadyChanged(boolean ready,int reason){if(!active||gen!=generation||failed)return;playingWanted=ready;updatePlay();if(!ready){status.setText("PAUSED");showChrome(true,false);}else scheduleHide();}
                @Override public void onIsPlayingChanged(boolean isPlaying){if(!active||gen!=generation)return;if(isPlaying){overlay.setVisibility(View.GONE);status.setText(playingLabel());scheduleHide();}}
                @Override public void onPlayerError(PlaybackException error){if(gen==generation)failure(gen);}
                @Override public void onVideoSizeChanged(VideoSize videoSize){if(gen==generation)resizeVideo(videoSize);}
                @Override public void onTracksChanged(Tracks tracks){if(gen==generation){String lang=selectedLanguage();audio.setContentDescription(lang.isEmpty()?"Audio language":"Audio language: "+lang);updateCc(tracks);}}
                @Override public void onCues(CueGroup group){if(gen==generation&&active)showCues(group.cues);}
            });
            player.setMediaItem(MediaItem.fromUri(Uri.parse(url)));player.prepare();player.play();
            handler.postDelayed(()->{if(active&&gen==generation&&!firstReady&&!failed)failure(gen);},30000);
        }catch(Throwable e){failure(gen);}
    }
    private void failure(long gen){
        if(!active||gen!=generation||failed)return;failed=true;chromeHandler.removeCallbacks(autoHide);release();
        if(index+1<streams.size()){display("Trying next source","The current stream could not start.",true,false);handler.postDelayed(()->{if(active&&gen==generation)connect(index+1);},700);}
        else{playingWanted=false;status.setText("UNAVAILABLE");updatePlay();display("Unable to play channel","The source may be offline, unsupported or unavailable. Try another source.",false,true);showChrome(true,false);}
    }
    private void display(String a,String b,boolean busy,boolean canRetry){overlay.setVisibility(pickerVisible?View.GONE:View.VISIBLE);if(pickerVisible&&pickerTitle!=null)pickerTitle.setText(title+" · "+a);message.setText(a);sub.setText(b);progress.setVisibility(busy?View.VISIBLE:View.GONE);retry.setVisibility(canRetry?View.VISIBLE:View.GONE);}
    private void resizeVideo(VideoSize size){
        if(size!=null&&size.width>0&&size.height>0)lastVideoSize=size;
        if(stage==null||surface==null)return;
        stage.post(()->{
            int w=stage.getWidth(),h=stage.getHeight();if(w<1||h<1)return;
            int pw=pickerVisible?previewSlot.getWidth():w,ph=pickerVisible?previewSlot.getHeight():h;
            if(pw<1||ph<1)return;
            VideoSize info=lastVideoSize;int[] dimensions=VideoSizing.dimensions(pw,ph,info==null?0:info.width,info==null?0:info.height,info==null?1:info.pixelWidthHeightRatio,pickerVisible?0:aspectMode);
            FrameLayout.LayoutParams p=new FrameLayout.LayoutParams(dimensions[0],dimensions[1],pickerVisible?Gravity.TOP|Gravity.LEFT:Gravity.CENTER);
            if(pickerVisible){int[] slot=new int[2],base=new int[2];previewSlot.getLocationOnScreen(slot);stage.getLocationOnScreen(base);p.leftMargin=slot[0]-base[0]+(pw-dimensions[0])/2;p.topMargin=slot[1]-base[1]+(ph-dimensions[1])/2;}
            FrameLayout.LayoutParams old=(FrameLayout.LayoutParams)surface.getLayoutParams();
            if(old.width!=p.width||old.height!=p.height||old.gravity!=p.gravity||old.leftMargin!=p.leftMargin||old.topMargin!=p.topMargin)surface.setLayoutParams(p);
        });
    }

    private void showDialog(AlertDialog dlg){
        chromeHandler.removeCallbacks(autoHide);activeDialog=dlg;
        dlg.setOnDismissListener(d->{if(activeDialog==dlg){activeDialog=null;immersive();scheduleHide();}});
        dlg.show();
    }
    private void chooseMore(){
        showDialog(new AlertDialog.Builder(this).setTitle("Playback options").setItems(new String[]{"Channel list","Reconnect","Open in another player"},(di,n)->{di.dismiss();if(n==0)showPicker(true);else if(n==1)connect(index);else external();}).setNegativeButton("Close",null).create());
    }
    private void chooseAspect(){
        String[] titles={"Fit · original proportions","Stretch · fill the entire display","Zoom · crop to fill"};
        showDialog(new AlertDialog.Builder(this).setTitle("Video size").setSingleChoiceItems(titles,aspectMode,(dlg,n)->{
            aspectMode=n;getSharedPreferences("channel_harbor",MODE_PRIVATE).edit().putInt("video_size_mode",n).apply();aspect.update(Glyph.SIZE,ASPECTS[n]);dlg.dismiss();resizeVideo(lastVideoSize);
        }).setNegativeButton("Cancel",null).create());
    }
    private void chooseSource(){
        String[] list=new String[streams.size()];for(int i=0;i<list.length;i++)list[i]="Source "+(i+1)+" · "+streams.get(i).getString("source","Public stream");
        showDialog(new AlertDialog.Builder(this).setTitle("Available streams").setSingleChoiceItems(list,index,(dlg,n)->{dlg.dismiss();connect(n);}).setNegativeButton("Cancel",null).create());
    }
    private String selectedLanguage(){
        if(player==null)return "";try{for(Tracks.Group g:player.getCurrentTracks().getGroups())if(g.getType()==C.TRACK_TYPE_AUDIO)for(int i=0;i<g.length;i++)if(g.isTrackSelected(i)){String l=g.getTrackFormat(i).language;return l==null||l.equals("und")?"":l;}}catch(Exception ignored){}return "";
    }
    private void chooseAudio(){
        if(player==null){Toast.makeText(this,"Audio options become available when the stream connects.",Toast.LENGTH_SHORT).show();return;}
        List<String> labels=new ArrayList<>();List<TrackSelectionOverride> choices=new ArrayList<>();int checked=-1;labels.add("Automatic · "+(languageName==null?"preferred language":languageName));choices.add(null);
        for(Tracks.Group g:player.getCurrentTracks().getGroups())if(g.getType()==C.TRACK_TYPE_AUDIO)for(int i=0;i<g.length;i++)if(g.isTrackSupported(i)){
            Format f=g.getTrackFormat(i);String lang=f.language==null||f.language.equals("und")?"Unspecified language":new Locale(f.language).getDisplayLanguage();labels.add(lang+(f.label==null?"":" · "+f.label));choices.add(new TrackSelectionOverride(g.getMediaTrackGroup(),i));if(g.isTrackSelected(i))checked=labels.size()-1;
        }
        showDialog(new AlertDialog.Builder(this).setTitle("Audio language").setSingleChoiceItems(labels.toArray(new String[0]),checked,(dlg,n)->{
            if(player!=null){TrackSelectionParameters.Builder b=player.getTrackSelectionParameters().buildUpon().clearOverridesOfType(C.TRACK_TYPE_AUDIO);if(choices.get(n)!=null)b.setOverrideForType(choices.get(n));else if(preferred!=null)b.setPreferredAudioLanguage(preferred);player.setTrackSelectionParameters(b.build());}dlg.dismiss();
        }).setNegativeButton("Close",null).create());
    }
    private void updateCc(Tracks tracks){
        boolean selected=false,available=false;for(Tracks.Group g:tracks.getGroups())if(g.getType()==C.TRACK_TYPE_TEXT)for(int i=0;i<g.length;i++){if(g.isTrackSupported(i))available=true;if(g.isTrackSelected(i))selected=true;}
        if(cc!=null){cc.update(Glyph.CC,selected?"CC on":"CC");cc.setContentDescription(selected?"Subtitles on":available?"Choose subtitles":"Subtitles unavailable");}
    }
    private void chooseSubtitles(){
        if(player==null){Toast.makeText(this,"Subtitle options become available when video connects.",Toast.LENGTH_SHORT).show();return;}
        List<String> labels=new ArrayList<>();List<TrackSelectionOverride> overrides=new ArrayList<>();List<String> languages=new ArrayList<>();
        labels.add("Off");overrides.add(null);languages.add("off");labels.add("Automatic · preferred language");overrides.add(null);languages.add("auto");int checked="off".equals(subtitleLanguage)?0:1;
        for(Tracks.Group group:player.getCurrentTracks().getGroups())if(group.getType()==C.TRACK_TYPE_TEXT)for(int i=0;i<group.length;i++)if(group.isTrackSupported(i)){
            Format f=group.getTrackFormat(i);String language=f.language==null||f.language.isEmpty()||"und".equals(f.language)?"auto":f.language;
            String name="auto".equals(language)?"Unspecified language":Locale.forLanguageTag(language.replace('_','-')).getDisplayLanguage();
            labels.add(name+(f.label==null||f.label.isEmpty()?"":" · "+f.label)+((f.selectionFlags&C.SELECTION_FLAG_FORCED)!=0?" · forced":""));overrides.add(new TrackSelectionOverride(group.getMediaTrackGroup(),i));languages.add(language);
            if(group.isTrackSelected(i))checked=labels.size()-1;
        }
        if(labels.size()==2){showDialog(new AlertDialog.Builder(this).setTitle("Subtitles").setMessage("This stream does not currently offer a supported subtitle track. Try a different source, if available.").setPositiveButton("Close",null).create());return;}
        showDialog(new AlertDialog.Builder(this).setTitle("Subtitles / CC").setSingleChoiceItems(labels.toArray(new String[0]),checked,(dlg,n)->{
            subtitleLanguage=languages.get(n);getSharedPreferences("channel_harbor",MODE_PRIVATE).edit().putString("subtitle_language",subtitleLanguage).apply();
            if(player!=null){TrackSelectionParameters.Builder b=player.getTrackSelectionParameters().buildUpon().clearOverridesOfType(C.TRACK_TYPE_TEXT).setTrackTypeDisabled(C.TRACK_TYPE_TEXT,n==0);
                if(n>0){b.setPreferredTextLanguage("auto".equals(subtitleLanguage)?(preferred==null||preferred.isEmpty()?Locale.getDefault().getLanguage():preferred):subtitleLanguage).setSelectUndeterminedTextLanguage(true);
                    if(overrides.get(n)!=null)b.setOverrideForType(overrides.get(n));}
                player.setTrackSelectionParameters(b.build());showCues(Collections.emptyList());
            }dlg.dismiss();
        }).setNegativeButton("Close",null).create());
    }
    private void showCues(List<Cue> cues){
        if(captionText==null||captionImages==null)return;
        android.text.SpannableStringBuilder words=new android.text.SpannableStringBuilder();ArrayList<Cue> bitmaps=new ArrayList<>();
        if(!"off".equals(subtitleLanguage))for(Cue cue:cues){if(cue.text!=null&&cue.text.length()>0){if(words.length()>0)words.append("\n");words.append(cue.text);}if(cue.bitmap!=null)bitmaps.add(cue);}
        captionText.setText(words);captionText.setVisibility(words.length()>0?View.VISIBLE:View.GONE);captionImages.cues=bitmaps;captionImages.invalidate();
    }
    private final class CaptionImages extends View{
        List<Cue> cues=Collections.emptyList();final Paint paint=new Paint(Paint.FILTER_BITMAP_FLAG);
        CaptionImages(){super(PlayerActivity.this);setFocusable(false);}
        @Override protected void onDraw(Canvas c){super.onDraw(c);int w=getWidth(),h=getHeight();if(w<=0||h<=0)return;
            for(Cue cue:cues){Bitmap b=cue.bitmap;if(b==null||b.isRecycled())continue;float bw=cue.size==Cue.DIMEN_UNSET?Math.min(w,b.getWidth()):w*cue.size;
                float bh=cue.bitmapHeight==Cue.DIMEN_UNSET?bw*b.getHeight()/Math.max(1,b.getWidth()):h*cue.bitmapHeight;
                float x=cue.position==Cue.DIMEN_UNSET?w/2f:w*cue.position;float y=cue.line==Cue.DIMEN_UNSET?h*0.91f:h*cue.line;
                x-=bw*(cue.positionAnchor==Cue.ANCHOR_TYPE_START?0:cue.positionAnchor==Cue.ANCHOR_TYPE_END?1:0.5f);
                y-=bh*(cue.lineAnchor==Cue.ANCHOR_TYPE_START?0:cue.lineAnchor==Cue.ANCHOR_TYPE_MIDDLE?0.5f:1);
                x=Math.max(0,Math.min(x,w-bw));y=Math.max(0,Math.min(y,h-bh));c.drawBitmap(b,null,new RectF(x,y,x+bw,y+bh),paint);}
        }
    }
    private void buildPicker(){
        picker=vertical(this);picker.setBackgroundColor(Color.TRANSPARENT);picker.setVisibility(View.GONE);
        LinearLayout previewRow=horizontal(this);previewRow.setGravity(Gravity.CENTER_VERTICAL);
        previewSlot=new FrameLayout(this);previewSlot.setFocusable(true);previewSlot.setClickable(true);
        previewSlot.setContentDescription("Return to full screen");previewSlot.setOnClickListener(v->showPicker(false));
        StateListDrawable focus=new StateListDrawable();focus.addState(new int[]{android.R.attr.state_focused},outline(this,Color.TRANSPARENT,ACCENT,7));focus.addState(new int[]{},outline(this,Color.TRANSPARENT,LINE,7));previewSlot.setForeground(focus);
        previewRow.addView(previewSlot,new LinearLayout.LayoutParams(0,-1,0.43f));
        LinearLayout nowNext=vertical(this);nowNext.setGravity(Gravity.CENTER_VERTICAL);nowNext.setPadding(d(16),d(6),d(14),d(6));nowNext.setBackgroundColor(BG);
        pickerTitle=t(title,19,ACCENT,true);pickerTitle.setMaxLines(1);pickerTitle.setEllipsize(TextUtils.TruncateAt.END);nowNext.addView(pickerTitle);
        space(this,nowNext,6);nowText=t("NOW · Guide not available",14,TEXT,true);nowText.setMaxLines(2);nowNext.addView(nowText);space(this,nowNext,5);nextText=t("NEXT · Guide not available",13,MUTED,false);nextText.setMaxLines(2);nowNext.addView(nextText);
        previewRow.addView(nowNext,new LinearLayout.LayoutParams(0,-1,0.57f));picker.addView(previewRow,new LinearLayout.LayoutParams(-1,0,0.45f));
        LinearLayout below=vertical(this);below.setBackgroundColor(BG);below.setPadding(d(12),d(6),d(12),d(4));
        LinearLayout bar=horizontal(this);TextView heading=t("Channels",16,TEXT,true);bar.addView(heading,weighted(-2));TextView full=button(this,"Full screen",false);full.setOnClickListener(v->showPicker(false));bar.addView(full,lp(-2,d(35)));below.addView(bar);
        channelList=new ListView(this);channelList.setDivider(null);channelList.setSelector(outline(this,0x25b9f269,ACCENT,8));channelList.setDrawSelectorOnTop(true);channelList.setItemsCanFocus(false);channelRows=new ChannelRows();channelList.setAdapter(channelRows);
        channelList.setOnItemClickListener((parent,v,pos,id)->{if(pos>=0&&pos<channels.size()){PlaylistParser.Channel c=channels.get(pos);if(current!=c){selectStream(c);channelTitle.setText(title);channelGroup.setText(c.groupLine());channelRows.notifyDataSetChanged();connect(0);}updateGuide();}});
        below.addView(channelList,new LinearLayout.LayoutParams(-1,0,1));picker.addView(below,new LinearLayout.LayoutParams(-1,0,0.55f));
        stage.addView(picker,new FrameLayout.LayoutParams(-1,-1));
        previewSlot.addOnLayoutChangeListener((v,l,t,r,b,ol,ot,or,ob)->{if(pickerVisible)resizeVideo(lastVideoSize);});
    }
    private final Runnable guideTicker=new Runnable(){public void run(){if(pickerVisible&&active){updateGuide();chromeHandler.postDelayed(this,60000);}}};
    private void showPicker(boolean show){
        if(picker==null||pickerVisible==show||current==null)return;
        pickerVisible=show;picker.setVisibility(show?View.VISIBLE:View.GONE);captions.setVisibility(show?View.GONE:View.VISIBLE);
        if(show){showChrome(false,false);overlay.setVisibility(View.GONE);int pos=Math.max(0,channels.indexOf(current));channelList.requestFocus();channelList.setSelection(pos);updateGuide();chromeHandler.removeCallbacks(guideTicker);chromeHandler.postDelayed(guideTicker,60000);}
        else{chromeHandler.removeCallbacks(guideTicker);stage.requestFocus();if(failed)overlay.setVisibility(View.VISIBLE);else if(!firstReady)overlay.setVisibility(View.VISIBLE);}
        resizeVideo(lastVideoSize);
    }
    private String prog(Guide.Programme p,String prefix){return p==null?prefix+" · No guide listing":prefix+"  "+android.text.format.DateFormat.getTimeFormat(this).format(new Date(p.start))+"  "+p.title;}
    private void updateGuide(){
        if(!pickerVisible||current==null)return;
        pickerTitle.setText(title+(failed?" · Unavailable":firstReady?" · Live":" · Connecting"));
        Guide.Schedule schedule=guide.schedule(current);long time=System.currentTimeMillis();nowText.setText(prog(schedule==null?null:schedule.now(time),"NOW"));nextText.setText(prog(schedule==null?null:schedule.next(time),"NEXT"));channelRows.notifyDataSetChanged();
        guide.ensure(this,current,()->{if(!isDestroyed()&&pickerVisible){Guide.Schedule found=guide.schedule(current);long stamp=System.currentTimeMillis();nowText.setText(prog(found==null?null:found.now(stamp),"NOW"));nextText.setText(prog(found==null?null:found.next(stamp),"NEXT"));channelRows.notifyDataSetChanged();}});
    }
    private class ChannelRows extends BaseAdapter {
        public int getCount(){return channels.size();}public Object getItem(int p){return channels.get(p);}public long getItemId(int p){return p;}
        public View getView(int p,View convert,ViewGroup parent){
            PlaylistParser.Channel c=channels.get(p);LinearLayout row=horizontal(PlayerActivity.this);row.setPadding(d(5),d(4),d(5),d(4));row.setBackground(shape(PlayerActivity.this,c==current?0xff253a30:SURFACE,8));
            FrameLayout icon=new FrameLayout(PlayerActivity.this);icon.setBackground(shape(PlayerActivity.this,0xff253642,7));TextView initials=t(c.name.isEmpty()?"TV":c.name.substring(0,Math.min(2,c.name.length())).toUpperCase(Locale.ROOT),14,ACCENT,true);initials.setGravity(Gravity.CENTER);icon.addView(initials,new FrameLayout.LayoutParams(-1,-1));
            ImageView image=new ImageView(PlayerActivity.this);image.setScaleType(ImageView.ScaleType.FIT_CENTER);icon.addView(image,new FrameLayout.LayoutParams(-1,-1));row.addView(icon,lp(d(52),d(48)));logos.load(PlayerActivity.this,c.logo,image,initials);
            LinearLayout name=vertical(PlayerActivity.this);TextView label=t((c==current?"●  ":"")+c.name,14,c==current?ACCENT:TEXT,true);label.setSingleLine(true);label.setEllipsize(TextUtils.TruncateAt.END);name.addView(label);TextView detail=t(c.groupLine(),11,MUTED,false);detail.setSingleLine(true);name.addView(detail);row.addView(name,new LinearLayout.LayoutParams(0,-2,0.42f));margin(PlayerActivity.this,name,9,0,8,0);
            LinearLayout guideText=vertical(PlayerActivity.this);Guide.Schedule s=guide.schedule(c);long time=System.currentTimeMillis();TextView n=t(prog(s==null?null:s.now(time),"NOW"),12,TEXT,false);n.setSingleLine(true);n.setEllipsize(TextUtils.TruncateAt.END);TextView x=t(prog(s==null?null:s.next(time),"NEXT"),11,MUTED,false);x.setSingleLine(true);x.setEllipsize(TextUtils.TruncateAt.END);guideText.addView(n);guideText.addView(x);row.addView(guideText,new LinearLayout.LayoutParams(0,-2,0.58f));return row;
        }
    }
    @Override protected void onDestroy(){guide.close();logos.close();chromeHandler.removeCallbacksAndMessages(null);super.onDestroy();}
    private void external(){
        try{Intent i=new Intent(Intent.ACTION_VIEW);i.setDataAndType(Uri.parse(streams.get(index).getString("url")),"video/*");startActivity(Intent.createChooser(i,"Choose an installed player"));}catch(Exception e){Toast.makeText(this,"No compatible external player installed.",Toast.LENGTH_LONG).show();}
    }
}
