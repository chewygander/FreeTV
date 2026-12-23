import locale
import unittest
from unittest.mock import Mock, patch
from freetv_flatpak.mpv_locale import create_mpv_handle

class MpvLocaleTests(unittest.TestCase):
    def test_sets_numeric_before_real_handle_creation(self):
        actions=[]
        with patch("freetv_flatpak.mpv_locale.locale.setlocale", side_effect=lambda category,value:actions.append((category,value))):
            handle=create_mpv_handle(lambda:actions.append("create") or 123)
        self.assertEqual(actions,[(locale.LC_NUMERIC,"C"),"create"])
        self.assertEqual(handle,123)

    def test_real_numeric_locale_is_c(self):
        original=locale.setlocale(locale.LC_NUMERIC)
        messages=locale.setlocale(locale.LC_MESSAGES)
        try:
            self.assertEqual(create_mpv_handle(lambda:locale.setlocale(locale.LC_NUMERIC)),"C")
            self.assertEqual(locale.setlocale(locale.LC_MESSAGES),messages)
        finally:
            locale.setlocale(locale.LC_NUMERIC,original)
