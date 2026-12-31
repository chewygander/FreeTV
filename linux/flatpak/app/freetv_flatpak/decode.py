"""Hardware decode policy and truthful playback status (no GTK dependency)."""
MODES = {
    "auto": ("GPU preferred", "vaapi,vaapi-copy,auto", False),
    "vaapi": ("Intel / VA-API only", "vaapi,vaapi-copy", True),
    "vaapi-copy": ("VA-API copy-back only", "vaapi-copy", True),
    "software": ("Software decode (CPU)", "no", False),
}
MODE_IDS = tuple(MODES)
MODE_LABELS = tuple(v[0] for v in MODES.values())

def mode_id(mode):
    return mode if mode in MODES else "auto"

def decoder_options(mode):
    _, value, required = MODES[mode_id(mode)]
    return {"hwdec": value, "hwdec-software-fallback": "no" if required else "yes"}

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
