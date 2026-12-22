from __future__ import annotations

import ctypes
import sys


def enable_rounded_window(window: object) -> None:
    if sys.platform != "win32":
        return
    try:
        hwnd = int(window.winId())
        preference = ctypes.c_int(2)  # DWMWCP_ROUND
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd,
            33,  # DWMWA_WINDOW_CORNER_PREFERENCE
            ctypes.byref(preference),
            ctypes.sizeof(preference),
        )
    except (AttributeError, OSError):
        pass
