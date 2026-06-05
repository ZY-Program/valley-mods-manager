from __future__ import annotations

import ctypes
import os


def enable_high_dpi_awareness() -> None:
    """Prefer crisp per-monitor rendering on Windows high-DPI displays."""
    if os.name != "nt":
        return

    try:
        # PER_MONITOR_AWARE_V2. This must happen before the UI is created.
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        return
    except Exception:
        pass

    try:
        # PROCESS_PER_MONITOR_DPI_AWARE.
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass

    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        return


def get_system_dpi_scale() -> float:
    if os.name != "nt":
        return 1.0

    try:
        dpi = ctypes.windll.user32.GetDpiForSystem()
        if dpi:
            return max(1.0, float(dpi) / 96.0)
    except Exception:
        pass

    try:
        user32 = ctypes.windll.user32
        gdi32 = ctypes.windll.gdi32
        desktop_dc = user32.GetDC(0)
        dpi = gdi32.GetDeviceCaps(desktop_dc, 88)
        user32.ReleaseDC(0, desktop_dc)
        if dpi:
            return max(1.0, float(dpi) / 96.0)
    except Exception:
        pass

    return 1.0
