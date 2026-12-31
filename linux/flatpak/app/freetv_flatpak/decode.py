"""Hardware decode policy and truthful playback status (no GTK dependency)."""
MODES = {
    "auto": ("GPU preferred", "vaapi,vaapi-copy,auto", False),
    "vaapi": ("Intel / VA-API only", "vaapi,vaapi-copy", True),
    "vaapi-copy": ("VA-API copy-back only", "vaapi-copy", True),
    "intel-low": ("Low-power Intel mode", "vaapi-copy", True),
    "embedded-intel": ("Integrated Intel GPU (experimental)", "vaapi", True),
    "native-intel": ("Native MPV (Intel)", "vaapi,vaapi-copy", True),
    "software": ("Software decode (CPU)", "no", False),
}
MODE_IDS = tuple(MODES)
MODE_LABELS = tuple(v[0] for v in MODES.values())

def mode_id(mode):
    return mode if mode in MODES else "auto"

def decoder_options(mode):
    _, value, required = MODES[mode_id(mode)]
    return {"hwdec": value, "hwdec-software-fallback": "no" if required else "3"}

def gpu_required(mode):
    return MODES[mode_id(mode)][2]

def decoder_label(current, video=True):
    if not video:
        return "Audio only"
    if not current:
        return "Checking decoder"
    if current == "no":
        return "CPU decoding"
    if current == "vaapi":
        return "GPU decoding · VA-API"
    if current == "vaapi-copy":
        return "GPU decoding · VA-API copy-back"
    return "GPU decoding · " + current

def is_software_gl(renderer):
    return any(x in (renderer or "").lower() for x in ("llvmpipe", "softpipe", "swrast", "software rasterizer"))

# Use cheap GPU scaling and avoid extra passes on older integrated GPUs.
LOW_POWER_RENDER = {
    "scale": "bilinear", "cscale": "bilinear", "dscale": "bilinear",
    "correct-downscaling": "no", "linear-downscaling": "no",
    "sigmoid-upscaling": "no", "deband": "no", "interpolation": "no",
}

def render_options(mode, defaults):
    return LOW_POWER_RENDER.copy() if mode_id(mode) in ("intel-low","native-intel","embedded-intel") else defaults.copy()

def video_stats(render_fps, dropped, source_fps):
    def number(value):
        try:
            n = float(value)
            return n if 0 <= n < 1e12 else None
        except (ValueError, TypeError):
            return None
    parts = [f"Render {render_fps:.0f} fps"]
    fps, drops = number(source_fps), number(dropped)
    if fps: parts.append(f"source {fps:.0f} fps")
    if drops is not None: parts.append(f"{int(drops)} dropped")
    return " · ".join(parts)

def is_native(mode):
    return mode_id(mode) == "native-intel"

def is_direct_embedded(mode):
    return mode_id(mode) == "embedded-intel"

def native_stats(measured, dropped):
    parts=[]
    try:
        fps=float(measured)
        if 0 < fps < 1000: parts.append(f"Decoded {fps:.0f} fps (estimated)")
    except (ValueError,TypeError): pass
    try:
        n=int(dropped)
        if n >= 0: parts.append(f"{n} dropped")
    except (ValueError,TypeError):pass
    return " · ".join(parts)
