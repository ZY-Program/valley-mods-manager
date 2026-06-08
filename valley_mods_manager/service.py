from __future__ import annotations

import uuid
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .actions import ActionPlan, ActionPlanner, apply_action_plan
from .models import ScanResult
from .native_dialogs import choose_directory
from .scanner import discover_default_game_path, scan_game as scan_game_path
from .state import Profile, StateStore
from .view_model import STATUS_FILTERS, build_view_model, plan_dto


class ValleyService:
    def __init__(
        self,
        initial_game_path: Path | None = None,
        store: StateStore | None = None,
    ):
        self.store = store or StateStore()
        self.game_path = str(initial_game_path or self._initial_game_path() or "")
        self.scan: ScanResult | None = None
        self.planner: ActionPlanner | None = None
        self.search_text = ""
        self.status_filter = STATUS_FILTERS[0]
        self.pending_plans: dict[str, tuple[ActionPlan, str]] = {}

    def load_app(self) -> dict[str, Any]:
        if self.game_path:
            return self._scan_path(self.game_path)
        return self._ok_state(message="请选择 Stardew Valley 游戏目录。")

    def scan_game(self, request: Mapping[str, Any] | None) -> dict[str, Any]:
        request = self._request(request)
        return self._scan_path(str(request.get("game_path") or ""))

    def set_view_options(self, request: Mapping[str, Any] | None) -> dict[str, Any]:
        request = self._request(request)
        if "search" in request:
            self.search_text = str(request.get("search") or "")
        if "status_filter" in request:
            status_filter = str(request.get("status_filter") or "")
            self.status_filter = status_filter if status_filter in STATUS_FILTERS else STATUS_FILTERS[0]
        return self._ok_state()

    def choose_game_directory(self) -> dict[str, Any]:
        selected = choose_directory("选择 Stardew Valley 游戏根目录", self.game_path)
        return {"ok": True, "path": str(selected) if selected else None}

    def save_profile(self, request: Mapping[str, Any] | None) -> dict[str, Any]:
        if not self.scan:
            return self._error("请先扫描游戏目录。")
        request = self._request(request)
        profile_name = str(request.get("name") or "").strip()
        if not profile_name:
            return self._error("配置组名称不能为空。")
        profile = Profile.from_scan(name=profile_name, scan=self.scan)
        self.store.save_profile(profile)
        return self._ok_state(message=f"配置组已保存：{profile.name}")

    def preview_action(self, request: Mapping[str, Any] | None) -> dict[str, Any]:
        if not self.scan or not self.planner:
            return self._error("请先扫描游戏目录。")

        request = self._request(request)
        kind = str(request.get("kind") or "")
        target = str(request.get("target") or "")
        if kind == "disable_top":
            return self._plan_response(self.planner.disable_top(target))
        if kind == "enable_top":
            return self._plan_response(self.planner.enable_top(target))
        if kind == "apply_profile":
            return self._plan_apply_profile(target)
        return self._error("未知操作类型。")

    def apply_plan(self, request: Mapping[str, Any] | None) -> dict[str, Any]:
        if not self.scan:
            return self._error("请先扫描游戏目录。")
        request = self._request(request)
        entry = self.pending_plans.pop(str(request.get("plan_id") or ""), None)
        if not entry:
            return self._error("操作计划不存在或已失效。")

        plan, snapshot_reason = entry
        if plan.blocked:
            return self._error("操作计划已被阻止，不能应用。")
        try:
            self.store.save_snapshot(self.scan, snapshot_reason)
            apply_action_plan(plan)
            if not self.game_path:
                return self._ok_state(message="操作已应用。")
            return self._scan_path(self.game_path, message="操作已应用。")
        except Exception as exc:  # noqa: BLE001 - surface filesystem failures to UI.
            return self._error(str(exc))

    def _scan_path(self, game_path: str, message: str | None = None) -> dict[str, Any]:
        if not game_path:
            return self._error("请选择有效的 Stardew Valley 游戏根目录。")
        path = Path(game_path)
        if not path.exists() or not path.is_dir():
            return self._error("请选择有效的 Stardew Valley 游戏根目录。")
        try:
            self.scan = scan_game_path(path)
            self.planner = ActionPlanner(self.scan)
            self.game_path = str(path)
            self.store.set_last_game_path(path)
            self.pending_plans.clear()
            return self._ok_state(message=message or self._scan_message())
        except Exception as exc:  # noqa: BLE001 - pywebview should receive JSON, not exceptions.
            return self._error(str(exc))

    def _initial_game_path(self) -> Path | None:
        if self.store.data.last_game_path:
            stored = Path(self.store.data.last_game_path)
            if stored.exists():
                return stored
        return discover_default_game_path()

    def _request(self, request: Mapping[str, Any] | None) -> Mapping[str, Any]:
        return request if isinstance(request, Mapping) else {}

    def _plan_apply_profile(self, name: str) -> dict[str, Any]:
        profile = self.store.data.profiles.get(name)
        if not profile:
            return self._error("请选择一个配置组。")
        plan = self.planner.apply_profile(profile) if self.planner else None
        if plan is None:
            return self._error("请先扫描游戏目录。")
        if self.scan and Path(profile.mods_path) != self.scan.mods_path:
            plan.warnings.append("该配置组来自另一个 Mods 目录，请确认后再应用。")
        return self._plan_response(plan, snapshot_reason=f"应用配置组前：{profile.name}")

    def _ok_state(self, message: str | None = None) -> dict[str, Any]:
        return {
            "ok": True,
            "message": message or "",
            "state": self._view_model(),
        }

    def _error(self, message: str) -> dict[str, Any]:
        return {
            "ok": False,
            "error": message,
            "state": self._view_model(),
        }

    def _plan_response(self, plan: ActionPlan, snapshot_reason: str | None = None) -> dict[str, Any]:
        plan_id = str(uuid.uuid4())
        self.pending_plans[plan_id] = (plan, snapshot_reason or plan.title)
        return {"ok": True, "plan": plan_dto(plan, plan_id)}

    def _view_model(self) -> dict[str, Any]:
        return build_view_model(
            self.scan,
            game_path=self.game_path,
            search_text=self.search_text,
            status_filter=self.status_filter,
            profiles=self.store.data.profiles,
        )

    def _scan_message(self) -> str:
        if not self.scan:
            return ""
        smapi_status = "已检测到 SMAPI" if self.scan.smapi and self.scan.smapi.installed else "未检测到 SMAPI"
        return f"已扫描 {len(self.scan.nodes)} 个组件，{len(self.scan.top_dirs)} 个顶层模组组；{smapi_status}。"
