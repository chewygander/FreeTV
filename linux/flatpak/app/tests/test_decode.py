import unittest
from freetv_flatpak.decode import decoder_options,decoder_label,gpu_required,mode_id,is_software_gl,render_options,LOW_POWER_RENDER,video_stats
from freetv_flatpak.recovery import Recovery

class DecoderTests(unittest.TestCase):
    def test_gpu_first(self):
        self.assertEqual(decoder_options("auto")["hwdec"],"vaapi,vaapi-copy,auto")
        self.assertEqual(mode_id(None),"auto")
        self.assertEqual(mode_id("unknown"),"auto")
    def test_gpu_only(self):
        for mode in ("vaapi","vaapi-copy","intel-low"):
            self.assertTrue(gpu_required(mode))
            self.assertEqual(decoder_options(mode)["hwdec-software-fallback"],"no")
        self.assertFalse(gpu_required("auto"))
        self.assertEqual(decoder_options("software")["hwdec"],"no")
    def test_decoder_indicators(self):
        self.assertEqual(decoder_label("no"),"CPU decoding")
        self.assertIn("GPU decoding",decoder_label("vaapi"))
        self.assertIn("copy-back",decoder_label("vaapi-copy"))
        self.assertEqual(decoder_label(""),"Checking decoder")
        self.assertEqual(decoder_label("no",False),"Audio only")
        self.assertTrue(is_software_gl("llvmpipe (LLVM)"))
        self.assertFalse(is_software_gl("Mesa Intel(R) HD Graphics 500"))
    def test_reconnect_preserves_gpu_and_cpu_selection(self):
        for selected in (True,False):
            r=Recovery(software=selected)
            self.assertEqual([r.retry(),r.retry(),r.retry()],[1,2,None])
            self.assertEqual(r.software,selected)

    def test_low_power_scaling_restores_defaults(self):
        defaults={k:"original" for k in LOW_POWER_RENDER}
        self.assertEqual(decoder_options("intel-low")["hwdec"],"vaapi-copy")
        self.assertEqual(render_options("intel-low",defaults)["scale"],"bilinear")
        self.assertEqual(render_options("auto",defaults),defaults)
        self.assertEqual(render_options("software",defaults),defaults)
        self.assertEqual(video_stats(24.9,"3","25"),"Render 25 fps · source 25 fps · 3 dropped")
        self.assertEqual(video_stats(24.9,None,"nan"),"Render 25 fps")
