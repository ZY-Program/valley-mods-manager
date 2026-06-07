from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class DependencyRef:
    unique_id: str
    required: bool = True
    minimum_version: str | None = None
    source: str = "dependency"


@dataclass
class ModNode:
    unique_id: str
    name: str
    version: str
    manifest_path: Path
    top_dir_actual: str
    top_dir_key: str
    top_path: Path
    enabled: bool
    has_dll: bool
    is_content_pack: bool
    content_pack_for: str | None
    dependencies: list[DependencyRef] = field(default_factory=list)
    dependents: set[str] = field(default_factory=set)
    layer: int = 0
    missing_required: list[str] = field(default_factory=list)
    missing_optional: list[str] = field(default_factory=list)
    disabled_required: list[str] = field(default_factory=list)
    disabled_optional: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def display_name(self) -> str:
        if self.name and self.name != self.unique_id:
            return f"{self.name}\n{self.unique_id}"
        return self.unique_id


@dataclass
class TopDirState:
    key: str
    actual_name: str
    path: Path
    enabled: bool
    node_ids: set[str] = field(default_factory=set)


@dataclass
class ParseError:
    path: Path
    message: str


@dataclass
class VortexInfo:
    path: Path
    deployment_method: str | None
    staging_path: str | None
    target_path: str | None
    file_count: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": str(self.path),
            "deployment_method": self.deployment_method,
            "staging_path": self.staging_path,
            "target_path": self.target_path,
            "file_count": self.file_count,
        }


@dataclass
class SmapiInfo:
    game_path: Path
    executable_path: Path | None
    config_path: Path | None
    internal_path: Path | None = None

    @property
    def installed(self) -> bool:
        return self.executable_path is not None or self.config_path is not None or self.internal_path is not None

    def to_dict(self) -> dict[str, Any]:
        return {
            "game_path": str(self.game_path),
            "executable_path": str(self.executable_path) if self.executable_path else None,
            "config_path": str(self.config_path) if self.config_path else None,
            "internal_path": str(self.internal_path) if self.internal_path else None,
            "installed": self.installed,
        }


@dataclass
class ScanResult:
    mods_path: Path
    nodes: dict[str, ModNode]
    top_dirs: dict[str, TopDirState]
    parse_errors: list[ParseError]
    game_path: Path | None = None
    smapi: SmapiInfo | None = None
    vortex: VortexInfo | None = None

    def nodes_for_top(self, top_key: str) -> list[ModNode]:
        state = self.top_dirs.get(top_key)
        if not state:
            return []
        return [self.nodes[uid] for uid in sorted(state.node_ids, key=lambda uid: self.nodes[uid].name.lower())]
