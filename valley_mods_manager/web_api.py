from __future__ import annotations

import uuid
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .actions import ActionPlan, ActionPlanner, apply_action_plan
from .graph_layout import (
    GraphLayout,
    RouteGraphInfo,
    build_route_graph_layout,
    matching_nodes,
)
from .models import DependencyRef, ModNode, ScanResult
from .native_dialogs import choose_directory
from .package_summary import PackageSummary, build_package_summaries
from .scanner import discover_default_game_path, scan_game
from .state import Profile, StateStore


STATUS_FILTERS = ["全部", "启用", "禁用", "风险", "DLL", "内容包"]


class WebApi:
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
        self.status_filter = "全部"
        self.pending_plans: dict[str, tuple[ActionPlan, str]] = {}

    def get_initial_state(self) -> dict[str, Any]:
        if self.game_path:
            return self._scan_path(self.game_path)
        return self._ok_state(message="请选择 Stardew Valley 游戏目录。")

    def scan_game_path(self, game_path: str) -> dict[str, Any]:
        return self._scan_path(game_path)

    def set_filter(self, search: str = "", status_filter: str = "全部") -> dict[str, Any]:
        self.search_text = str(search or "")
        self.status_filter = status_filter if status_filter in STATUS_FILTERS else "全部"
        return self._ok_state()

    def choose_game_directory(self) -> dict[str, Any]:
        selected = choose_directory("选择 Stardew Valley 游戏根目录", self.game_path)
        return {"ok": True, "path": str(selected) if selected else None}

    def get_profiles(self) -> dict[str, Any]:
        return {"ok": True, "profiles": self._profiles_dto()}

    def save_profile(self, name: str) -> dict[str, Any]:
        if not self.scan:
            return self._error("请先扫描游戏目录。")
        profile_name = str(name or "").strip()
        if not profile_name:
            return self._error("配置组名称不能为空。")
        profile = Profile.from_scan(name=profile_name, scan=self.scan)
        self.store.save_profile(profile)
        return self._ok_state(message=f"配置组已保存：{profile.name}")

    def plan_disable_top(self, top_key: str) -> dict[str, Any]:
        if not self.scan or not self.planner:
            return self._error("请先扫描游戏目录。")
        plan = self.planner.disable_top(str(top_key or ""))
        return self._plan_response(plan)

    def plan_enable_top(self, top_key: str) -> dict[str, Any]:
        if not self.scan or not self.planner:
            return self._error("请先扫描游戏目录。")
        plan = self.planner.enable_top(str(top_key or ""))
        return self._plan_response(plan)

    def plan_apply_profile(self, name: str) -> dict[str, Any]:
        if not self.scan or not self.planner:
            return self._error("请先扫描游戏目录。")
        profile = self.store.data.profiles.get(str(name or ""))
        if not profile:
            return self._error("请选择一个配置组。")
        plan = self.planner.apply_profile(profile)
        if Path(profile.mods_path) != self.scan.mods_path:
            plan.warnings.append("该配置组来自另一个 Mods 目录，请确认后再应用。")
        return self._plan_response(plan, snapshot_reason=f"应用配置组前：{profile.name}")

    def apply_plan(self, plan_id: str) -> dict[str, Any]:
        if not self.scan:
            return self._error("请先扫描游戏目录。")
        entry = self.pending_plans.pop(str(plan_id or ""), None)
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
        path = Path(game_path)
        if not path.exists() or not path.is_dir():
            return self._error("请选择有效的 Stardew Valley 游戏根目录。")
        try:
            self.scan = scan_game(path)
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
        return {
            "ok": True,
            "plan": {
                "id": plan_id,
                "title": plan.title,
                "summary_lines": plan.summary_lines(),
                "blocked": plan.blocked,
                "warnings": list(plan.warnings),
                "affected_top_dirs": sorted(plan.affected_top_dirs, key=str.lower),
                "cascade_top_dirs": sorted(plan.cascade_top_dirs, key=str.lower),
                "optional_impacted": list(plan.optional_impacted),
                "operations": [
                    {
                        "source": str(op.source),
                        "destination": str(op.destination),
                        "top_dir_key": op.top_dir_key,
                        "action": op.action,
                    }
                    for op in plan.operations
                ],
            },
        }

    def _view_model(self) -> dict[str, Any]:
        if not self.scan:
            return {
                "game_path": self.game_path,
                "mods_path": "",
                "status_filters": STATUS_FILTERS,
                "search": self.search_text,
                "status_filter": self.status_filter,
                "summary": self._empty_summary(),
                "nodes": [],
                "top_dirs": [],
                "packages": [],
                "layout": None,
                "profiles": self._profiles_dto(),
                "parse_errors": [],
            }

        matches = matching_nodes(self.scan, self.search_text, self.status_filter)
        layout = build_route_graph_layout(self.scan, match_uids=matches)
        packages = build_package_summaries(self.scan, layout.route, matches)
        return {
            "game_path": str(self.scan.game_path or self.game_path),
            "mods_path": str(self.scan.mods_path),
            "status_filters": STATUS_FILTERS,
            "search": self.search_text,
            "status_filter": self.status_filter,
            "summary": self._summary_dto(),
            "nodes": [self._node_dto(node) for node in sorted(self.scan.nodes.values(), key=lambda item: item.name.lower())],
            "top_dirs": [
                {
                    "key": state.key,
                    "actual_name": state.actual_name,
                    "path": str(state.path),
                    "enabled": state.enabled,
                    "node_ids": sorted(state.node_ids, key=str.lower),
                }
                for state in sorted(self.scan.top_dirs.values(), key=lambda item: item.key.lower())
            ],
            "packages": [self._package_dto(summary) for summary in packages],
            "layout": self._layout_dto(layout),
            "profiles": self._profiles_dto(),
            "parse_errors": [
                {
                    "path": str(error.path),
                    "message": error.message,
                }
                for error in self.scan.parse_errors
            ],
        }

    def _scan_message(self) -> str:
        if not self.scan:
            return ""
        smapi_status = "已检测到 SMAPI" if self.scan.smapi and self.scan.smapi.installed else "未检测到 SMAPI"
        return f"已扫描 {len(self.scan.nodes)} 个组件，{len(self.scan.top_dirs)} 个顶层模组组；{smapi_status}。"

    def _summary_dto(self) -> dict[str, Any]:
        if not self.scan:
            return self._empty_summary()
        missing_required = sum(len(node.missing_required) for node in self.scan.nodes.values())
        missing_optional = sum(len(node.missing_optional) for node in self.scan.nodes.values())
        disabled_required = sum(len(node.disabled_required) for node in self.scan.nodes.values())
        return {
            "manifest_count": len(self.scan.nodes),
            "top_dir_count": len(self.scan.top_dirs),
            "parse_error_count": len(self.scan.parse_errors),
            "missing_required_count": missing_required,
            "missing_optional_count": missing_optional,
            "disabled_required_count": disabled_required,
            "smapi": self.scan.smapi.to_dict() if self.scan.smapi else None,
            "vortex": self.scan.vortex.to_dict() if self.scan.vortex else None,
        }

    def _empty_summary(self) -> dict[str, Any]:
        return {
            "manifest_count": 0,
            "top_dir_count": 0,
            "parse_error_count": 0,
            "missing_required_count": 0,
            "missing_optional_count": 0,
            "disabled_required_count": 0,
            "smapi": None,
            "vortex": None,
        }

    def _node_dto(self, node: ModNode) -> dict[str, Any]:
        return {
            "unique_id": node.unique_id,
            "name": node.name,
            "version": node.version,
            "manifest_path": str(node.manifest_path),
            "top_dir_actual": node.top_dir_actual,
            "top_dir_key": node.top_dir_key,
            "top_path": str(node.top_path),
            "enabled": node.enabled,
            "has_dll": node.has_dll,
            "is_content_pack": node.is_content_pack,
            "content_pack_for": node.content_pack_for,
            "dependencies": [self._dependency_dto(dep) for dep in node.dependencies],
            "dependents": sorted(node.dependents, key=str.lower),
            "layer": node.layer,
            "missing_required": list(node.missing_required),
            "missing_optional": list(node.missing_optional),
            "disabled_required": list(node.disabled_required),
            "disabled_optional": list(node.disabled_optional),
            "warnings": list(node.warnings),
        }

    def _dependency_dto(self, dep: DependencyRef) -> dict[str, Any]:
        return {
            "unique_id": dep.unique_id,
            "required": dep.required,
            "minimum_version": dep.minimum_version,
            "source": dep.source,
        }

    def _package_dto(self, summary: PackageSummary) -> dict[str, Any]:
        return {
            "top_key": summary.top_key,
            "label": summary.label,
            "enabled": summary.enabled,
            "node_uids": list(summary.node_uids),
            "matched_uids": sorted(summary.matched_uids, key=str.lower),
            "representative_uid": summary.representative_uid,
            "type_badges": list(summary.type_badges),
            "route_badge": summary.route_badge,
            "risk_count": summary.risk_count,
            "upstream_uids": sorted(summary.upstream_uids, key=str.lower),
            "downstream_uids": sorted(summary.downstream_uids, key=str.lower),
            "required_issue_refs": list(summary.required_issue_refs),
            "optional_issue_refs": list(summary.optional_issue_refs),
        }

    def _layout_dto(self, layout: GraphLayout) -> dict[str, Any]:
        return {
            "width": layout.width,
            "height": layout.height,
            "mode": layout.mode,
            "rects": [
                {
                    "uid": rect.uid,
                    "x": rect.x,
                    "y": rect.y,
                    "width": rect.width,
                    "height": rect.height,
                    "center_x": rect.center_x,
                    "center_y": rect.center_y,
                }
                for rect in layout.rects.values()
            ],
            "route": self._route_dto(layout.route),
        }

    def _route_dto(self, route: RouteGraphInfo | None) -> dict[str, Any] | None:
        if not route:
            return None
        return {
            "edges": [asdict(edge) for edge in route.edges],
            "labels": route.labels,
            "roles": route.roles,
            "trunk_uids": sorted(route.trunk_uids, key=str.lower),
            "trunk_roots": list(route.trunk_roots),
            "branch_uids": sorted(route.branch_uids, key=str.lower),
            "optional_uids": sorted(route.optional_uids, key=str.lower),
            "orphan_uids": sorted(route.orphan_uids, key=str.lower),
            "risk_uids": sorted(route.risk_uids, key=str.lower),
            "virtual_uids": sorted(route.virtual_uids, key=str.lower),
            "match_uids": sorted(route.match_uids, key=str.lower),
            "groups": {key: list(value) for key, value in route.groups.items()},
        }

    def _profiles_dto(self) -> list[dict[str, Any]]:
        return [
            profile.to_dict()
            for _, profile in sorted(self.store.data.profiles.items(), key=lambda item: item[0].lower())
        ]
