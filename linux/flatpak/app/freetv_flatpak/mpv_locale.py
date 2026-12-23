"""libmpv needs a C numeric locale after GTK initializes."""
import locale

def create_mpv_handle(create):
    # GTK can activate the user's locale even after the launcher sets LC_NUMERIC.
    # Keep LC_NUMERIC=C for the entire lifetime of libmpv, without changing
    # LC_MESSAGES, LC_CTYPE or the application's channel-language preference.
    locale.setlocale(locale.LC_NUMERIC, "C")
    return create()

def use_non_c_test_locale():
    """Exercise real non-C startup where the runtime supplies that locale."""
    for choice in ("en_GB.UTF-8", "en_US.UTF-8", "de_DE.UTF-8", "fr_FR.UTF-8"):
        try:
            actual=locale.setlocale(locale.LC_NUMERIC,choice)
            if actual not in ("C","C.UTF-8","POSIX"):
                return actual
        except locale.Error:
            pass
    return None
