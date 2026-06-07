from __future__ import annotations

import argparse
import importlib
import json
from pathlib import Path

from valley_mods_manager.scanner import discover_default_game_path, scan_game, scan_mods


def main() -> None:
    parser = argparse.ArgumentParser(description="Valley Mods Manager")
    parser.add_argument("--game-path", help="Path to Stardew Valley game directory")
    parser.add_argument("--mods-path", help="Path to Stardew Valley Mods directory (legacy)")
    parser.add_argument("--summary", action="store_true", help="Print a read-only scan summary and exit")
    parser.add_argument("--tk", action="store_true", help="Use the legacy Tkinter UI")
    args = parser.parse_args()

    if args.summary:
        if args.mods_path:
            result = scan_mods(Path(args.mods_path))
        else:
            game_path = Path(args.game_path) if args.game_path else discover_default_game_path()
            result = scan_game(game_path) if game_path else None
        if result is None:
            print(json.dumps({"error": "Game path not found"}, ensure_ascii=False, indent=2))
            return

        spacecore_refs = [
            {
                "mod": node.name,
                "unique_id": node.unique_id,
                "top_dir": node.top_dir_key,
                "required": dep.required,
            }
            for node in result.nodes.values()
            for dep in node.dependencies
            if dep.unique_id == "spacechase0.SpaceCore"
        ]
        payload = {
            "game_path": str(result.game_path) if result.game_path else None,
            "mods_path": str(result.mods_path),
            "smapi": result.smapi.to_dict() if result.smapi else None,
            "manifest_count": len(result.nodes),
            "top_dir_count": len(result.top_dirs),
            "parse_error_count": len(result.parse_errors),
            "missing_required_count": sum(len(node.missing_required) for node in result.nodes.values()),
            "missing_optional_count": sum(len(node.missing_optional) for node in result.nodes.values()),
            "spacecore_dependents": spacecore_refs,
            "vortex": result.vortex.to_dict() if result.vortex else None,
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return

    initial_game_path = Path(args.game_path) if args.game_path else _legacy_game_path(args.mods_path)

    if args.tk:
        run_app = importlib.import_module("valley_mods_manager.app").run_app
        run_app(initial_game_path=initial_game_path)
    else:
        from valley_mods_manager.dpi import enable_high_dpi_awareness

        enable_high_dpi_awareness()
        from valley_mods_manager.dpg_app import run_dpg_app

        run_dpg_app(initial_game_path=initial_game_path)

def _legacy_game_path(mods_path: str | None) -> Path | None:
    if not mods_path:
        return None
    path = Path(mods_path)
    return path.parent if path.name.lower() == "mods" else path


if __name__ == "__main__":
    main()
