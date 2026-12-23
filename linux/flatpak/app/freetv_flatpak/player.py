"""GStreamer live-player backend with a GTK4 memory-texture video output."""
import threading
import gi
gi.require_version("Gdk","4.0")
gi.require_version("Gst","1.0")
gi.require_version("GstVideo","1.0")
from gi.repository import Gdk, GLib, Gst, GstVideo
from .catalogue import LANG_CODES, web_url

Gst.init(None)
VIDEO_SINK = (
    "videoconvert ! videoscale ! "
    "video/x-raw,format=RGBA,pixel-aspect-ratio=1/1,width=(int)[1,1920],height=(int)[1,1080] ! "
    "appsink name=freetvsink emit-signals=true max-buffers=1 drop=true sync=true"
)
TEXT_FLAG = 4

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
        if stride<info.width*4 or offset<0 or offset+stride*info.height>mapped.size:
            return None
        pixels=bytes(mapped.data[offset:offset+stride*info.height])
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
        self.channel=None
    def start(self,channel,language):
        if not web_url(channel.url):
            self.status_cb("This stream address is invalid.");return
        self.stop()
        self.channel=channel;self.selected_language=language;self.audio_preferred=False
        self.generation+=1;generation=self.generation;self.paused=False
        try:
            p=Gst.ElementFactory.make("playbin","freetv-player")
            if p is None:
                raise RuntimeError("GStreamer playback plugins missing")
            sink,appsink=make_video_sink()
            p.set_property("video-sink",sink)
            p.set_property("uri",channel.url)
            p.set_property("volume",0.8)
            p.set_property("flags",int(p.get_property("flags"))&~TEXT_FLAG)
            p.connect("source-setup",self._source_setup)
            appsink.connect("new-sample",self._new_sample,generation)
            self.pipeline=p
            self.bus=p.get_bus();self.bus.add_signal_watch()
            self.watch_id=self.bus.connect("message",self._message,generation)
            self.status_cb("Connecting…")
            if p.set_state(Gst.State.PLAYING)==Gst.StateChangeReturn.FAILURE:
                raise RuntimeError("Playback could not start")
            GLib.timeout_add(1000,self.prefer_audio,generation)
        except (GLib.Error,RuntimeError,TypeError,ValueError):
            self.stop()
            self.status_cb("Could not start playback. Try another channel.")
    def _source_setup(self,p,source):
        if self.channel and source.find_property("user-agent") and self.channel.headers.get("User-Agent"):
            source.set_property("user-agent",self.channel.headers["User-Agent"])
    def _new_sample(self,sink,generation):
        sample=sink.emit("pull-sample")
        if sample is None:return Gst.FlowReturn.EOS
        with self.lock:
            if generation!=self.generation or self.pending:return Gst.FlowReturn.OK
            self.pending=True
        try:
            data=sample_pixels(sample)
        except (GLib.Error,ValueError,TypeError):
            data=None
        GLib.idle_add(self._show_frame,generation,data)
        return Gst.FlowReturn.OK
    def _show_frame(self,generation,data):
        if generation==self.generation:
            with self.lock:self.pending=False
            if data:
                try:self.frame_cb(create_texture(data))
                except (GLib.Error,ValueError,TypeError):pass
        return False
    def _message(self,bus,msg,generation):
        if generation!=self.generation or not self.pipeline:return
        if msg.type==Gst.MessageType.ERROR:
            error,_=msg.parse_error()
            # Report the error domain and code instead of stream URLs or credentials.
            code=str(error.code)
            self.stop();self.status_cb("Playback failed (GStreamer error "+code+"). Try another channel.")
        elif msg.type==Gst.MessageType.EOS:
            self.stop();self.status_cb("Stream ended. Select Play to reconnect.")
        elif msg.type==Gst.MessageType.STATE_CHANGED and msg.src==self.pipeline:
            _,new,_=msg.parse_state_changed()
            if new==Gst.State.PLAYING:self.status_cb("Playing live")
            elif new==Gst.State.PAUSED and self.paused:self.status_cb("Paused")
        elif msg.type==Gst.MessageType.BUFFERING:
            percent=msg.parse_buffering()
            if not self.paused and percent<100:self.status_cb("Buffering "+str(percent)+"%")
            elif not self.paused:self.status_cb("Playing live")
    def prefer_audio(self,generation):
        p=self.pipeline
        if generation!=self.generation or p is None or self.audio_preferred:return False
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
        self.pipeline.set_state(Gst.State.PAUSED if self.paused else Gst.State.PLAYING)
    def cycle_audio(self):
        p=self.pipeline
        if p is None:return "No active stream"
        n=p.get_property("n-audio")
        if not n:return "No audio tracks listed"
        self.audio_preferred=True
        i=(p.get_property("current-audio")+1)%n
        p.set_property("current-audio",i)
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
            p.set_property("flags",flags&~TEXT_FLAG);return "Subtitles off"
        p.set_property("flags",flags|TEXT_FLAG)
        p.set_property("current-text",next_track)
        return f"Subtitles {next_track+1}/{n}"
    def volume(self,value):
        if self.pipeline:self.pipeline.set_property("volume",value)
    def stop(self):
        self.generation+=1
        with self.lock:self.pending=False
        if self.bus:
            if self.watch_id:self.bus.disconnect(self.watch_id)
            self.bus.remove_signal_watch()
        if self.pipeline:self.pipeline.set_state(Gst.State.NULL)
        self.pipeline=self.bus=self.watch_id=None;self.paused=False
        self.frame_cb(None)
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
