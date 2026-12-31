"""Native GTK4 freeTV desktop browser and integrated television player."""
from __future__ import annotations
import collections
import os
import time
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import gi
gi.require_version("Gtk","4.0")
gi.require_version("Gdk","4.0")
from gi.repository import Gtk, Gdk, Gio, GLib, Pango
from .catalogue import (ALL, MODES, LanguageIndex, atomic_bytes, download, get_guides,
                        get_playlist, read_json, parse_m3u)
from .player import LivePlayer, self_test, video_area
from .decode import MODE_IDS, MODE_LABELS, mode_id
from .mpv_locale import use_non_c_test_locale

ID="io.github.chewygander.FreeTV"
PAGE=120
CSS=b"""
window {background:#0b111b;color:#edf5ff;}
.free-head {background:#101b2a;padding:14px 20px;border-bottom:1px solid #283a4e;}
.brand {color:#5de0ef;font-weight:800;font-size:29px;}
.muted {color:#9fb0c2;font-size:11px;}
.panel {background:#131f2e;border:1px solid #293c50;border-radius:14px;padding:13px;}
button, dropdown, entry, searchentry {border-radius:10px;}
button {min-height:30px;}
button.active {background:#a8f77b;color:#09131b;font-weight:700;}
button.ghost {background:#192a3c;color:#edf5ff;}
list {background:#131f2e;color:#eef5ff;}
row {border-bottom:1px solid #293a4d;padding:6px 4px;}
row:selected {background:#24495b;color:#fff;}
row:hover {background:#1c3143;}
.channel-title {font-weight:700;}
.now {color:#b0f481;font-size:11px;}
.next {color:#a2b4c6;font-size:11px;}
.guide-label {color:#9ee977;font-size:10px;font-weight:800;}
.guide-next {color:#5de0ef;font-size:10px;font-weight:800;}
.screen {background:#03060a;border-radius:12px;border:1px solid #283a4e;}
.preview-title {font-size:21px;font-weight:750;}
.live {color:#a8f77b;font-weight:700;}
.fullscreen-video {background:#000;}
.fullscreen-controls {background:rgba(9,16,25,0.92);border-radius:14px;padding:12px;}
.fav {font-size:18px;}
.logo {background:#202e3b;border-radius:9px;}
"""

def label(text="",css="",wrap=False):
    w=Gtk.Label(label=text,xalign=0)
    if css:w.add_css_class(css)
    if wrap:w.set_wrap(True);w.set_max_width_chars(35)
    return w
def box(vertical=False,spacing=8):
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL,spacing=spacing)
def btn(text,fn,css="ghost"):
    b=Gtk.Button(label=text)
    if css:b.add_css_class(css)
    b.connect("clicked",lambda *_:fn())
    return b
def dropdown(items):
    return Gtk.DropDown(model=Gtk.StringList.new(items))
def selected(d):
    item=d.get_selected_item()
    return item.get_string() if item else ""
def replace_dropdown(d,items,value):
    d.set_model(Gtk.StringList.new(items))
    d.set_selected(items.index(value) if value in items else 0)

class Window(Gtk.ApplicationWindow):
    def __init__(self,application,smoke=False):
        super().__init__(application=application,title="freeTV · Live television")
        self.set_default_size(1280,800)
        self.set_size_request(860,570)
        self.smoke=smoke;self.closed=False;self.generation=0
        self.config=Path(os.environ.get("XDG_CONFIG_HOME",Path.home()/".config"))/"freetv"
        self.cache=Path(os.environ.get("XDG_CACHE_HOME",Path.home()/".cache"))/"freetv"
        self.settings=read_json(self.config/"settings.json",{})
        self.language=self.settings.get("language",ALL)
        self.mode=self.settings.get("mode","Categories")
        if self.mode not in MODES:self.mode="Categories"
        self.favorites=set(x for x in self.settings.get("favorites",[]) if isinstance(x,str))
        self.language_index=LanguageIndex();self.rows=[];self.visible=[];self.page=0
        self.selection=None;self.playing=None;self.fav_only=False;self.updating=False;self.loading=False
        self.guides={};self.guide_attempt={};self.guide_running=set()
        self.logos={};self.logo_loading=set();self.logo_targets=collections.defaultdict(list);self.rendered=[]
        self.catalogue_executor=ThreadPoolExecutor(max_workers=2)
        self.guide_executor=ThreadPoolExecutor(max_workers=2)
        self.image_executor=ThreadPoolExecutor(max_workers=5)
        self.fullscreen_active=False;self.hide_controls_id=None
        self.full_pointer=None
        self.build()
        self.player=LivePlayer(self.picture,self.draw_frame,self.playback_status,test=smoke)
        self.player.set_fit(selected(self.size))
        self.connect("close-request",self.close_window)
        if not smoke:
            GLib.idle_add(self.load)
            GLib.timeout_add_seconds(30,self.update_guide)
        else:
            import io
            self.rows=parse_m3u(io.StringIO('#EXTM3U\n#EXTINF:-1 tvg-id="Example.uk" group-title="News",Example TV\nhttps://example.com/live.m3u8\n'))
            self.language_index=LanguageIndex()
            self.rebuild_groups();self.apply_filter()
            self.smoke_phase=0;self.smoke_deadline=time.monotonic()+30
            GLib.timeout_add(200,self.smoke_fullscreen)
    def build(self):
        root=box(True,0);self.browser_view=root
        self.views=Gtk.Stack(hhomogeneous=False,vhomogeneous=False)
        self.views.add_named(root,"browser");self.set_child(self.views)
        self.head=box(False,12);self.head.add_css_class("free-head")
        root.append(self.head)
        logo=label("freeTV","brand");self.head.append(logo)
        sub=label("LIVE TV","muted");self.head.append(sub)
        sep=box();sep.set_hexpand(True);self.head.append(sep)
        self.state=label("Loading catalogue…","muted")
        self.head.append(self.state);self.head.append(btn("Refresh",self.refresh))
        self.head.append(btn("About",self.about))
        content=Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL);self.content=content
        content.set_wide_handle(True);content.set_position(800)
        for name in ("start","end","top","bottom"):
            getattr(content,"set_margin_"+name)(14)
        root.append(content);content.set_vexpand(True)
        self.left=box(True,9);self.left.add_css_class("panel")
        self.right=box(True,10);self.right.add_css_class("panel")
        content.set_start_child(self.left);content.set_end_child(self.right);self.right.set_size_request(320,-1)
        content.set_resize_start_child(True);content.set_resize_end_child(False)
        nav=box();self.left.append(nav)
        self.tv_btn=btn("Live TV",lambda:self.fav_tab(False),"active");nav.append(self.tv_btn)
        self.fav_btn=btn("★ Favourites",lambda:self.fav_tab(True));nav.append(self.fav_btn)
        spacer=box();spacer.set_hexpand(True);nav.append(spacer)
        self.lang=dropdown([ALL]);self.lang.set_size_request(150,-1);nav.append(self.lang)
        self.lang.connect("notify::selected",lambda *_:self.language_changed())
        self.search=Gtk.SearchEntry();self.search.set_placeholder_text("Search channels")
        self.search.connect("search-changed",lambda *_:self.apply_filter());self.left.append(self.search)
        filterbar=box();self.left.append(filterbar)
        self.mode_dd=dropdown(list(MODES));self.mode_dd.set_selected(list(MODES).index(self.mode))
        self.mode_dd.connect("notify::selected",lambda *_:self.mode_changed());filterbar.append(self.mode_dd)
        self.group_dd=dropdown(["All groups"]);self.group_dd.set_hexpand(True);filterbar.append(self.group_dd)
        self.group_dd.connect("notify::selected",lambda *_:self.apply_filter())
        self.count=label("0 channels","muted");filterbar.append(self.count)
        headers=box(False,12);headers.append(label("CHANNEL / NOW / NEXT","muted"));self.left.append(headers)
        sc=Gtk.ScrolledWindow();sc.set_policy(Gtk.PolicyType.NEVER,Gtk.PolicyType.AUTOMATIC);sc.set_vexpand(True)
        self.list=Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.list.connect("row-selected",self.on_select);self.list.connect("row-activated",lambda *_:self.play_selected())
        sc.set_child(self.list);self.left.append(sc)
        sc.get_vadjustment().connect("value-changed",lambda *_:self.lazy_logos())
        footer=box();footer.append(btn("‹ Previous",lambda:self.change_page(-1)))
        self.page_label=label("0 channels","muted");self.page_label.set_hexpand(True);footer.append(self.page_label)
        footer.append(btn("Next ›",lambda:self.change_page(1)));self.left.append(footer)
        title_bar=box();title_bar.append(label("LIVE PLAYER","muted"))
        spacer=box();spacer.set_hexpand(True);title_bar.append(spacer)
        self.live_badge=label("READY","live");title_bar.append(self.live_badge);self.right.append(title_bar)
        self.preview=Gtk.Overlay();self.preview.add_css_class("screen");self.preview.set_vexpand(True)
        self.picture=video_area();self.picture.set_size_request(280,180);self.preview.set_child(self.picture)
        self.placeholder=label("▶  Select a channel","muted")
        self.placeholder.set_halign(Gtk.Align.CENTER);self.placeholder.set_valign(Gtk.Align.CENTER)
        self.placeholder.set_can_target(False);self.preview.add_overlay(self.placeholder);self.right.append(self.preview)
        click=Gtk.GestureClick()
        click.connect("released",self.full_clicked);self.picture.add_controller(click)
        self.detail=box();self.right.append(self.detail)
        self.detail_logo=Gtk.Picture();self.detail_logo.set_size_request(64,45)
        self.detail_logo.set_content_fit(Gtk.ContentFit.CONTAIN);self.detail_logo.add_css_class("logo")
        self.detail.append(self.detail_logo)
        names=box(True,3);names.set_hexpand(True);self.detail.append(names)
        self.channel_title=label("Choose a channel","preview-title",True);names.append(self.channel_title)
        self.channel_groups=label("","muted",True);names.append(self.channel_groups)
        self.star=btn("☆",self.toggle_favorite);self.star.add_css_class("fav");self.detail.append(self.star)
        self.right.append(label("NOW","guide-label"))
        self.now_title=label("No guide listing","channel-title",True);self.right.append(self.now_title)
        self.progress=Gtk.ProgressBar();self.right.append(self.progress)
        self.right.append(label("NEXT","guide-next"))
        self.next_title=label("No guide listing","",True);self.right.append(self.next_title)
        action1=box();action2=box();self.right.append(action1);self.right.append(action2)
        play=btn("▶ Play",self.play_selected,"active");play.set_hexpand(True);action1.append(play)
        action1.append(btn("Pause",lambda:self.player.toggle_pause()))
        action1.append(btn("Stop",self.stop))
        action2.append(btn("Fullscreen",self.fullscreen))
        action2.append(btn("Audio",lambda:self.playback_status(self.player.cycle_audio())))
        action2.append(btn("CC",lambda:self.playback_status(self.player.cycle_subs())))
        self.size=dropdown(["Fit","Zoom","Stretch"]);action2.append(self.size)
        self.size.set_selected(["Fit","Zoom","Stretch"].index(self.settings.get("size","Fit")) if self.settings.get("size","Fit") in ("Fit","Zoom","Stretch") else 0)
        self.size.connect("notify::selected",lambda *_:self.resize_video())
        volume=box();volume.append(label("Volume","muted"))
        vol=Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL,0,100,1);vol.set_value(80);vol.set_hexpand(True)
        vol.connect("value-changed",lambda w:self.player.volume(w.get_value()/100) if hasattr(self,"player") else None)
        volume.append(vol);self.right.append(volume)
        diagnostics=box();self.right.append(diagnostics)
        diagnostics.append(btn("↻ Reconnect",self.reconnect))
        self.decoder=dropdown(list(MODE_LABELS));self.decoder.set_hexpand(True)
        self.decoder.set_selected(MODE_IDS.index(mode_id(self.settings.get("decode_mode","auto"))))
        self.decoder.set_tooltip_text("GPU preferred tries VA-API first. Native MPV (Intel) opens a separate video window without GTK rendering. Low-power Intel uses copy-back and lighter rendering. Integrated Intel GPU (experimental) tries direct VA-API in this panel on Wayland. GPU-only modes stop if GPU decoding is unavailable. Select a mode, then Play or Reconnect.")
        self.decoder.connect("notify::selected",lambda *_:self.save());diagnostics.append(self.decoder)
        self.player_status=label("Select a channel","muted",True);self.right.append(self.player_status)
        bottom=box();bottom.set_margin_start(18);bottom.set_margin_end(18);bottom.set_margin_bottom(10)
        self.keyboard=label("F5 Refresh  ·  Ctrl+F Search  ·  F11 Fullscreen  ·  Ctrl+↑/↓ Channel","muted")
        bottom.append(self.keyboard);root.append(bottom);self.foot=bottom
        self.build_fullscreen()
        self.resize_video()
    def build_fullscreen(self):
        self.full_controls=box(True,8);self.full_controls.add_css_class("fullscreen-controls")
        self.full_controls.set_halign(Gtk.Align.FILL);self.full_controls.set_valign(Gtk.Align.END)
        for side in ("start","end","bottom"):getattr(self.full_controls,"set_margin_"+side)(20)
        self.full_title=label("Live TV","channel-title");self.full_controls.append(self.full_title)
        actions=box();self.full_controls.append(actions)
        actions.append(btn("Play / Pause",lambda:self.player.toggle_pause()))
        actions.append(btn("Reconnect",self.reconnect))
        actions.append(btn("Audio",lambda:self.playback_status(self.player.cycle_audio())))
        actions.append(btn("CC",lambda:self.playback_status(self.player.cycle_subs())))
        self.full_size=dropdown(["Fit","Zoom","Stretch"]);actions.append(self.full_size)
        self.full_size.connect("notify::selected",self.full_size_changed)
        spacer=box();spacer.set_hexpand(True);actions.append(spacer)
        actions.append(btn("Exit fullscreen · Esc",self.fullscreen,"active"))
        self.preview.add_overlay(self.full_controls)
        self.preview.set_measure_overlay(self.full_controls,False)
        # Use stable window coordinates: showing/hiding overlay children can
        # generate stationary pointer events as GTK repicks the target.
        motion=Gtk.EventControllerMotion()
        motion.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        motion.connect("motion",self.full_pointer_moved)
        motion.connect("enter",self.full_pointer_moved)
        self.add_controller(motion)
        keys=Gtk.EventControllerKey();keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed",self.full_key_pressed);self.add_controller(keys)
        self.full_controls.set_visible(False)
        self.views.set_visible_child(self.browser_view)
        self.connect("notify::fullscreened",self.fullscreen_changed)
    def full_size_changed(self,*_):
        if self.size.get_selected()!=self.full_size.get_selected():
            self.size.set_selected(self.full_size.get_selected())
        if self.fullscreen_active:self.show_full_controls()
    def full_pointer_moved(self,_controller,x,y):
        previous=self.full_pointer
        # Ignore duplicate events and tiny pointer jitter; accumulate
        # movement relative to the last accepted position.
        if previous is not None and (x-previous[0])**2+(y-previous[1])**2<16:
            return
        self.full_pointer=(x,y)
        if self.fullscreen_active:self.show_full_controls()
    def full_clicked(self,_gesture,n,_x,_y):
        if n==2:self.fullscreen()
        else:self.show_full_controls()
    def full_key_pressed(self,_controller,key,_code,_mods):
        if self.fullscreen_active and key==Gdk.KEY_Escape:
            self.fullscreen();return True
        if self.fullscreen_active:self.show_full_controls()
        return False
    def show_full_controls(self):
        if not self.fullscreen_active:return
        if self.hide_controls_id is not None:GLib.source_remove(self.hide_controls_id)
        if not self.full_controls.get_visible():
            self.full_controls.set_visible(True)
            self.preview.set_cursor_from_name("default")
        self.hide_controls_id=GLib.timeout_add(3000,self.hide_full_controls)
    def hide_full_controls(self):
        self.hide_controls_id=None
        self.full_controls.set_visible(False)
        if self.fullscreen_active:self.preview.set_cursor_from_name("none")
        return False
    def show_fullscreen_view(self,active):
        self.fullscreen_active=active
        self.left.set_visible(not active);self.head.set_visible(not active);self.foot.set_visible(not active)
        child=self.right.get_first_child()
        while child:
            if child!=self.preview:child.set_visible(not active)
            child=child.get_next_sibling()
        for side in ("start","end","top","bottom"):getattr(self.content,"set_margin_"+side)(0 if active else 14)
        if active:
            self.right.remove_css_class("panel");self.right.add_css_class("fullscreen-video")
            self.preview.remove_css_class("screen")
        else:
            self.right.remove_css_class("fullscreen-video");self.right.add_css_class("panel")
            self.preview.add_css_class("screen")
            self.preview.set_cursor_from_name("default")
        self.picture.queue_render()
        if active:
            self.full_title.set_label(self.playing.name if self.playing else "Live TV")
            self.show_full_controls()
        else:
            if self.hide_controls_id is not None:
                GLib.source_remove(self.hide_controls_id);self.hide_controls_id=None
            self.hide_full_controls()
    def fullscreen_changed(self,*_):
        if not self.get_property("fullscreened") and self.fullscreen_active:
            self.show_fullscreen_view(False)
        elif self.get_property("fullscreened") and not self.fullscreen_active:
            self.show_fullscreen_view(True)
    def smoke_fullscreen(self):
        try:
            if time.monotonic()>self.smoke_deadline:raise RuntimeError(f"MPV UI playback test timed out in phase {self.smoke_phase}: {self.player.last_status}; {self.player.observed}")
            if self.smoke_phase==0:
                if not self.player.context:return True
                self.player.start_test();assert self.player.render_low;self.smoke_phase=1;return True
            if self.smoke_phase==1:
                if self.player.render_count<6:return True
                self.smoke_generation=self.player.generation;self.smoke_context=self.player.context.value
                self.show_fullscreen_view(True)
                assert not self.left.get_visible() and not self.head.get_visible()
                assert self.picture.get_realized() and self.full_controls.get_visible()
                for i,fit in ((2,"Stretch"),(1,"Zoom"),(0,"Fit")):
                    self.full_size.set_selected(i);assert self.player.fit==fit
                self.full_pointer_moved(None,100,100)
                self.smoke_timer=self.hide_controls_id
                self.smoke_hidden_by=time.monotonic()+4.5
                self.smoke_frames=self.player.render_count;self.smoke_phase=2;return True
            if self.smoke_phase==2:
                # Exercise the actual timeout even while stationary events
                # continue to arrive, rather than calling hide directly.
                self.full_pointer_moved(None,100,100)
                self.full_pointer_moved(None,101,100)
                if self.full_controls.get_visible():
                    assert self.hide_controls_id==self.smoke_timer
                    assert time.monotonic()<self.smoke_hidden_by,"Fullscreen controls did not auto-hide"
                    return True
                assert self.hide_controls_id is None
                assert self.player.render_count>=self.smoke_frames+6
                self.full_pointer_moved(None,100,100)
                assert not self.full_controls.get_visible()
                self.full_pointer_moved(None,120,100)
                assert self.full_controls.get_visible()
                self.smoke_phase=3;self.smoke_hidden_by=time.monotonic()+4.5;return True
            if self.smoke_phase==3:
                self.full_pointer_moved(None,120,100)
                if self.full_controls.get_visible():
                    assert time.monotonic()<self.smoke_hidden_by
                    return True
                print("Fullscreen controls auto-hide on real timeout, ignore stationary pointer events, and reappear on movement.")
                assert self.full_key_pressed(None,Gdk.KEY_Escape,0,0)
                assert self.left.get_visible() and self.head.get_visible()
                self.smoke_frames=self.player.render_count;self.smoke_phase=4;return True
            if self.smoke_phase==5:
                pos=self.player.observed.get("time-pos","")
                if not self.player.loaded or self.player.observed.get("vo-configured")!="yes" or not pos or float(pos)<0.5:return True
                assert self.player._get("current-vo")=="gpu"
                assert not self.player.context
                print("Native MPV GPU video output opened and played synthetic video without GTK render context.")
                self.player.native_fullscreen()
                self.smoke_phase=6;return True
            if self.smoke_phase==6:
                self.player.native_fullscreen()
                self.player.decoder_mode="software"
                self.player._load("av://lavfi:testsrc2=size=320x180:rate=30",{})
                assert self.player.context and not self.player.native
                self.smoke_frames=self.player.render_count;self.smoke_phase=7;return True
            if self.smoke_phase==7:
                if self.player.render_count<self.smoke_frames+6:return True
                print("Returned from native output to working embedded video.")
                self.player.decoder_mode="embedded-intel"
                self.player._load("av://lavfi:testsrc2=size=320x180:rate=30",{})
                assert self.player.direct_embedded and self.player.context and self.player.wl_display is not None,self.player.last_status
                self.smoke_context=self.player.context.value
                self.smoke_generation=self.player.generation
                self.smoke_frames=self.player.render_count;self.smoke_phase=8;return True
            if self.smoke_phase==8:
                if self.player.render_count<self.smoke_frames+6:return True
                self.show_fullscreen_view(True)
                self.smoke_frames=self.player.render_count;self.smoke_phase=9;return True
            if self.smoke_phase==9:
                if self.player.render_count<self.smoke_frames+6:return True
                self.show_fullscreen_view(False)
                self.smoke_frames=self.player.render_count;self.smoke_phase=10;return True
            if self.smoke_phase==10:
                if self.player.render_count<self.smoke_frames+6:return True
                assert self.player.context.value==self.smoke_context and self.player.generation==self.smoke_generation
                print("Integrated Intel EGL/Wayland display context renders through fullscreen and return (synthetic CPU decode).")
                self.player.decoder_mode="native-intel"
                self.player._load("av://lavfi:testsrc2=size=320x180:rate=30",{})
                assert self.player.native and not self.player.context and self.player.wl_display is None,self.player.last_status
                self.smoke_phase=11;return True
            if self.smoke_phase==11:
                if not self.player.loaded or self.player.observed.get("vo-configured")!="yes":return True
                print("Native MPV fallback works after integrated Intel mode.")
                self.get_application().smoke_ok=True
                self.close();return False
            if self.player.render_count<self.smoke_frames+6:return True
            assert self.player.generation==self.smoke_generation and self.player.context.value==self.smoke_context
            assert self.player.fit=="Fit" and self.picture.get_realized()
            assert self.player.stats_text and "Render" in self.player.stats_text
            assert self.player.observed.get("hwdec-current")=="no"
            assert self.player._get("options/scale")=="bilinear"
            print("Low-power renderer and asynchronous decoder statistics verified:",self.player.stats_text)
            # Switch back to normal playback and verify the original scaling is restored.
            self.player.decoder_mode="software"
            self.player._load("av://lavfi:testsrc2=size=320x180:rate=30",{})
            assert not self.player.render_low
            assert self.player._get("options/scale")==self.player.render_defaults["scale"]
            print("Embedded MPV OpenGL frames continued through fullscreen, aspect modes and Escape.")
            if self.smoke_phase==4 and self.get_application().native_smoke:
                self.player.decoder_mode="native-intel"
                self.player._load("av://lavfi:testsrc2=size=640x360:rate=30",{})
                assert self.player.native and self.player.core and self.player.active and not self.player.context,self.player.last_status
                self.smoke_phase=5;return True
            self.get_application().smoke_ok=True
        except Exception:
            import traceback;traceback.print_exc()
        self.close();return False
    def save(self):
        if self.smoke:return
        import json
        try:
            atomic_bytes(self.config/"settings.json",json.dumps({"language":self.language,"mode":self.mode,"favorites":sorted(self.favorites),"size":selected(self.size),"decode_mode":MODE_IDS[self.decoder.get_selected()]}).encode())
        except OSError:self.state.set_label("Preferences could not be saved")
    def submit(self,executor,work,done):
        f=executor.submit(work)
        def finished(future):
            try: result=future.result()
            except Exception: result=None
            GLib.idle_add(lambda:self._deliver(done,result))
        f.add_done_callback(finished)
    def _deliver(self,done,result):
        if not self.closed:done(result)
        return False
    def load(self,force=False):
        self.generation+=1;gen=self.generation;self.loading=True
        self.state.set_label("Downloading catalogue…")
        mode=MODES[self.mode]
        def work():
            rows,state=get_playlist(self.cache,mode,force)
            langs=rows if mode=="language" else get_playlist(self.cache,"language",force)[0]
            return rows,langs,state
        def done(res):
            if gen!=self.generation:return
            self.loading=False
            if not res:
                self.state.set_label("Catalogue unavailable · Refresh");return
            self.rows,langs,state=res;self.language_index=LanguageIndex(langs)
            options=[ALL]+sorted(self.language_index.names,key=str.casefold)
            if self.language not in options:options.append(self.language)
            self.updating=True;replace_dropdown(self.lang,options,self.language);self.updating=False
            self.state.set_label(state+" · "+time.strftime("%H:%M"))
            self.rebuild_groups();self.apply_filter()
            if "language" not in self.settings and len(options)>1:self.first_language(options)
            for country in ("uk","us"):self.ensure_guide(country)
        self.submit(self.catalogue_executor,work,done)
        return False
    def first_language(self,options):
        self.settings["language"]=self.language
        dialog=Gtk.Dialog(title="Viewing language",transient_for=self,modal=True)
        dialog.add_button("Continue",Gtk.ResponseType.OK)
        area=dialog.get_content_area();area.set_margin_top(12);area.set_margin_bottom(12);area.set_margin_start(16);area.set_margin_end(16)
        area.append(label("Choose your viewing language"));pick=dropdown(options);area.append(pick)
        def response(d,_):
            self.language=selected(pick) or ALL;self.updating=True;replace_dropdown(self.lang,options,self.language);self.updating=False
            self.save();self.rebuild_groups();self.apply_filter();d.destroy()
        dialog.connect("response",response);dialog.present()
    def refresh(self):
        if not self.loading:self.load(True)
        for country in set(self.guides)|{"uk","us"}:self.ensure_guide(country,True)
    def language_changed(self):
        if self.updating:return
        self.language=selected(self.lang) or ALL;self.settings["language"]=self.language
        self.save();self.rebuild_groups();self.apply_filter()
    def mode_changed(self):
        if self.updating:return
        self.mode=selected(self.mode_dd)
        if self.mode not in MODES:return
        self.updating=True;replace_dropdown(self.group_dd,["All groups"],"All groups");self.updating=False
        self.save();self.load()
    def fav_tab(self,yes):
        self.fav_only=yes
        for b,active in ((self.tv_btn,not yes),(self.fav_btn,yes)):
            b.remove_css_class("active");b.remove_css_class("ghost");b.add_css_class("active" if active else "ghost")
        self.apply_filter()
    def rebuild_groups(self):
        groups=set()
        for c in self.rows:
            if self.language_index.matches(c,self.language):groups.update(c.groups)
        prev=selected(self.group_dd);self.updating=True
        replace_dropdown(self.group_dd,["All groups"]+sorted(groups,key=str.casefold),prev);self.updating=False
    def apply_filter(self,reset=True):
        if self.updating:return
        q=self.search.get_text().strip().casefold();group=selected(self.group_dd)
        self.visible=[c for c in self.rows if (not q or q in c.name.casefold() or any(q in g.casefold() for g in c.groups))
            and (c.key in self.favorites if self.fav_only else self.language_index.matches(c,self.language) and (group=="All groups" or group in c.groups))]
        if reset:self.page=0
        self.render()
    def render(self):
        self.logo_targets.clear()
        child=self.list.get_first_child()
        while child:
            nxt=child.get_next_sibling();self.list.remove(child);child=nxt
        self.rendered=[]
        self.page=min(self.page,max(0,(len(self.visible)-1)//PAGE));start=self.page*PAGE
        for ch in self.visible[start:start+PAGE]:
            row=Gtk.ListBoxRow();row.channel=ch
            h=box(False,12);row.set_child(h)
            pic=Gtk.Picture();pic.set_size_request(60,42);pic.set_content_fit(Gtk.ContentFit.CONTAIN);pic.add_css_class("logo")
            h.append(pic);body=box(True,2);body.set_hexpand(True);h.append(body)
            name=label(ch.name,"channel-title");name.set_ellipsize(Pango.EllipsizeMode.END);body.append(name)
            a,b=self.guide_for(ch);now=label("NOW  "+self.prog(a),"now");nxt=label("NEXT  "+self.prog(b),"next")
            now.set_ellipsize(Pango.EllipsizeMode.END);nxt.set_ellipsize(Pango.EllipsizeMode.END);body.append(now);body.append(nxt)
            star=btn("★" if ch.key in self.favorites else "☆",lambda c=ch:self.toggle_favorite(c))
            star.add_css_class("flat");h.append(star);self.list.append(row);self.rendered.append((row,ch,pic,now,nxt,star))
            if ch.logo and self.logos.get(ch.logo):pic.set_paintable(self.logos[ch.logo])
            if self.selection and ch.key==self.selection.key:self.list.select_row(row)
        self.count.set_label(f"{len(self.visible):,} channels")
        self.page_label.set_label(f"{start+1:,}–{min(start+PAGE,len(self.visible)):,} of {len(self.visible):,}" if self.visible else "No matching channels")
        GLib.idle_add(self.lazy_logos)
    def change_page(self,delta):
        self.page=max(0,min(max(0,(len(self.visible)-1)//PAGE),self.page+delta));self.render()
    def lazy_logos(self):
        if self.closed or self.smoke:return False
        # Only fetch logos for the visible page as it is scrolled.
        regions=collections.Counter()
        for row,ch,pic,*_ in self.rendered:
            if ch.country:regions["uk" if ch.country=="gb" else ch.country]+=1
            if len(self.logo_loading)>=15:break
            if ch.logo:self.request_logo(ch.logo,pic)
        for country,_ in regions.most_common(2):
            if len(self.guide_running)<2:self.ensure_guide(country)
        return False
    def request_logo(self,url,pic):
        if not url:return
        if url in self.logos:
            if self.logos[url]:pic.set_paintable(self.logos[url])
            return
        targets=self.logo_targets[url]
        if pic not in targets:targets.append(pic)
        if url in self.logo_loading:return
        self.logo_loading.add(url)
        def done(data):
            self.logo_loading.discard(url)
            texture=None
            if data:
                try:texture=Gdk.Texture.new_from_bytes(GLib.Bytes.new(data))
                except (GLib.Error,TypeError):pass
            self.logos[url]=texture
            if len(self.logos)>500:self.logos.pop(next(iter(self.logos)))
            for p in self.logo_targets.pop(url,[]):
                if p!=self.detail_logo or (self.selection and self.selection.logo==url):p.set_paintable(texture)
            if not self.closed:GLib.timeout_add(100,self.lazy_logos)
        self.submit(self.image_executor,lambda:download(url,1_000_000,7),done)
    def guide_for(self,ch):
        c="uk" if ch.country=="gb" else ch.country
        for g in self.guides.get(c,[]):
            a,b=g.now_next(ch)
            if a or b:return a,b
        return None,None
    @staticmethod
    def prog(p):return p.local_time()+"  "+p.title if p else "No listing"
    def ensure_guide(self,c,force=False):
        if self.smoke or not c or c in self.guide_running:return
        if c=="gb":c="uk"
        if not force and time.monotonic()-self.guide_attempt.get(c,-1e9)<21600:return
        self.guide_attempt[c]=time.monotonic();self.guide_running.add(c)
        def done(data):
            self.guide_running.discard(c);self.guides[c]=data or []
            if not data:self.guide_attempt[c]=time.monotonic()-21600+900
            self.update_guide()
        self.submit(self.guide_executor,lambda:get_guides(self.cache/"guide",c,force),done)
    def update_guide(self):
        if self.closed:return False
        for _,ch,_,a,b,_ in self.rendered:
            now,nxt=self.guide_for(ch);a.set_label("NOW  "+self.prog(now));b.set_label("NEXT  "+self.prog(nxt))
        self.details();return True
    def on_select(self,_list,row):
        if row:
            self.selection=row.channel
            self.ensure_guide(self.selection.country)
            self.details()
    def details(self):
        c=self.selection
        if c is None:return
        self.channel_title.set_label(c.name);self.channel_groups.set_label(" · ".join(sorted(c.groups))[:120])
        self.star.set_label("★" if c.key in self.favorites else "☆")
        self.detail_logo.set_paintable(self.logos.get(c.logo))
        if not self.smoke:self.request_logo(c.logo,self.detail_logo)
        a,b=self.guide_for(c);self.now_title.set_label(self.prog(a));self.next_title.set_label(self.prog(b))
        self.progress.set_fraction(max(0,min(1,(time.time()-a.start)/(a.stop-a.start))) if a else 0)
    def toggle_favorite(self,c=None):
        c=c or self.selection
        if not c:return
        if c.key in self.favorites:self.favorites.remove(c.key)
        else:self.favorites.add(c.key)
        self.save();self.details()
        for _,ch,_,_,_,star in self.rendered:star.set_label("★" if ch.key in self.favorites else "☆")
        if self.fav_only:self.apply_filter(False)
    def draw_frame(self,visible):
        self.placeholder.set_visible(not visible)
    def playback_status(self,message):
        self.player_status.set_label(message)
        self.live_badge.set_label("● LIVE" if message.startswith("Playing live") else "PLAYER")
        if self.placeholder.get_visible():self.placeholder.set_label(message)
    def play_selected(self):
        if self.selection:
            self.playing=self.selection
            self.full_title.set_label(self.playing.name)
            self.placeholder.set_label("Connecting to "+self.playing.name)
            self.player.start(self.playing,self.language,MODE_IDS[self.decoder.get_selected()])
    def reconnect(self):
        if self.playing:self.player.reconnect(MODE_IDS[self.decoder.get_selected()])
        else:self.play_selected()
    def stop(self):
        self.player.stop();self.playing=None
        self.placeholder.set_label("▶  Select a channel");self.live_badge.set_label("READY")
        self.player_status.set_label("Stopped")
    def fullscreen(self):
        if self.player.native:
            self.player.native_fullscreen();return
        active=not self.fullscreen_active
        self.show_fullscreen_view(active)
        if active:Gtk.Window.fullscreen(self)
        else:Gtk.Window.unfullscreen(self)
    def resize_video(self):
        if hasattr(self,"player"):self.player.set_fit(selected(self.size))
        if hasattr(self,"full_size") and self.full_size.get_selected()!=self.size.get_selected():
            self.full_size.set_selected(self.size.get_selected())
        if hasattr(self,"decoder"):self.save()
    def move_channel(self,n):
        if not self.visible:return
        cur=self.playing or self.selection
        idx=next((i for i,c in enumerate(self.visible) if cur and c.key==cur.key),-1)
        idx=(idx+n)%len(self.visible);self.selection=self.visible[idx];self.page=idx//PAGE
        self.render();self.details();self.play_selected()
    def about(self):
        d=Gtk.AboutDialog(transient_for=self,modal=True,program_name="freeTV",version="1.1.6 Flatpak",
                          comments="Live TV, public channel listings and XMLTV guides. Playback via embedded libmpv. Only use sources you are entitled to watch.",
                          website="https://github.com/chewygander/FreeTV")
        d.present()
    def close_window(self,*_):
        self.closed=True
        if self.hide_controls_id is not None:
            GLib.source_remove(self.hide_controls_id);self.hide_controls_id=None
        self.save();self.player.close()
        for e in (self.catalogue_executor,self.guide_executor,self.image_executor):e.shutdown(wait=False,cancel_futures=True)
        return False

class App(Gtk.Application):
    def __init__(self,smoke=False,native_smoke=False):
        super().__init__(application_id=ID,flags=Gio.ApplicationFlags.NON_UNIQUE if smoke else Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.smoke=smoke;self.native_smoke=native_smoke;self.win=None;self.smoke_ok=False
    def do_activate(self):
        if self.win:self.win.present();return
        provider=Gtk.CssProvider();provider.load_from_bytes(GLib.Bytes.new(CSS))
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(),provider,Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        if self.smoke:
            chosen=use_non_c_test_locale()
            print('GTK startup numeric locale:',chosen or 'non-C locale unavailable in test runtime')
        self.win=Window(self,self.smoke)
        for name,key,fun in [
            ("refresh","F5",self.win.refresh),("search","<Control>f",self.win.search.grab_focus),
            ("fullscreen","F11",self.win.fullscreen),("favorite","<Control>d",self.win.toggle_favorite),
            ("next","<Control>Down",lambda:self.win.move_channel(1)),("previous","<Control>Up",lambda:self.win.move_channel(-1))]:
            a=Gio.SimpleAction.new(name,None);a.connect("activate",lambda _a,_p,f=fun:f());self.add_action(a)
            self.set_accels_for_action("app."+name,[key])
        self.win.present()
        if not self.smoke:self.smoke_ok=True

def main(argv=None):
    argv=sys.argv[1:] if argv is None else argv
    if "--self-test" in argv:self_test();return 0
    app=App("--ui-smoke" in argv or "--native-smoke" in argv,native_smoke="--native-smoke" in argv)
    code=app.run([])
    return 1 if app.smoke and not app.smoke_ok else code
