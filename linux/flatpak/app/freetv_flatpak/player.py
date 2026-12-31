"""Embedded libmpv + GTK4 GLArea, with no external player process."""
import ctypes as C
import locale
import threading
import time

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, GLib
from .catalogue import LANG_CODES, web_url
from .recovery import Recovery, MAX_RETRIES
from .decode import mode_id, decoder_options, decoder_label, gpu_required, is_software_gl, LOW_POWER_RENDER, render_options, video_stats, is_native, is_direct_embedded, native_stats
from .mpv_locale import create_mpv_handle, use_non_c_test_locale

P=C.c_void_p
I=C.c_int
S=C.c_char_p
U=C.c_uint64
class Param(C.Structure):
    _fields_=[("type",I),("data",P)]
class Event(C.Structure):
    _fields_=[("event_id",I),("error",I),("reply_userdata",U),("data",P)]
class Property(C.Structure):
    _fields_=[("name",S),("format",I),("data",P)]
class EndFile(C.Structure):
    _fields_=[("reason",I),("error",I),("playlist_entry_id",C.c_int64)]
GetProc=C.CFUNCTYPE(P,P,S)
Update=C.CFUNCTYPE(None,P)
class GLInit(C.Structure):
    _fields_=[("get_proc_address",GetProc),("get_proc_address_ctx",P)]
class FBO(C.Structure):
    _fields_=[("fbo",I),("w",I),("h",I),("internal_format",I)]

def bind(library,name,result,*args):
    f=getattr(library,name);f.restype=result;f.argtypes=args
    return f

class MPV:
    def __init__(self):
        self.lib=C.CDLL("libmpv.so.2")
        signatures={
            "mpv_create":(P,), "mpv_initialize":(I,P),
            "mpv_set_option_string":(I,P,S,S), "mpv_set_property_string":(I,P,S,S),
            "mpv_get_property_string":(P,P,S), "mpv_free":(None,P),
            "mpv_command_async":(I,P,U,C.POINTER(S)),
            "mpv_wait_event":(C.POINTER(Event),P,C.c_double),
            "mpv_observe_property":(I,P,U,S,I),
            "mpv_error_string":(S,I), "mpv_terminate_destroy":(None,P),
            "mpv_render_context_create":(I,C.POINTER(P),P,C.POINTER(Param)),
            "mpv_render_context_set_update_callback":(None,P,Update,P),
            "mpv_render_context_update":(U,P),
            "mpv_render_context_render":(I,P,C.POINTER(Param)),
            "mpv_render_context_free":(None,P)
        }
        for name,(ret,*args) in signatures.items():
            setattr(self,name,bind(self.lib,name,ret,*args))
    def check(self,r):
        if r<0:raise RuntimeError(self.mpv_error_string(r).decode(errors="replace"))
    def core(self,options):
        h=create_mpv_handle(self.mpv_create)
        if not h:raise RuntimeError("Could not create MPV (numeric locale: "+locale.setlocale(locale.LC_NUMERIC)+")")
        try:
            for k,v in options.items():
                result=self.mpv_set_option_string(h,k.encode(),str(v).encode())
                if result<0:raise RuntimeError(f"MPV option {k}: {self.mpv_error_string(result).decode()}")
            self.check(self.mpv_initialize(h))
        except Exception:
            self.mpv_terminate_destroy(h);raise
        return h
    def set(self,h,k,v):
        return self.mpv_set_property_string(h,k.encode(),str(v).encode())
    def get(self,h,k,default=""):
        result=self.mpv_get_property_string(h,k.encode())
        if not result:return default
        try:return C.string_at(result).decode(errors="replace")
        finally:self.mpv_free(result)
    def command(self,h,*args):
        array=(S*(len(args)+1))(*(str(a).encode() for a in args),None)
        return self.mpv_command_async(h,0,array)

def params(*values):
    return (Param*(len(values)+1))(*(Param(k,C.cast(v,P)) for k,v in values),Param(0,None))

def video_area():
    area=Gtk.GLArea()
    area.set_auto_render(False);area.set_has_depth_buffer(False)
    area.set_required_version(3,2)
    area.set_hexpand(True);area.set_vexpand(True)
    return area

class LivePlayer:
    def __init__(self, area, frame_cb, status_cb, test=False):
        self.area=area;self.frame_cb=frame_cb;self.status_cb=status_cb;self.test=test
        self.api=None;self.core=None;self.context=P();self.render_lock=threading.Lock();self.render_pending=False;self.closed=False
        self.render_count=0;self.generation=0;self.channel=None;self.language=""
        self.active=False;self.loading=False;self.started=False;self.loaded=False;self.paused=False
        self.recovery=Recovery();self.retry_id=None;self.volume_level=0.8;self.fit="Fit"
        self.last_status="";self.has_video=False;self.frame_visible=False
        self.audio_selected=None;self.sub_selected="no";self.audio_preferred=False
        self.decoder_mode="auto";self.cpu_since=None;self.gl_renderer=""
        self.observed={};self.render_defaults={};self.render_low=False
        self.stats_at=0;self.stats_count=0;self.stats_text="";self.audio_probe=0
        self.native=False;self.direct_embedded=False;self.wl_display=None;self.native_pos="";self.native_pos_at=0
        self.update_cb=Update(lambda _:self._request_render())
        self.proc_cb=GetProc(self._get_proc)
        self.gl=None;self.egl=None
        area.connect("realize",self._realize);area.connect("unrealize",self._unrealize)
        area.connect("render",self._render)
        self.timer=GLib.timeout_add(50,self._tick)
    def _request_render(self):
        # Called from mpv's worker threads; coalesce pending GTK redraws.
        with self.render_lock:
            if self.closed or self.render_pending:return
            self.render_pending=True
        GLib.idle_add(self._queue_render,priority=GLib.PRIORITY_HIGH_IDLE)
    def _queue_render(self):
        with self.render_lock:self.render_pending=False
        if not self.closed and self.area.get_realized():
            self.area.queue_render()
        return False
    def _status(self,message):
        if message!=self.last_status:
            self.last_status=message;self.status_cb(message)
    def _get_proc(self,_,name):
        try:
            f=getattr(self.gl,name.decode(),None)
            if f is not None:return C.cast(f,P).value
            if self.egl:return self.egl.eglGetProcAddress(name)
        except Exception:pass
        return None
    def _realize(self,area):
        area.make_current()
        if area.get_error():
            self._status("OpenGL unavailable: "+str(area.get_error().code));return
        try:
            self.api=MPV()
            self.gl=C.CDLL("libGL.so.1")
            self.gl_get=bind(self.gl,"glGetIntegerv",None,C.c_uint,C.POINTER(I))
            self.gl_clear_color=bind(self.gl,"glClearColor",None,*([C.c_float]*4))
            self.gl_clear=bind(self.gl,"glClear",None,C.c_uint)
            gl_string=bind(self.gl,"glGetString",S,C.c_uint)
            self.gl_renderer=(gl_string(0x1F01) or b"").decode(errors="replace")
            try:
                self.egl=C.CDLL("libEGL.so.1")
                bind(self.egl,"eglGetProcAddress",P,S)
            except OSError:self.egl=None
            self._create_core(False)
            self._request_render()
        except Exception as exc:
            self._dispose()
            self._status(("Integrated Intel GPU unavailable: " if self.direct_embedded else "MPV initialization failed: ")+str(exc))
    def _wayland_display_pointer(self):
        # libmpv direct VA-API interop needs the same EGL/native display as GTK.
        # GDK's borrowed wl_display is not introspectable; obtain it through
        # GDK's public C API, using the PyGObject capsule rather than hash().
        display=self.area.get_display()
        if display.__gtype__.name != "GdkWaylandDisplay":
            raise RuntimeError("Integrated Intel GPU requires a Wayland session")
        if not self.egl:
            raise RuntimeError("EGL unavailable")
        if not bind(self.egl,"eglGetCurrentContext",P)() or not bind(self.egl,"eglGetCurrentDisplay",P)():
            raise RuntimeError("GTK did not create a current EGL context")
        capsule=display.__gpointer__
        capsule_name=bind(C.pythonapi,"PyCapsule_GetName",S,C.py_object)(capsule)
        pointer=bind(C.pythonapi,"PyCapsule_GetPointer",P,C.py_object,S)(capsule,capsule_name)
        gtk=C.CDLL("libgtk-4.so.1")
        wl=bind(gtk,"gdk_wayland_display_get_wl_display",P,P)(pointer)
        if not wl:raise RuntimeError("Wayland display unavailable")
        # Hold a reference for the render context's entire lifetime.
        self.wl_display=display
        return P(wl)
    def _create_core(self,native):
        self.native=native
        self.direct_embedded=not native and is_direct_embedded(self.decoder_mode)
        if not self.api:self.api=MPV()
        options={"config":"no","terminal":"no",
            "vo":"libmpv","ao":"null" if self.test else "pulse",
            "video-sync":"audio","framedrop":"vo","hwdec":"no",
            "cache":"yes","cache-secs":"8","demuxer-max-bytes":"48MiB",
            "cache-pause":"yes","cache-pause-wait":"2","network-timeout":"15",
            "keep-open":"no","idle":"yes","volume":str(int(self.volume_level*100)),
            "sub-visibility":"yes","sid":"no","input-default-bindings":"no"}
        if native:
            options.update({"vo":"gpu","gpu-api":"opengl","gpu-context":"wayland",
                "input-default-bindings":"yes","input-vo-keyboard":"yes",
                "title":"freeTV · Native video",
                "force-window":"no","autofit":"75%x75%"})
            if self.test:options.update({"terminal":"yes","msg-level":"all=warn,vo=debug","gpu-sw":"yes"})
        self.core=self.api.core(options)
        self.observed.clear()
        for index,key in enumerate(("vid","paused-for-cache","hwdec-current","frame-drop-count","container-fps","pause","estimated-vf-fps","time-pos","vo-configured"),1):
            self.api.check(self.api.mpv_observe_property(self.core,index,key.encode(),1))
        self.render_defaults={k:self._get("options/"+k,None) for k in LOW_POWER_RENDER}
        self.render_low=False
        if not native:
            init=GLInit(self.proc_cb,None)
            render_params=[(1,S(b"opengl")),(2,C.byref(init))]
            if self.direct_embedded:
                # MPV_RENDER_PARAM_WL_DISPLAY = 9; the data is wl_display*,
                # not a pointer to a pointer. The GDK display owns it.
                render_params.append((9,self._wayland_display_pointer()))
            self.api.check(self.api.mpv_render_context_create(C.byref(self.context),self.core,
                params(*render_params)))
            self.api.mpv_render_context_set_update_callback(self.context,self.update_cb,None)
        self.set_fit(self.fit)
    def _ensure_backend(self):
        wanted=is_native(self.decoder_mode)
        direct=is_direct_embedded(self.decoder_mode)
        if self.core and self.native==wanted and self.direct_embedded==direct:return True
        self.active=False
        if self.area.get_realized():self.area.make_current()
        self._dispose()
        try:
            if wanted:self._create_core(True)
            else:
                self._realize(self.area)
                if not self.core:return False
            return True
        except Exception as exc:
            self._dispose()
            self._status("MPV backend initialization failed: "+str(exc))
            return False
    def _dispose(self):
        if self.context:
            self.api.mpv_render_context_free(self.context);self.context=P()
        if self.core:
            self.api.mpv_terminate_destroy(self.core);self.core=None
        self.wl_display=None
    def _unrealize(self,area):
        area.make_current();self._dispose()
    def _render(self,area,_context):
        if not self.context or not self.core:
            if self.gl:
                self.gl_clear_color(0,0,0,1);self.gl_clear(0x4000)
            return True
        try:
            flags=self.api.mpv_render_context_update(self.context)
            if not self.active:
                self.gl_clear_color(0,0,0,1);self.gl_clear(0x4000);return True
            fb=I();viewport=(I*4)()
            self.gl_get(0x8CA6,C.byref(fb));self.gl_get(0x0BA2,viewport)
            w,h=viewport[2],viewport[3]
            if w<=0 or h<=0:return True
            fbo=FBO(fb.value,w,h,0);flip=I(1);block=I(0)
            self.api.check(self.api.mpv_render_context_render(self.context,
                params((3,C.byref(fbo)),(4,C.byref(flip)),(12,C.byref(block)))))
            if self.loaded and self.has_video and flags&1:
                self.render_count+=1;self.recovery.frame(time.monotonic())
                if not self.frame_visible:self.frame_visible=True;self.frame_cb(True)
        except Exception:
            self._status("MPV video rendering error")
        return True
    def _set(self,k,v):
        return self.api.set(self.core,k,v) if self.core else -1
    def _get(self,k,default=""):
        return self.api.get(self.core,k,default) if self.core else default
    def set_fit(self,fit):
        self.fit=fit if fit in ("Fit","Zoom","Stretch") else "Fit"
        if self.core:
            self._set("keepaspect","no" if self.fit=="Stretch" else "yes")
            self._set("panscan","1" if self.fit=="Zoom" else "0")
            self._request_render()
    def start(self,channel,language,decoder="auto"):
        if not web_url(channel.url):self._status("Invalid stream address");return
        self._cancel_retry();self.channel=channel;self.language=language
        self.decoder_mode=mode_id(decoder)
        self.recovery=Recovery(software=self.decoder_mode=="software");self.audio_selected=None;self.sub_selected="no"
        self._load(channel.url,channel.headers)
    def _load(self,url,headers):
        if not self._ensure_backend():return
        self.generation+=1;self.active=True;self.loading=True;self.started=False;self.loaded=False;self.paused=False
        self.has_video=False;self.frame_visible=False;self.frame_cb(False)
        self.recovery.begin(time.monotonic());self.audio_preferred=False;self.cpu_since=None
        self.audio_probe=0;self.stats_at=0;self.stats_count=self.render_count;self.stats_text=""
        self.native_pos="";self.native_pos_at=time.monotonic()
        low=self.decoder_mode in ("intel-low","native-intel","embedded-intel")
        if low!=self.render_low:
            # Restore the actual MPV defaults on returning to normal modes.
            for key,value in render_options(self.decoder_mode,self.render_defaults).items():
                if value is None or self._set("options/"+key,value)<0:
                    self.active=False;self.loading=False
                    self._status("MPV rendering option unavailable · "+key)
                    self.api.command(self.core,"stop");return
            self.render_low=low
        self._set("pause","no")
        # CI uses a synthetic CPU-decoded source to exercise the same low-power renderer.
        decode=decoder_options("software" if self.test else self.decoder_mode)
        for key,value in decode.items():
            if self._set(key,value)<0:
                self.active=False;self.loading=False
                self._status("MPV decoder option unavailable · Select another decoder")
                self.api.command(self.core,"stop");return
        self._set("user-agent",headers.get("User-Agent","freeTV"));self._set("sid",self.sub_selected)
        self._set("aid",self.audio_selected or "auto")
        self._status("Connecting… · "+("Native MPV window" if self.native else "MPV"))
        r=self.api.command(self.core,"loadfile",url,"replace")
        if r<0:self._recover("MPV could not open stream")
        self._request_render()
    def start_test(self):
        self.decoder_mode="intel-low";self.recovery=Recovery(software=True)
        self._load("av://lavfi:testsrc2=size=640x360:rate=30",{})
    def _events(self):
        while self.core:
            e=self.api.mpv_wait_event(self.core,0).contents
            if e.event_id==0:return
            if e.event_id==1 and self.native:
                self.active=False;self.loaded=False;self.loading=False
                self._dispose();self.frame_cb(False)
                self._status("Native video window closed · Play or Reconnect")
                return
            if e.event_id==22 and e.data:
                prop=C.cast(e.data,C.POINTER(Property)).contents
                if prop.name:
                    value=C.cast(prop.data,C.POINTER(S)).contents.value if prop.format==1 and prop.data else None
                    self.observed[prop.name.decode()]=value.decode(errors="replace") if value else ""
                continue
            if not self.active:continue
            if e.event_id==6:self.started=True
            elif e.event_id==8 and self.started:
                self.loaded=True;self.loading=False;self.recovery.playing(time.monotonic())
                self.has_video=self.observed.get("vid","") not in ("no","0","")
                self._status("Playing live · MPV · Checking decoder")
            elif e.event_id==7 and self.started and e.data:
                end=C.cast(e.data,C.POINTER(EndFile)).contents
                if end.reason in (0,4):
                    reason="Stream ended" if end.reason==0 else "MPV playback error "+str(end.error)
                    self._recover(reason)
                elif self.native and end.reason in (2,3):
                    self.active=False;self.loaded=False;self.loading=False
                    self.frame_cb(False);self._status("Native video window closed · Play or Reconnect")
            elif e.event_id==5 and e.error<0 and self.loading:
                self._recover("MPV command failed "+str(e.error))
    def _tick(self):
        if not self.core:return True
        now=time.monotonic()
        self._events()
        if not self.active:return True
        if self.native and self.loaded:
            self.paused=self.observed.get("pause","no")=="yes"
        buffering=self.observed.get("paused-for-cache")=="yes"
        self.recovery.buffering(buffering,now)
        if self.loaded:
            self.has_video=self.observed.get("vid","") not in ("no","0","")
            if not self.audio_preferred and now-self.audio_probe>=1:
                self.audio_probe=now;self._prefer_audio()
            if not self.paused and not buffering:
                current=self.observed.get("hwdec-current","")
                if self.has_video and gpu_required(self.decoder_mode) and not self.test and (current=="no" or (self.direct_embedded and current and current!="vaapi")):
                    if self.cpu_since is None:self.cpu_since=now
                    if now-self.cpu_since>=2:
                        self.active=False;self.loading=False;self.loaded=False;self.frame_visible=False
                        self.api.command(self.core,"stop");self.frame_cb(False);self._request_render()
                        self._status("Direct VA-API unavailable · Choose Native MPV (Intel)" if self.direct_embedded else "GPU decoding unavailable for this stream · CPU playback stopped")
                        return True
                else:self.cpu_since=None
                self.recovery.playing(now)
                render_note=" · Native MPV window" if self.native else ((" · Integrated Intel" if self.direct_embedded else "") + (" · Software OpenGL" if is_software_gl(self.gl_renderer) else ""))
                if self.native and self.has_video:
                    pos=self.observed.get("time-pos","")
                    if pos and pos!=self.native_pos:
                        self.native_pos=pos;self.native_pos_at=now
                    if pos and now-self.native_pos_at>=15:
                        self._recover("Native playback stopped advancing");return True
                    if now-self.stats_at>=2:
                        stats=native_stats(self.observed.get("estimated-vf-fps"),self.observed.get("frame-drop-count"))
                        self.stats_text=" · "+stats if stats else ""
                        self.stats_at=now
                elif self.has_video and now-self.stats_at>=2:
                    if self.stats_at:
                        self.stats_text=" · "+video_stats((self.render_count-self.stats_count)/(now-self.stats_at),
                            self.observed.get("frame-drop-count"),self.observed.get("container-fps"))
                    self.stats_at=now;self.stats_count=self.render_count
                self._status("Playing live · "+decoder_label(current,self.has_video)+render_note
                    +(self.stats_text if self.render_low or self.native else ""))
            else:
                self.stats_at=0;self.stats_text="";self.native_pos_at=now
                if buffering and not self.paused:self._status("Buffering… · MPV")
        issue=self.recovery.problem(now,self.has_video and not self.native,self.loaded,self.paused)
        if issue:self._recover(issue)
        return True
    def _cancel_retry(self):
        if self.retry_id is not None:GLib.source_remove(self.retry_id);self.retry_id=None
    def _recover(self,reason):
        self.active=False;self.loaded=False;self.frame_visible=False;self.frame_cb(False)
        if self.core:self.api.command(self.core,"stop")
        self._request_render()
        delay=self.recovery.retry() if self.channel and not self.paused else None
        if delay is None:
            self._status(reason+" · Select Reconnect")
            return
        self._status(f"{reason} · Reconnecting ({self.recovery.retries}/{MAX_RETRIES})…")
        self.retry_id=GLib.timeout_add_seconds(delay,self._retry)
    def _retry(self):
        self.retry_id=None
        if self.channel:self._load(self.channel.url,self.channel.headers)
        return False
    def reconnect(self,decoder="auto"):
        if self.channel:
            self._cancel_retry();self.decoder_mode=mode_id(decoder)
            self.recovery=Recovery(software=self.decoder_mode=="software")
            self._load(self.channel.url,self.channel.headers)
    def _tracks(self,kind):
        rows=[]
        try:n=min(100,int(self._get("track-list/count","0")))
        except ValueError:n=0
        for i in range(n):
            prefix=f"track-list/{i}/"
            if self._get(prefix+"type")==kind:
                tid=self._get(prefix+"id")
                if tid:rows.append((tid,self._get(prefix+"lang")))
        return rows
    def _prefer_audio(self):
        if self.audio_selected:
            self._set("aid",self.audio_selected);self.audio_preferred=True;return
        rows=self._tracks("audio")
        if not rows:return
        wanted=set(LANG_CODES.get(self.language,"").split(","))
        for tid,lang in rows:
            if lang and lang.lower() in wanted:
                self._set("aid",tid);break
        self.audio_preferred=True
    def native_fullscreen(self):
        if self.native and self.core and self.active:
            self.api.command(self.core,"cycle","fullscreen")
    def toggle_pause(self):
        if not self.active:return
        self.paused=not self.paused;self._set("pause","yes" if self.paused else "no")
        if not self.paused:self.recovery.begin(time.monotonic())
        self._status("Paused" if self.paused else "Playing live · MPV")
    def cycle_audio(self):
        rows=self._tracks("audio")
        if not rows:return "No audio tracks listed"
        ids=[x[0] for x in rows];current=self._get("aid")
        i=(ids.index(current)+1)%len(ids) if current in ids else 0
        self.audio_selected=ids[i];self.audio_preferred=True;self._set("aid",ids[i])
        return f"Audio {i+1}/{len(ids)}"+(" · "+rows[i][1] if rows[i][1] else "")
    def cycle_subs(self):
        rows=self._tracks("sub")
        if not rows:return "No subtitle tracks listed"
        ids=["no"]+[x[0] for x in rows];current=self._get("sid","no")
        i=(ids.index(current)+1)%len(ids) if current in ids else 1
        self.sub_selected=ids[i];self._set("sid",ids[i])
        return f"Subtitles {i}/{len(rows)}" if i else "Subtitles off"
    def volume(self,value):
        self.volume_level=value;self._set("volume",int(value*100))
    def stop(self):
        self._cancel_retry();self.channel=None;self.generation+=1
        self.active=False;self.loaded=False;self.frame_visible=False
        if self.core:self.api.command(self.core,"stop")
        self.frame_cb(False);self._request_render()
    def close(self):
        with self.render_lock:self.closed=True
        self.stop()
        if self.timer:GLib.source_remove(self.timer);self.timer=None
        if self.area.get_realized():self.area.make_current()
        self._dispose()

def self_test():
    previous=use_non_c_test_locale()
    print('MPV locale regression: starting numeric locale:',previous or 'non-C locale unavailable in test runtime')
    api=MPV()
    h=api.core({"config":"no","terminal":"no","vo":"null","ao":"null","idle":"yes",
        "hwdec":"no"})
    try:
        assert locale.setlocale(locale.LC_NUMERIC)=="C"
        print("MPV numeric locale normalized to C before handle creation.")
        api.check(api.command(h,"loadfile","av://lavfi:testsrc2=size=320x180:rate=30","replace"))
        deadline=time.monotonic()+10
        while time.monotonic()<deadline:
            e=api.mpv_wait_event(h,0.1).contents
            if e.event_id==7:raise RuntimeError("MPV synthetic playback ended prematurely")
            pos=api.get(h,"time-pos","0")
            try:
                if float(pos)>0.35:
                    print("libmpv decoded and advanced synthetic video:",api.get(h,"mpv-version"))
                    return
            except ValueError:pass
        raise RuntimeError("libmpv playback self-test timed out")
    finally:api.mpv_terminate_destroy(h)

