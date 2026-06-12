from __future__ import annotations

from dataclasses import dataclass

from .graph_layout import PackageRouteGraphInfo, RouteGraphInfo, _dependency_layer_map
from .models import ModNode, ScanResult


PACKAGE_ROLE_LABELS = {
    "risk": "风险节点",
    "trunk": "主干",
    "optional": "可选",
    "branch": "支线",
    "orphan": "独立",
}
PACKAGE_ROLE_PRIORITY = {
    "risk": 0,
    "trunk": 1,
    "optional": 2,
    "branch": 3,
    "orphan": 4,
}


@dataclass(frozen=True)
class PackageSummary:
    top_key: str
    label: str
    enabled: bool
    node_uids: tuple[str, ...]
    matched_uids: frozenset[str]
    representative_uid: str | None
    type_badges: tuple[str, ...]
    route_badge: str
    risk_count: int
    upstream_uids: frozenset[str]
    downstream_uids: frozenset[str]
    required_issue_refs: tuple[str, ...]
    optional_issue_refs: tuple[str, ...]
    layer: int = 0
    inter_upstream_keys: frozenset[str] = frozenset()
    inter_downstream_keys: frozenset[str] = frozenset()


def build_package_summaries(
    scan: ScanResult,
    route: RouteGraphInfo | None,
    match_uids: set[str] | frozenset[str] | None = None,
    pkg_route: PackageRouteGraphInfo | None = None,
    include_unmatched: bool = False,
) -> tuple[PackageSummary, ...]:
    matches = set(match_uids) if match_uids is not None else set(scan.nodes)
    node_layers = _dependency_layer_map(scan, include_optional=True)
    summaries: list[PackageSummary] = []
    for top_key in sorted(scan.top_dirs, key=str.lower):
        top_state = scan.top_dirs[top_key]
        node_uids = tuple(
            sorted(
                (uid for uid in top_state.node_ids if uid in scan.nodes),
                key=lambda uid: _package_node_sort_key(scan.nodes[uid]),
            )
        )
        if not node_uids:
            continue

        matched_uids = frozenset(uid for uid in node_uids if uid in matches)
        if not matched_uids and not include_unmatched:
            continue

        node_uid_set = set(node_uids)
        nodes = [scan.nodes[uid] for uid in node_uids]
        upstream_uids = frozenset(
            dep.unique_id
            for node in nodes
            for dep in node.dependencies
            if dep.unique_id in scan.nodes and dep.unique_id not in node_uid_set
        )
        downstream_uids = frozenset(
            uid
            for node in nodes
            for uid in node.dependents
            if uid in scan.nodes and uid not in node_uid_set
        )
        inter_upstream_keys = frozenset(
            scan.nodes[uid].top_dir_key for uid in upstream_uids if uid in scan.nodes
        )
        inter_downstream_keys = frozenset(
            scan.nodes[uid].top_dir_key for uid in downstream_uids if uid in scan.nodes
        )
        pkg_layer = max(node_layers.get(uid, 0) for uid in node_uids)
        required_issue_refs = tuple(
            sorted({ref for node in nodes for ref in (*node.missing_required, *node.disabled_required)}, key=str.lower)
        )
        optional_issue_refs = tuple(
            sorted({ref for node in nodes for ref in (*node.missing_optional, *node.disabled_optional)}, key=str.lower)
        )
        summaries.append(
            PackageSummary(
                top_key=top_key,
                label=top_state.actual_name,
                enabled=top_state.enabled,
                node_uids=node_uids,
                matched_uids=matched_uids,
                representative_uid=choose_package_representative(scan, route, node_uids),
                type_badges=_package_type_badges(nodes),
                route_badge=_package_route_badge(scan, route, node_uids, pkg_route, top_key),
                risk_count=sum(1 for node in nodes if _is_risk_node(node)),
                upstream_uids=upstream_uids,
                downstream_uids=downstream_uids,
                required_issue_refs=required_issue_refs,
                optional_issue_refs=optional_issue_refs,
                layer=pkg_layer,
                inter_upstream_keys=inter_upstream_keys,
                inter_downstream_keys=inter_downstream_keys,
            )
        )
    return tuple(summaries)


def choose_package_representative(
    scan: ScanResult,
    route: RouteGraphInfo | None,
    node_uids: tuple[str, ...],
) -> str | None:
    if not node_uids:
        return None
    roles = route.roles if route else {}
    return min(
        node_uids,
        key=lambda uid: (
            0 if _is_risk_node(scan.nodes[uid]) else 1,
            0 if roles.get(uid) == "trunk" else 1,
            0 if scan.nodes[uid].has_dll else 1,
            _package_node_sort_key(scan.nodes[uid]),
        ),
    )


def _package_type_badges(nodes: list[ModNode]) -> tuple[str, ...]:
    has_dll = any(node.has_dll for node in nodes)
    has_content_pack = any(node.is_content_pack for node in nodes)
    top_disabled = any(node.top_dir_actual.startswith(".") for node in nodes)
    has_disabled_component = any(not node.enabled and not node.top_dir_actual.startswith(".") for node in nodes)
    has_risk = any(_is_risk_node(node) for node in nodes)
    if has_dll and has_content_pack:
        package_type = "混合包"
    elif has_dll:
        package_type = "DLL"
    elif has_content_pack:
        package_type = "内容包"
    else:
        package_type = "普通内容"

    badges = [package_type]
    if has_risk:
        badges.append("风险")
    if top_disabled:
        badges.append("禁用")
    if has_disabled_component:
        badges.append("含禁用组件")
    return tuple(badges)


def _package_route_badge(
    scan: ScanResult,
    route: RouteGraphInfo | None,
    node_uids: tuple[str, ...],
    pkg_route: PackageRouteGraphInfo | None = None,
    top_key: str | None = None,
) -> str:
    if any(_is_risk_node(scan.nodes[uid]) for uid in node_uids):
        return PACKAGE_ROLE_LABELS["risk"]
    if pkg_route and top_key and top_key in pkg_route.roles:
        return PACKAGE_ROLE_LABELS.get(pkg_route.roles[top_key], PACKAGE_ROLE_LABELS["branch"])
    roles = route.roles if route else {}
    best_role = min(
        (roles.get(uid, "branch") for uid in node_uids),
        key=lambda role: PACKAGE_ROLE_PRIORITY.get(role, PACKAGE_ROLE_PRIORITY["branch"]),
        default="branch",
    )
    return PACKAGE_ROLE_LABELS.get(best_role, PACKAGE_ROLE_LABELS["branch"])


def _is_risk_node(node: ModNode) -> bool:
    return bool(node.missing_required or node.disabled_required)


def _package_node_sort_key(node: ModNode) -> tuple[int, str, str, str]:
    return (node.layer, node.top_dir_key.lower(), node.name.lower(), node.unique_id.lower())
