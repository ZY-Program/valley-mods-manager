from __future__ import annotations

import os
import sys
from pathlib import Path

from .dpi import enable_high_dpi_awareness
from .web_api import WebApi


def run_web_app(initial_game_path: Path | None = None, dev_url: str | None = None) -> None:
    enable_high_dpi_awareness()

    import webview

    api = WebApi(initial_game_path=initial_game_path)
    url = dev_url or os.environ.get("VMM_WEB_DEV_URL") or _bundled_index_url()
    debug = bool(dev_url or os.environ.get("VMM_WEB_DEV_URL"))
    webview.create_window(
        "Valley Mods Manager",
        url,
        js_api=api,
        width=1420,
        height=860,
        min_size=(1120, 720),
    )
    webview.start(debug=debug)


def _bundled_index_url() -> str:
    index_path = _resource_root() / "web_dist" / "index.html"
    if not index_path.exists():
        development_index = Path(__file__).resolve().parents[1] / "web" / "dist" / "index.html"
        if development_index.exists():
            return development_index.as_uri()
        raise FileNotFoundError("Web UI build not found. Run npm install and npm run build in the web directory.")
    return index_path.as_uri()


def _resource_root() -> Path:
    if hasattr(sys, "_MEIPASS"):
        return Path(getattr(sys, "_MEIPASS"))
    return Path(__file__).resolve().parents[1]
