from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from .models import ScanResult


@dataclass
class ModScheme:
    name: str
    mods_path: str
    enabled_top_dirs: list[str]
    disabled_top_dirs: list[str]
    created_at: str
    note: str = ""
    game_path: str = ""

    @classmethod
    def from_scan(cls, name: str, scan: ScanResult, note: str = "") -> "ModScheme":
        enabled = sorted(key for key, state in scan.top_dirs.items() if state.enabled)
        disabled = sorted(key for key, state in scan.top_dirs.items() if not state.enabled)
        return cls(
            name=name,
            game_path=str(scan.game_path or ""),
            mods_path=str(scan.mods_path),
            enabled_top_dirs=enabled,
            disabled_top_dirs=disabled,
            created_at=datetime.now().isoformat(timespec="seconds"),
            note=note,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "game_path": self.game_path,
            "mods_path": self.mods_path,
            "enabled_top_dirs": self.enabled_top_dirs,
            "disabled_top_dirs": self.disabled_top_dirs,
            "created_at": self.created_at,
            "note": self.note,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ModScheme":
        return cls(
            name=str(data["name"]),
            game_path=str(data.get("game_path") or ""),
            mods_path=str(data.get("mods_path") or ""),
            enabled_top_dirs=list(data.get("enabled_top_dirs") or []),
            disabled_top_dirs=list(data.get("disabled_top_dirs") or []),
            created_at=str(data.get("created_at") or ""),
            note=str(data.get("note") or ""),
        )


@dataclass
class StateData:
    last_game_path: str = ""
    last_mods_path: str = ""
    schemes: dict[str, ModScheme] = field(default_factory=dict)
    snapshots: list[ModScheme] = field(default_factory=list)


class StateStore:
    def __init__(self, path: Path | None = None):
        self.path = path or default_state_path()
        self.data = StateData()
        self.load()

    def load(self) -> None:
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            raw_schemes = raw.get("schemes")
            if raw_schemes is None:
                raw_schemes = raw.get("profiles") or {}
            schemes = {
                name: ModScheme.from_dict(scheme)
                for name, scheme in raw_schemes.items()
            }
            snapshots = [ModScheme.from_dict(item) for item in raw.get("snapshots") or []]
            last_game_path = str(raw.get("last_game_path") or "")
            if not last_game_path and raw.get("last_mods_path"):
                last_game_path = _game_path_from_stored_path(Path(str(raw.get("last_mods_path") or "")))
            self.data = StateData(
                last_game_path=last_game_path,
                last_mods_path=str(raw.get("last_mods_path") or ""),
                schemes=schemes,
                snapshots=snapshots,
            )
        except Exception:  # noqa: BLE001 - start with clean state if corrupt.
            self.data = StateData()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "last_game_path": self.data.last_game_path,
            "last_mods_path": self.data.last_mods_path,
            "schemes": {name: scheme.to_dict() for name, scheme in self.data.schemes.items()},
            "snapshots": [snapshot.to_dict() for snapshot in self.data.snapshots[-20:]],
        }
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def set_last_mods_path(self, mods_path: Path) -> None:
        self.data.last_mods_path = str(mods_path)
        self.save()

    def set_last_game_path(self, game_path: Path) -> None:
        self.data.last_game_path = str(game_path)
        self.data.last_mods_path = str(game_path / "Mods")
        self.save()

    def save_scheme(self, scheme: ModScheme) -> None:
        self.data.schemes[scheme.name] = scheme
        self.save()

    def save_snapshot(self, scan: ScanResult, reason: str) -> ModScheme:
        name = f"snapshot-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
        snapshot = ModScheme.from_scan(name=name, scan=scan, note=reason)
        self.data.snapshots.append(snapshot)
        self.save()
        return snapshot


def default_state_path() -> Path:
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "ValleyModsManager" / "state.json"
    return Path.home() / ".valley_mods_manager" / "state.json"


def _game_path_from_stored_path(path: Path) -> str:
    if path.name.lower() == "mods":
        return str(path.parent)
    if (path / "Mods").exists():
        return str(path)
    return ""
