from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Iterable

from .jsonc import loads_jsonc
from .models import DependencyRef, ModNode, ParseError, ScanResult, TopDirState, VortexInfo

try:
    import winreg
except ImportError:  # pragma: no cover - Windows-only discovery path.
    winreg = None  # type: ignore[assignment]


DEFAULT_STEAM_APP_ID = "413150"


def discover_default_mods_path() -> Path | None:
    candidates = [
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Steam/steamapps/common/Stardew Valley/Mods",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Steam/steamapps/common/Stardew Valley/Mods",
        Path(r"D:\SteamLibrary\steamapps\common\Stardew Valley\Mods"),
        Path(r"E:\SteamLibrary\steamapps\common\Stardew Valley\Mods"),
        Path(r"D:\Steam\steamapps\common\Stardew Valley\Mods"),
        Path(r"E:\Steam\steamapps\common\Stardew Valley\Mods"),
    ]

    for steam_root in _steam_roots_from_registry():
        candidates.extend(_mods_paths_from_steam_library(steam_root))

    seen: set[Path] = set()
    for candidate in candidates:
        normalized = Path(candidate)
        if normalized in seen:
            continue
        seen.add(normalized)
        if normalized.exists() and normalized.is_dir():
            return normalized
    return None


def scan_mods(mods_path: str | Path) -> ScanResult:
    root = Path(mods_path)
    nodes: dict[str, ModNode] = {}
    top_dirs: dict[str, TopDirState] = {}
    parse_errors: list[ParseError] = []

    for manifest_path in _iter_manifest_files(root):
        try:
            node = _load_manifest(root, manifest_path)
        except Exception as exc:  # noqa: BLE001 - surface parser details in UI.
            parse_errors.append(ParseError(path=manifest_path, message=str(exc)))
            continue

        if node.unique_id in nodes:
            node.warnings.append(f"重复 UniqueID：{node.unique_id}")
            node.unique_id = f"{node.unique_id}#{len(nodes)}"

        nodes[node.unique_id] = node
        state = top_dirs.setdefault(
            node.top_dir_key,
            TopDirState(
                key=node.top_dir_key,
                actual_name=node.top_dir_actual,
                path=node.top_path,
                enabled=node.enabled,
            ),
        )
        state.node_ids.add(node.unique_id)
        state.enabled = state.enabled and node.enabled

    _canonicalize_dependency_ids(nodes)
    _finalize_dependencies(nodes)
    _compute_layers(nodes)
    return ScanResult(
        mods_path=root,
        nodes=nodes,
        top_dirs=top_dirs,
        parse_errors=parse_errors,
        vortex=_detect_vortex(root),
    )


def _steam_roots_from_registry() -> Iterable[Path]:
    if os.name != "nt" or winreg is None:
        return []

    roots: list[Path] = []
    registry_paths = [
        (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam"),
    ]
    for hive, subkey in registry_paths:
        try:
            with winreg.OpenKey(hive, subkey) as key:
                for value_name in ("SteamPath", "InstallPath"):
                    try:
                        value, _ = winreg.QueryValueEx(key, value_name)
                    except OSError:
                        continue
                    if value:
                        roots.append(Path(value))
        except OSError:
            continue
    return roots


def _mods_paths_from_steam_library(steam_root: Path) -> list[Path]:
    library_file = steam_root / "steamapps/libraryfolders.vdf"
    roots = [steam_root]
    if library_file.exists():
        text = library_file.read_text(encoding="utf-8", errors="ignore")
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith('"path"'):
                parts = stripped.split('"')
                if len(parts) >= 4:
                    roots.append(Path(parts[3].replace("\\\\", "\\")))

    return [root / "steamapps/common/Stardew Valley/Mods" for root in roots]


def _iter_manifest_files(root: Path) -> Iterable[Path]:
    if not root.exists():
        return []
    matches: list[Path] = []
    for current_root, _, files in os.walk(root):
        for file_name in files:
            if file_name.lower() == "manifest.json":
                matches.append(Path(current_root) / file_name)
    return matches


def _load_manifest(mods_root: Path, manifest_path: Path) -> ModNode:
    data = loads_jsonc(manifest_path.read_text(encoding="utf-8-sig", errors="replace"))
    if not isinstance(data, dict):
        raise ValueError("manifest root is not an object")

    rel_parts = manifest_path.parent.relative_to(mods_root).parts
    if not rel_parts:
        raise ValueError("manifest is directly inside Mods root")

    top_actual = rel_parts[0]
    top_key = top_actual[1:] if top_actual.startswith(".") else top_actual
    enabled = not any(part.startswith(".") for part in rel_parts)
    top_path = mods_root / top_actual

    unique_id = str(data.get("UniqueID") or data.get("Name") or manifest_path.parent.name)
    name = str(data.get("Name") or unique_id)
    version = str(data.get("Version") or "")
    content_pack_for = _content_pack_for(data.get("ContentPackFor"))
    dependencies = _dependencies(data.get("Dependencies"))
    if content_pack_for:
        dependencies.append(DependencyRef(unique_id=content_pack_for, required=True, source="content_pack_for"))

    return ModNode(
        unique_id=unique_id,
        name=name,
        version=version,
        manifest_path=manifest_path,
        top_dir_actual=top_actual,
        top_dir_key=top_key,
        top_path=top_path,
        enabled=enabled,
        has_dll=_has_dll(manifest_path.parent),
        is_content_pack=bool(content_pack_for),
        content_pack_for=content_pack_for,
        dependencies=dependencies,
    )


def _content_pack_for(value: Any) -> str | None:
    if isinstance(value, dict) and value.get("UniqueID"):
        return str(value["UniqueID"])
    return None


def _dependencies(value: Any) -> list[DependencyRef]:
    if value is None:
        return []
    items = value if isinstance(value, list) else [value]
    refs: list[DependencyRef] = []
    for item in items:
        if not isinstance(item, dict) or not item.get("UniqueID"):
            continue
        refs.append(
            DependencyRef(
                unique_id=str(item["UniqueID"]),
                required=_as_bool(item.get("IsRequired"), default=True),
                minimum_version=str(item["MinimumVersion"]) if item.get("MinimumVersion") else None,
                source="dependency",
            )
        )
    return refs


def _as_bool(value: Any, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() not in {"false", "0", "no"}
    return bool(value)


def _has_dll(folder: Path) -> bool:
    try:
        return any(child.is_file() and child.suffix.lower() == ".dll" for child in folder.iterdir())
    except OSError:
        return False


def _finalize_dependencies(nodes: dict[str, ModNode]) -> None:
    for node in nodes.values():
        for dep in node.dependencies:
            target = nodes.get(dep.unique_id)
            if target:
                target.dependents.add(node.unique_id)
                if node.enabled and not target.enabled:
                    if dep.required:
                        node.disabled_required.append(dep.unique_id)
                    else:
                        node.disabled_optional.append(dep.unique_id)
            elif dep.required:
                node.missing_required.append(dep.unique_id)
            else:
                node.missing_optional.append(dep.unique_id)


def _canonicalize_dependency_ids(nodes: dict[str, ModNode]) -> None:
    canonical = {uid.lower(): uid for uid in nodes}
    for node in nodes.values():
        normalized: list[DependencyRef] = []
        for dep in node.dependencies:
            resolved = canonical.get(dep.unique_id.lower(), dep.unique_id)
            normalized.append(
                DependencyRef(
                    unique_id=resolved,
                    required=dep.required,
                    minimum_version=dep.minimum_version,
                    source=dep.source,
                )
            )
        node.dependencies = normalized


def _compute_layers(nodes: dict[str, ModNode]) -> None:
    cache: dict[str, int] = {}
    visiting: set[str] = set()

    def layer_for(uid: str) -> int:
        if uid in cache:
            return cache[uid]
        if uid in visiting:
            nodes[uid].warnings.append("检测到依赖循环")
            return 0

        visiting.add(uid)
        dep_layers = [
            layer_for(dep.unique_id)
            for dep in nodes[uid].dependencies
            if dep.unique_id in nodes
        ]
        visiting.remove(uid)
        cache[uid] = 1 + max(dep_layers) if dep_layers else 0
        return cache[uid]

    for uid, node in nodes.items():
        node.layer = layer_for(uid)


def _detect_vortex(mods_path: Path) -> VortexInfo | None:
    deployment = mods_path / "vortex.deployment.json"
    if not deployment.exists():
        return None
    try:
        data = json.loads(deployment.read_text(encoding="utf-8", errors="replace"))
        files = data.get("files") or []
        return VortexInfo(
            path=deployment,
            deployment_method=data.get("deploymentMethod"),
            staging_path=data.get("stagingPath"),
            target_path=data.get("targetPath"),
            file_count=len(files) if isinstance(files, list) else 0,
        )
    except Exception:  # noqa: BLE001 - Vortex detection is non-critical.
        return VortexInfo(path=deployment, deployment_method=None, staging_path=None, target_path=None, file_count=0)
