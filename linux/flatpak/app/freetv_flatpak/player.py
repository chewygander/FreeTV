"""GStreamer live-player backend with a GTK4 memory-texture video output."""
import threading
import time
import gi
gi.require_version("Gdk","4.0")
gi.require_version("Gst","1.0")
gi.require_version("GstVideo","1.0")
from gi.repository import Gdk, GLib, Gst, GstVideo
from .catalogue import LANG_CODES, web_url
from .recovery import Recovery, MAX_RETRIES

Gst.init(None)
VIDEO_SINK = (
    "videoconvert ! videoscale ! "
    "video/x-raw,format=RGBA,pixel-aspect-ratio=1/1,width=(int)[1,1920],height=(int)[1,1080] ! "
    "appsink name=freetvsink emit-signals=true max-buffers=1 drop=true wait-on-eos=false sync=true"
)
TEXT_FLAG = 4
BUFFERING_FLAG = 0x100
SOFTWARE_FLAG = 0x1000  # GstPlayFlags.force-sw-decoders (playbin, not playbin3)

def make_video_sink():
    sink_bin=Gst.parse_bin_from_description(VIDEO_SINK,True)
    appsink=sink_bin.get_by_name("freetvsink")
    if appsink is None:
        raise RuntimeError("GStreamer appsink not available")
    return sink_bin, appsink

def sample_pixels(sample):
    caps=sample.get_caps()
    info=GstVideo.VideoInfo.new_from_caps(caps)
    if info is None or info.width<=0 or info.height<=0:
        return None
    buf=sample.get_buffer()
    meta=getattr(GstVideo,"buffer_get_video_meta",lambda _:None)(buf)
    stride=int(meta.stride[0] if meta else info.stride[0])
    offset=int(meta.offset[0] if meta else info.offset[0])
    ok,mapped=buf.map(Gst.MapFlags.READ)
    if not ok:
        return None
    try:
        row_bytes=info.width*4
        last=offset+stride*(info.height-1)
        if abs(stride)<row_bytes or min(offset,last)<0 or max(offset,last)+row_bytes>mapped.size:
            return None
        # Some decoder buffers omit padding after the final row or use a negative stride.
        # Pack the visible RGBA pixels into a contiguous memory texture.
        raw=memoryview(mapped.data)
        if stride==row_bytes:
            pixels=bytes(raw[offset:offset+row_bytes*info.height])
        else:
            pixels=b"".join(raw[offset+y*stride:offset+y*stride+row_bytes] for y in range(info.height))
        raw.release()
        stride=row_bytes
    finally:
        buf.unmap(mapped)
    return info.width,info.height,stride,pixels

def create_texture(frame):
    w,h,stride,pixels=frame
    return Gdk.MemoryTexture.new(w,h,Gdk.MemoryFormat.R8G8B8A8,GLib.Bytes.new(pixels),stride)

class LivePlayer:
    def __init__(self, frame_cb, status_cb):
        self.frame_cb=frame_cb;self.status_cb=status_cb
        self.pipeline=None;self.bus=None;self.watch_id=None
        self.generation=0;self.lock=threading.Lock();self.pending=False
        self.paused=False;self.selected_language="";self.audio_preferred=False
        self.channel=None;self.recovery=Recovery();self.retry_id=None;self.watchdog_id=None
        self.is_live=False;self.is_playing=False;self.buffering=False;self.live_buffering=False
        self.volume_level=0.8;self.audio_track=None;self.subtitle_track=None
    def start(self,channel,language,software=False):
        if not web_url(channel.url):
            self.status_cb("This stream address is invalid.");return
        self.stop()
        self.channel=channel;self.selected_language=language
        self.recovery=Recovery(software=software)
        self.audio_track=None;self.subtitle_track=None
        self.watchdog_id=GLib.timeout_add_seconds(1,self._watchdog)
        self._connect()
    def reconnect(self,software=False):
        if self.channel is None:return
        if self.retry_id is not None:
            GLib.source_remove(self.retry_id);self.retry_id=None
        self._dispose_pipeline()
        self.recovery=Recovery(software=software)
        self._connect()
    def _connect(self):
        self.generation+=1;generation=self.generation
        self.paused=False;self.audio_preferred=False
        self.is_live=False;self.is_playing=False;self.buffering=False;self.live_buffering=False
        self.recovery.begin(time.monotonic())
        try:
            p=Gst.ElementFactory.make("playbin","freetv-player")
            if p is None:
                raise RuntimeError("GStreamer playback plugins missing")
            self.pipeline=p
            sink,appsink=make_video_sink()
            p.set_property("video-sink",sink)
            p.set_property("uri",self.channel.url)
            p.set_property("volume",self.volume_level)
            flags=(int(p.get_property("flags"))&~TEXT_FLAG)|BUFFERING_FLAG
            if self.recovery.software:flags|=SOFTWARE_FLAG
            if self.subtitle_track is not None:flags|=TEXT_FLAG
            p.set_property("flags",flags)
            p.set_property("buffer-duration",3*Gst.SECOND)
            p.connect("source-setup",self._source_setup,self.channel.headers.copy())
            appsink.connect("new-sample",self._new_sample,generation)
            self.bus=p.get_bus();self.bus.add_signal_watch()
            self.watch_id=self.bus.connect("message",self._message,generation)
            mode=" · software decoder" if self.recovery.software else ""
            self.status_cb("Connecting…"+mode)
            result=p.set_state(Gst.State.PAUSED)
            self.is_live=result==Gst.StateChangeReturn.NO_PREROLL
            if result==Gst.StateChangeReturn.FAILURE:
                raise RuntimeError("Playback could not start")
            result=p.set_state(Gst.State.PLAYING)
            self.is_live |= result==Gst.StateChangeReturn.NO_PREROLL
            if result==Gst.StateChangeReturn.FAILURE:
                raise RuntimeError("Playback could not start")
            GLib.timeout_add(1000,self.prefer_audio,generation)
        except (GLib.Error,RuntimeError,TypeError,ValueError):
            self._recover("Could not start playback")
    def _source_setup(self,p,source,headers):
        if source.find_property("user-agent") and headers.get("User-Agent"):
            source.set_property("user-agent",headers["User-Agent"])
        factory=source.get_factory()
        if factory and factory.get_name()=="souphttpsrc" and source.find_property("timeout"):
            source.set_property("timeout",15)
    def _new_sample(self,sink,generation):
        sample=sink.emit("pull-sample")
        if sample is None:return Gst.FlowReturn.EOS
        with self.lock:
            if generation!=self.generation or self.pending:return Gst.FlowReturn.OK
            self.pending=True
        try:
            data=sample_pixels(sample)
        except Exception:
            # A bad buffer must not leave frame delivery permanently locked.
            data=None
        GLib.idle_add(self._show_frame,generation,data)
        return Gst.FlowReturn.OK
    def _show_frame(self,generation,data):
        if generation==self.generation:
            try:
                if data:
                    self.frame_cb(create_texture(data))
                    self.recovery.frame(time.monotonic())
            except (GLib.Error,ValueError,TypeError,RuntimeError):
                pass
            finally:
                with self.lock:self.pending=False
        return False
    def _watchdog(self):
        if self.pipeline is None:return True
        video=self.pipeline.get_property("n-video")>0
        now=time.monotonic()
        if self.is_playing and not self.paused and not self.buffering:self.recovery.playing(now)
        problem=self.recovery.problem(now,video,self.is_playing,self.paused)
        if problem:self._recover(problem)
        return True
    def _recover(self,reason):
        if self.channel is None or self.retry_id is not None:return
        paused=self.paused
        self._dispose_pipeline()
        delay=None if paused else self.recovery.retry()
        if delay is None:
            self.status_cb(reason+" · Select Reconnect to try again.")
            return
        self.status_cb(f"{reason} · Reconnecting ({self.recovery.retries}/{MAX_RETRIES})…")
        generation=self.generation
        self.retry_id=GLib.timeout_add_seconds(delay,self._retry,generation)
    def _retry(self,generation):
        self.retry_id=None
        if self.channel is not None and generation==self.generation:self._connect()
        return False
    def _live_status(self):
        return "Playing live · software" if self.recovery.software else "Playing live"
    def _message(self,bus,msg,generation):
        if generation!=self.generation or not self.pipeline:return
        if msg.type==Gst.MessageType.ERROR:
            error,_=msg.parse_error()
            # Diagnostic domain/code only: no URL, credentials or raw debug text.
            self._recover(f"GStreamer {error.domain} ({error.code})")
        elif msg.type==Gst.MessageType.EOS:
            self._recover("Stream ended")
        elif msg.type==Gst.MessageType.STATE_CHANGED and msg.src==self.pipeline:
            _,new,_=msg.parse_state_changed()
            self.is_playing=new==Gst.State.PLAYING
            if self.is_playing:
                self.recovery.playing(time.monotonic())
                if not self.paused and not self.buffering:self.status_cb(self._live_status())
            elif new==Gst.State.PAUSED and self.paused:self.status_cb("Paused")
        elif msg.type==Gst.MessageType.BUFFERING:
            percent=msg.parse_buffering()
            mode,*_=msg.parse_buffering_stats()
            self.live_buffering=self.is_live or mode==Gst.BufferingMode.LIVE
            was=self.buffering;self.buffering=percent<100
            self.recovery.buffering(self.buffering,time.monotonic())
            if not self.paused:
                if not self.live_buffering and was!=self.buffering:
                    self.pipeline.set_state(Gst.State.PAUSED if self.buffering else Gst.State.PLAYING)
                self.status_cb(f"Buffering {percent}%" if self.buffering else self._live_status())
        elif msg.type==Gst.MessageType.CLOCK_LOST and not self.paused and not self.buffering:
            self.pipeline.set_state(Gst.State.PAUSED)
            self.pipeline.set_state(Gst.State.PLAYING)
        elif msg.type==Gst.MessageType.LATENCY:
            self.pipeline.recalculate_latency()
    def prefer_audio(self,generation):
        p=self.pipeline
        if generation!=self.generation or p is None or self.audio_preferred:return False
        if time.monotonic()-self.recovery.started>40:return False
        if self.subtitle_track is not None and p.get_property("n-text")>self.subtitle_track:
            p.set_property("current-text",self.subtitle_track)
        if self.audio_track is not None and p.get_property("n-audio")>self.audio_track:
            p.set_property("current-audio",self.audio_track);self.audio_preferred=True;return False
        wanted=set(LANG_CODES.get(self.selected_language,"").split(","))
        count=p.get_property("n-audio")
        if not wanted or wanted=={""}:return False
        if count<=0:return True
        for i in range(count):
            tags=p.emit("get-audio-tags",i)
            if tags:
                ok,code=tags.get_string(Gst.TAG_LANGUAGE_CODE)
                if ok and code.lower() in wanted:
                    p.set_property("current-audio",i);break
        self.audio_preferred=True
        return False
    def toggle_pause(self):
        if not self.pipeline:return
        self.paused=not self.paused
        if not self.paused:
            self.recovery.begin(time.monotonic())
            if self.buffering:self.recovery.buffering(True,time.monotonic())
        self.pipeline.set_state(Gst.State.PAUSED if self.paused or (self.buffering and not self.live_buffering) else Gst.State.PLAYING)
    def cycle_audio(self):
        p=self.pipeline
        if p is None:return "No active stream"
        n=p.get_property("n-audio")
        if not n:return "No audio tracks listed"
        self.audio_preferred=True
        i=(p.get_property("current-audio")+1)%n
        p.set_property("current-audio",i)
        self.audio_track=i
        tags=p.emit("get-audio-tags",i)
        code=""
        if tags:
            ok,code=tags.get_string(Gst.TAG_LANGUAGE_CODE)
            if not ok:code=""
        return f"Audio {i+1}/{n}"+(f" · {code}" if code else "")
    def cycle_subs(self):
        p=self.pipeline
        if p is None:return "No active stream"
        n=p.get_property("n-text")
        if not n:return "No subtitle tracks listed"
        flags=int(p.get_property("flags"))
        current=p.get_property("current-text") if flags&TEXT_FLAG else -1
        next_track=current+1
        if next_track>=n:
            p.set_property("flags",flags&~TEXT_FLAG);self.subtitle_track=None;return "Subtitles off"
        p.set_property("flags",flags|TEXT_FLAG)
        p.set_property("current-text",next_track)
        self.subtitle_track=next_track
        return f"Subtitles {next_track+1}/{n}"
    def volume(self,value):
        self.volume_level=value
        if self.pipeline:self.pipeline.set_property("volume",value)
    def _dispose_pipeline(self):
        self.generation+=1
        with self.lock:self.pending=False
        if self.bus:
            if self.watch_id:self.bus.disconnect(self.watch_id)
            self.bus.remove_signal_watch()
        if self.pipeline:self.pipeline.set_state(Gst.State.NULL)
        self.pipeline=self.bus=self.watch_id=None;self.paused=False
        self.is_playing=False;self.buffering=False;self.live_buffering=False
        self.frame_cb(None)
    def stop(self):
        if self.retry_id is not None:
            GLib.source_remove(self.retry_id);self.retry_id=None
        if self.watchdog_id is not None:
            GLib.source_remove(self.watchdog_id);self.watchdog_id=None
        self.channel=None
        self._dispose_pipeline()
    def close(self):
        self.stop()

def self_test():
    # Tests run in the finished Flatpak against its own GStreamer runtime.
    for plugin in ("playbin","videotestsrc","videoconvert","videoscale","appsink"):
        assert Gst.ElementFactory.find(plugin),plugin+" missing"
    playbin=Gst.ElementFactory.make("playbin")
    video_sink,_=make_video_sink()
    playbin.set_property("video-sink",video_sink)
    playbin.set_property("flags",int(playbin.get_property("flags"))&~TEXT_FLAG)
    pipe=Gst.parse_launch("videotestsrc num-buffers=1 ! videoconvert ! video/x-raw,format=RGBA,width=320,height=180 ! appsink name=sink sync=false")
    sink=pipe.get_by_name("sink")
    pipe.set_state(Gst.State.PLAYING)
    try:
        sample=sink.emit("try-pull-sample",5*Gst.SECOND)
        assert sample is not None,"No synthetic video frame received"
        pixels=sample_pixels(sample);assert pixels and pixels[:2]==(320,180)
        tex=create_texture(pixels);assert tex.get_width()==320
        print("GStreamer synthetic video frame and GTK texture verified.")
        print("HLS demuxer:",bool(Gst.ElementFactory.find("hlsdemux2") or Gst.ElementFactory.find("hlsdemux")))
        print("H264 decoder:",bool(Gst.ElementFactory.find("avdec_h264") or Gst.ElementFactory.find("openh264dec")))
    finally:
        pipe.set_state(Gst.State.NULL)

    # Real sink + streaming-thread callbacks across multiple frames instead of a single still.
    frames=[]
    player=LivePlayer(lambda texture:frames.append(texture) if texture is not None else None,lambda _:None)
    pipeline=Gst.Pipeline.new("frame-test")
    source=Gst.ElementFactory.make("videotestsrc")
    source.set_property("is-live",True)
    source.set_property("num-buffers",30)
    capsfilter=Gst.ElementFactory.make("capsfilter")
    capsfilter.set_property("caps",Gst.Caps.from_string("video/x-raw,width=320,height=180,framerate=15/1"))
    output,sink=make_video_sink()
    for element in (source,capsfilter,output):pipeline.add(element)
    assert source.link(capsfilter) and capsfilter.link(output)
    sink.connect("new-sample",player._new_sample,player.generation)
    context=GLib.MainContext.default()
    pipeline.set_state(Gst.State.PLAYING)
    try:
        deadline=time.monotonic()+8
        while len(frames)<5 and time.monotonic()<deadline:
            while context.pending():context.iteration(False)
            time.sleep(0.01)
        assert len(frames)>=5,"Video frames did not continue updating"
        assert player.recovery.last_frame is not None
        old_generation=player.generation
        player.generation+=1
        before=len(frames)
        player._show_frame(old_generation,(1,1,4,b"\x00"*4))
        assert len(frames)==before,"Stale video frame crossed a channel change"
        print("Continuous GTK video frame delivery and generation guard verified.")
    finally:
        pipeline.set_state(Gst.State.NULL)
        player.close()
