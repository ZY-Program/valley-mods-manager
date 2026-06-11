from __future__ import annotations

from dataclasses import asdict
from typing import Any, Mapping

from .actions import ActionPlan
from .graph_layout import (
    GraphLayout,
    PackageRouteGraphInfo,
    RouteGraphInfo,
    build_package_route_graph_layout,
    build_route_graph_layout,
    matching_nodes,
)
from .models import DependencyRef, ModNode, ScanResult
from .package_summary import PackageSummary, build_package_summaries
from .state import Profile


STATUS_FILTERS = ["全部", "启用", "禁用", "风险", "DLL", "内容包"]


def profiles_dto(profiles: Mapping[str, Profile]) -> list[dict[str, Any]]:
    return [
        profile.to_dict()
        for _, profile in sorted(profiles.items(), key=lambda item: item[0].lower())
    ]


def build_view_model(
    scan: ScanResult | None,
    *,
    game_path: str,
    search_text: str,
    status_filter: str,
    profiles: Mapping[str, Profile],
) -> dict[str, Any]:
    if not scan:
        return {
            "game_path": game_path,
            "mods_path": "",
            "status_filters": STATUS_FILTERS,
            "search": search_text,
            "status_filter": status_filter,
            "summary": empty_summary_dto(),
            "nodes": [],
            "top_dirs": [],
            "packages": [],
            "layout": None,
            "profiles": profiles_dto(profiles),
            "parse_errors": [],
        }

    matches = matching_nodes(scan, search_text, status_filter)
    layout = build_route_graph_layout(scan, match_uids=matches)
    pkg_layout = build_package_route_graph_layout(scan, match_uids=matches)
    packages = build_package_summaries(scan, layout.route, matches, pkg_layout.package_route)
    return {
        "game_path": str(scan.game_path or game_path),
        "mods_path": str(scan.mods_path),
        "status_filters": STATUS_FILTERS,
        "search": search_text,
        "status_filter": status_filter,
        "summary": summary_dto(scan),
        "nodes": [node_dto(node) for node in sorted(scan.nodes.values(), key=lambda item: item.name.lower())],
        "top_dirs": [
            {
                "key": state.key,
                "actual_name": state.actual_name,
                "path": str(state.path),
                "enabled": state.enabled,
                "node_ids": sorted(state.node_ids, key=str.lower),
            }
            for state in sorted(scan.top_dirs.values(), key=lambda item: item.key.lower())
        ],
        "packages": [package_dto(summary) for summary in packages],
        "layout": layout_dto(pkg_layout),
        "profiles": profiles_dto(profiles),
        "parse_errors": [
            {
                "path": str(error.path),
                "message": error.message,
            }
            for error in scan.parse_errors
        ],
    }


def plan_dto(plan: ActionPlan, plan_id: str) -> dict[str, Any]:
    return {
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
    }


def summary_dto(scan: ScanResult | None) -> dict[str, Any]:
    if not scan:
        return empty_summary_dto()
    missing_required = sum(len(node.missing_required) for node in scan.nodes.values())
    missing_optional = sum(len(node.missing_optional) for node in scan.nodes.values())
    disabled_required = sum(len(node.disabled_required) for node in scan.nodes.values())
    return {
        "manifest_count": len(scan.nodes),
        "top_dir_count": len(scan.top_dirs),
        "parse_error_count": len(scan.parse_errors),
        "missing_required_count": missing_required,
        "missing_optional_count": missing_optional,
        "disabled_required_count": disabled_required,
        "smapi": scan.smapi.to_dict() if scan.smapi else None,
        "vortex": scan.vortex.to_dict() if scan.vortex else None,
    }


def empty_summary_dto() -> dict[str, Any]:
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


def node_dto(node: ModNode) -> dict[str, Any]:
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
        "dependencies": [dependency_dto(dep) for dep in node.dependencies],
        "dependents": sorted(node.dependents, key=str.lower),
        "layer": node.layer,
        "missing_required": list(node.missing_required),
        "missing_optional": list(node.missing_optional),
        "disabled_required": list(node.disabled_required),
        "disabled_optional": list(node.disabled_optional),
        "warnings": list(node.warnings),
    }


def dependency_dto(dep: DependencyRef) -> dict[str, Any]:
    return {
        "unique_id": dep.unique_id,
        "required": dep.required,
        "minimum_version": dep.minimum_version,
        "source": dep.source,
    }


def package_dto(summary: PackageSummary) -> dict[str, Any]:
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
        "layer": summary.layer,
        "inter_upstream_keys": sorted(summary.inter_upstream_keys, key=str.lower),
        "inter_downstream_keys": sorted(summary.inter_downstream_keys, key=str.lower),
    }


def layout_dto(layout: GraphLayout) -> dict[str, Any]:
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
        "route": route_dto(layout.route),
        "package_route": package_route_dto(layout.package_route),
    }


def route_dto(route: RouteGraphInfo | None) -> dict[str, Any] | None:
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


def package_route_dto(route: PackageRouteGraphInfo | None) -> dict[str, Any] | None:
    if not route:
        return None
    return {
        "edges": [asdict(edge) for edge in route.edges],
        "labels": route.labels,
        "roles": route.roles,
        "trunk_keys": sorted(route.trunk_keys, key=str.lower),
        "trunk_roots": list(route.trunk_roots),
        "branch_keys": sorted(route.branch_keys, key=str.lower),
        "optional_keys": sorted(route.optional_keys, key=str.lower),
        "orphan_keys": sorted(route.orphan_keys, key=str.lower),
        "risk_keys": sorted(route.risk_keys, key=str.lower),
        "virtual_keys": sorted(route.virtual_keys, key=str.lower),
        "match_keys": sorted(route.match_keys, key=str.lower),
        "groups": {key: list(value) for key, value in route.groups.items()},
    }
