from __future__ import annotations

import ctypes
import os
from pathlib import Path


BIF_RETURNONLYFSDIRS = 0x0001
BIF_EDITBOX = 0x0010
BIF_NEWDIALOGSTYLE = 0x0040
BIF_NONEWFOLDERBUTTON = 0x0200
BFFM_INITIALIZED = 1
BFFM_SETSELECTIONW = 0x0467


class BROWSEINFOW(ctypes.Structure):
    _fields_ = [
        ("hwndOwner", ctypes.c_void_p),
        ("pidlRoot", ctypes.c_void_p),
        ("pszDisplayName", ctypes.c_wchar_p),
        ("lpszTitle", ctypes.c_wchar_p),
        ("ulFlags", ctypes.c_uint),
        ("lpfn", ctypes.c_void_p),
        ("lParam", ctypes.c_void_p),
        ("iImage", ctypes.c_int),
    ]


BrowseCallback = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)(
    ctypes.c_int,
    ctypes.c_void_p,
    ctypes.c_uint,
    ctypes.c_void_p,
    ctypes.c_void_p,
)


def choose_directory(title: str, initial_dir: str | Path | None = None, owner_title: str = "Valley Mods Manager") -> Path | None:
    if os.name != "nt":
        return None

    initial_path = _existing_directory(initial_dir)
    shell32 = ctypes.windll.shell32
    ole32 = ctypes.windll.ole32

    shell32.SHBrowseForFolderW.argtypes = [ctypes.POINTER(BROWSEINFOW)]
    shell32.SHBrowseForFolderW.restype = ctypes.c_void_p
    shell32.SHGetPathFromIDListW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
    shell32.SHGetPathFromIDListW.restype = ctypes.c_int
    ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]

    ole_result = ole32.OleInitialize(None)
    ole_initialized = ole_result in (0, 1)
    callback = _make_initial_directory_callback(initial_path)
    display_name = ctypes.create_unicode_buffer(32768)
    browse_info = BROWSEINFOW(
        hwndOwner=_find_window_by_title(owner_title),
        pidlRoot=None,
        pszDisplayName=ctypes.cast(display_name, ctypes.c_wchar_p),
        lpszTitle=title,
        ulFlags=BIF_RETURNONLYFSDIRS | BIF_EDITBOX | BIF_NEWDIALOGSTYLE | BIF_NONEWFOLDERBUTTON,
        lpfn=ctypes.cast(callback, ctypes.c_void_p),
        lParam=None,
        iImage=0,
    )

    pidl = None
    try:
        pidl = shell32.SHBrowseForFolderW(ctypes.byref(browse_info))
        if not pidl:
            return None

        path_buffer = ctypes.create_unicode_buffer(32768)
        if not shell32.SHGetPathFromIDListW(pidl, path_buffer):
            return None
        path = Path(path_buffer.value)
        return path if path.exists() and path.is_dir() else None
    finally:
        if pidl:
            ole32.CoTaskMemFree(pidl)
        if ole_initialized:
            ole32.OleUninitialize()


def _make_initial_directory_callback(initial_path: Path | None) -> BrowseCallback:
    initial_text = str(initial_path) if initial_path else ""

    def callback(hwnd: ctypes.c_void_p, message: int, _lparam: ctypes.c_void_p, _data: ctypes.c_void_p) -> int:
        if message == BFFM_INITIALIZED and initial_text:
            user32 = ctypes.windll.user32
            user32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_wchar_p]
            user32.SendMessageW.restype = ctypes.c_void_p
            user32.SendMessageW(hwnd, BFFM_SETSELECTIONW, 1, initial_text)
        return 0

    return BrowseCallback(callback)


def _existing_directory(path: str | Path | None) -> Path | None:
    if not path:
        return None
    candidate = Path(path)
    if candidate.exists() and candidate.is_dir():
        return candidate
    return None


def _find_window_by_title(title: str) -> int:
    try:
        return int(ctypes.windll.user32.FindWindowW(None, title))
    except Exception:
        return 0
