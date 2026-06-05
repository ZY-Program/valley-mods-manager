from __future__ import annotations

import ctypes
import os


DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_USE_IMMERSIVE_DARK_MODE_BEFORE_20H1 = 19
DWMWA_CAPTION_COLOR = 35
DWMWA_BORDER_COLOR = 34
DWMWA_TEXT_COLOR = 36


def apply_windows_dark_titlebar(title: str = "Valley Mods Manager") -> bool:
    if os.name != "nt":
        return False

    hwnd = _find_window_by_title(title)
    if not hwnd:
        return False

    dark = ctypes.c_int(1)
    _dwm_set_window_attribute(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, dark)
    _dwm_set_window_attribute(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE_BEFORE_20H1, dark)

    caption = ctypes.c_int(_rgb_to_colorref(18, 22, 28))
    border = ctypes.c_int(_rgb_to_colorref(50, 63, 78))
    text = ctypes.c_int(_rgb_to_colorref(224, 231, 239))
    _dwm_set_window_attribute(hwnd, DWMWA_CAPTION_COLOR, caption)
    _dwm_set_window_attribute(hwnd, DWMWA_BORDER_COLOR, border)
    _dwm_set_window_attribute(hwnd, DWMWA_TEXT_COLOR, text)
    return True


def _find_window_by_title(title: str) -> int:
    try:
        return int(ctypes.windll.user32.FindWindowW(None, title))
    except Exception:
        return 0


def _dwm_set_window_attribute(hwnd: int, attribute: int, value: ctypes.c_int) -> None:
    try:
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(hwnd),
            ctypes.c_uint(attribute),
            ctypes.byref(value),
            ctypes.sizeof(value),
        )
    except Exception:
        return


def _rgb_to_colorref(red: int, green: int, blue: int) -> int:
    return red | (green << 8) | (blue << 16)
