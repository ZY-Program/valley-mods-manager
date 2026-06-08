from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from .service import ValleyService
from .state import StateStore


class WebApi:
    def __init__(
        self,
        initial_game_path: Path | None = None,
        store: StateStore | None = None,
        service: ValleyService | None = None,
    ):
        self.service = service or ValleyService(initial_game_path=initial_game_path, store=store)

    def load_app(self) -> dict[str, Any]:
        return self.service.load_app()

    def scan_game(self, request: Mapping[str, Any] | None = None) -> dict[str, Any]:
        return self.service.scan_game(request)

    def set_view_options(self, request: Mapping[str, Any] | None = None) -> dict[str, Any]:
        return self.service.set_view_options(request)

    def choose_game_directory(self) -> dict[str, Any]:
        return self.service.choose_game_directory()

    def save_profile(self, request: Mapping[str, Any] | None = None) -> dict[str, Any]:
        return self.service.save_profile(request)

    def preview_action(self, request: Mapping[str, Any] | None = None) -> dict[str, Any]:
        return self.service.preview_action(request)

    def apply_plan(self, request: Mapping[str, Any] | None = None) -> dict[str, Any]:
        return self.service.apply_plan(request)
