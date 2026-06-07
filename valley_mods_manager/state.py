from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from .models import ScanResult


@dataclass
class Profile:
    name: str
    mods_path: str
    enabled_top_dirs: list[str]
    disabled_top_dirs: list[str]
    created_at: str
    note: str = ""
    game_path: str = ""

    @classmethod
    def from_scan(cls, name: str, scan: ScanResult, note: str = "") -> "Profile":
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
    def from_dict(cls, data: dict[str, Any]) -> "Profile":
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
    profiles: dict[str, Profile] = field(default_factory=dict)
    snapshots: list[Profile] = field(default_factory=list)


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
            profiles = {
                name: Profile.from_dict(profile)
                for name, profile in (raw.get("profiles") or {}).items()
            }
            snapshots = [Profile.from_dict(item) for item in raw.get("snapshots") or []]
            last_game_path = str(raw.get("last_game_path") or "")
            if not last_game_path and raw.get("last_mods_path"):
                last_game_path = _game_path_from_stored_path(Path(str(raw.get("last_mods_path") or "")))
            self.data = StateData(
                last_game_path=last_game_path,
                last_mods_path=str(raw.get("last_mods_path") or ""),
                profiles=profiles,
                snapshots=snapshots,
            )
        except Exception:  # noqa: BLE001 - start with clean state if corrupt.
            self.data = StateData()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "last_game_path": self.data.last_game_path,
            "last_mods_path": self.data.last_mods_path,
            "profiles": {name: profile.to_dict() for name, profile in self.data.profiles.items()},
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

    def save_profile(self, profile: Profile) -> None:
        self.data.profiles[profile.name] = profile
        self.save()

    def save_snapshot(self, scan: ScanResult, reason: str) -> Profile:
        name = f"snapshot-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
        snapshot = Profile.from_scan(name=name, scan=scan, note=reason)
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
