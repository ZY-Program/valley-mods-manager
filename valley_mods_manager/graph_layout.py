from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from .models import ModNode, ScanResult


NODE_WIDTH = 280.0
NODE_HEIGHT = 82.0
LAYER_GAP = 360.0
ROW_GAP = 122.0
LEFT_PAD = 60.0
TOP_PAD = 72.0
FOCUS_COLUMN_GAP = 420.0
FOCUS_TOP_PAD = 112.0
ROUTE_LEFT_PAD = 120.0
ROUTE_TOP_PAD = 132.0
ROUTE_MAIN_Y = 285.0
ROUTE_X_GAP = 270.0
ROUTE_TRACK_GAP = 82.0
ROUTE_ORPHAN_GAP = 300.0
ROUTE_NODE_HITBOX = 48.0
ROUTE_LABEL_WIDTH = 180.0
ROUTE_GROUP_ORDER = ("trunk", "branch", "optional", "orphan", "risk")
VIRTUAL_SMAPI_UID = "__virtual_smapi_route_start__"
VIRTUAL_SMAPI_LABEL = "SMAPI"


@dataclass(frozen=True)
class GraphRect:
    uid: str
    x: float
    y: float
    width: float = NODE_WIDTH
    height: float = NODE_HEIGHT

    @property
    def right(self) -> float:
        return self.x + self.width

    @property
    def bottom(self) -> float:
        return self.y + self.height

    @property
    def center_x(self) -> float:
        return self.x + self.width / 2

    @property
    def center_y(self) -> float:
        return self.y + self.height / 2

    def contains(self, x: float, y: float) -> bool:
        return self.x <= x <= self.right and self.y <= y <= self.bottom


@dataclass
class ViewTransform:
    scale: float = 1.0
    offset_x: float = 0.0
    offset_y: float = 0.0

    def world_to_screen(self, x: float, y: float) -> tuple[float, float]:
        return x * self.scale + self.offset_x, y * self.scale + self.offset_y

    def screen_to_world(self, x: float, y: float) -> tuple[float, float]:
        return (x - self.offset_x) / self.scale, (y - self.offset_y) / self.scale


@dataclass
class FocusGraphInfo:
    selected_uid: str
    upstream: frozenset[str]
    downstream: frozenset[str]
    direct_upstream: frozenset[str]
    direct_downstream: frozenset[str]
    visible_uids: frozenset[str]
    hidden_count: int


@dataclass(frozen=True)
class RouteEdge:
    source_uid: str
    target_uid: str
    required: bool
    kind: str


@dataclass(frozen=True)
class RouteGraphInfo:
    edges: tuple[RouteEdge, ...]
    labels: dict[str, str]
    roles: dict[str, str]
    trunk_uids: frozenset[str]
    trunk_roots: tuple[str, ...]
    branch_uids: frozenset[str]
    optional_uids: frozenset[str]
    orphan_uids: frozenset[str]
    risk_uids: frozenset[str]
    virtual_uids: frozenset[str]
    match_uids: frozenset[str]
    groups: dict[str, tuple[str, ...]]


@dataclass
class GraphLayout:
    rects: dict[str, GraphRect]
    width: float
    height: float
    mode: str = "overview"
    focus: FocusGraphInfo | None = None
    route: RouteGraphInfo | None = None

    def hit_test(self, screen_x: float, screen_y: float, transform: ViewTransform) -> str | None:
        world_x, world_y = transform.screen_to_world(screen_x, screen_y)
        for uid, rect in self.rects.items():
            if rect.contains(world_x, world_y):
                return uid
        return None


def build_graph_layout(scan: ScanResult, visible_uids: Iterable[str] | None = None) -> GraphLayout:
    visible = set(visible_uids) if visible_uids is not None else set(scan.nodes)
    layers: dict[int, list[ModNode]] = {}
    for uid in visible:
        node = scan.nodes.get(uid)
        if node:
            layers.setdefault(node.layer, []).append(node)

    rects: dict[str, GraphRect] = {}
    max_x = LEFT_PAD + NODE_WIDTH
    max_y = TOP_PAD + NODE_HEIGHT
    for layer, nodes in sorted(layers.items()):
        nodes.sort(key=lambda item: (item.top_dir_key.lower(), item.name.lower(), item.unique_id.lower()))
        x = LEFT_PAD + layer * LAYER_GAP
        for row, node in enumerate(nodes):
            y = TOP_PAD + row * ROW_GAP
            rects[node.unique_id] = GraphRect(uid=node.unique_id, x=x, y=y)
            max_x = max(max_x, x + NODE_WIDTH)
            max_y = max(max_y, y + NODE_HEIGHT)
    return GraphLayout(rects=rects, width=max_x + LEFT_PAD, height=max_y + TOP_PAD)


def focus_graph_info(scan: ScanResult, selected_uid: str, visible_uids: Iterable[str] | None = None) -> FocusGraphInfo:
    visible = set(visible_uids) if visible_uids is not None else set(scan.nodes)
    if selected_uid not in scan.nodes or selected_uid not in visible:
        return FocusGraphInfo(
            selected_uid=selected_uid,
            upstream=frozenset(),
            downstream=frozenset(),
            direct_upstream=frozenset(),
            direct_downstream=frozenset(),
            visible_uids=frozenset(),
            hidden_count=len(visible),
        )

    selected = scan.nodes[selected_uid]
    direct_upstream = {
        dep.unique_id
        for dep in selected.dependencies
        if dep.unique_id in scan.nodes and dep.unique_id in visible
    }
    direct_downstream = {
        uid
        for uid in selected.dependents
        if uid in scan.nodes and uid in visible
    }
    upstream = _recursive_dependencies(scan, direct_upstream, visible, selected_uid)
    downstream = _recursive_dependents(scan, direct_downstream, visible, selected_uid)
    focus_visible = {selected_uid} | upstream | downstream
    return FocusGraphInfo(
        selected_uid=selected_uid,
        upstream=frozenset(upstream),
        downstream=frozenset(downstream),
        direct_upstream=frozenset(direct_upstream),
        direct_downstream=frozenset(direct_downstream),
        visible_uids=frozenset(focus_visible),
        hidden_count=max(0, len(visible - focus_visible)),
    )


def build_focus_graph_layout(scan: ScanResult, selected_uid: str, visible_uids: Iterable[str] | None = None) -> GraphLayout:
    info = focus_graph_info(scan, selected_uid, visible_uids)
    if not info.visible_uids:
        return GraphLayout(rects={}, width=LEFT_PAD + NODE_WIDTH, height=TOP_PAD + NODE_HEIGHT, mode="focus", focus=info)

    upstream = sorted(info.upstream, key=lambda uid: _node_sort_key(scan.nodes[uid]))
    downstream = sorted(set(info.downstream) - set(info.upstream), key=lambda uid: _node_sort_key(scan.nodes[uid]))
    max_rows = max(len(upstream), len(downstream), 1)
    left_x = LEFT_PAD
    center_x = LEFT_PAD + FOCUS_COLUMN_GAP
    right_x = LEFT_PAD + FOCUS_COLUMN_GAP * 2
    rects: dict[str, GraphRect] = {}

    for row, uid in enumerate(upstream):
        rects[uid] = GraphRect(uid=uid, x=left_x, y=FOCUS_TOP_PAD + row * ROW_GAP)
    selected_y = FOCUS_TOP_PAD + max(0.0, (max_rows - 1) * ROW_GAP / 2)
    rects[selected_uid] = GraphRect(uid=selected_uid, x=center_x, y=selected_y)
    for row, uid in enumerate(downstream):
        rects[uid] = GraphRect(uid=uid, x=right_x, y=FOCUS_TOP_PAD + row * ROW_GAP)

    max_x = right_x + NODE_WIDTH
    max_y = FOCUS_TOP_PAD + max_rows * ROW_GAP + NODE_HEIGHT
    return GraphLayout(rects=rects, width=max_x + LEFT_PAD, height=max_y + TOP_PAD, mode="focus", focus=info)


def build_route_graph_layout(
    scan: ScanResult,
    match_uids: Iterable[str] | None = None,
    layer_optional_dependencies: bool = True,
) -> GraphLayout:
    matched = set(match_uids) if match_uids is not None else set(scan.nodes)
    labels = {uid: short_route_label(node) for uid, node in scan.nodes.items()}
    dependency_layers = _dependency_layer_map(scan, include_optional=layer_optional_dependencies)
    required_dependents = _required_dependents_map(scan)
    influence = {uid: len(_recursive_required_dependents(required_dependents, uid)) for uid in scan.nodes}
    orphan_uids = frozenset(uid for uid, node in scan.nodes.items() if _is_route_orphan(scan, node))
    risk_uids = frozenset(
        uid
        for uid, node in scan.nodes.items()
        if node.missing_required or node.disabled_required
    )
    trunk_roots = tuple(
        sorted(
            (
                uid
                for uid in scan.nodes
                if uid not in orphan_uids
                and not _resolved_required_dependencies(scan.nodes[uid], scan)
                and influence[uid] > 0
            ),
            key=lambda uid: (-influence[uid], _node_sort_key(scan.nodes[uid])),
        )
    )
    trunk_path = _main_trunk_path(scan, required_dependents, influence, trunk_roots)
    trunk_edges = set(zip(trunk_path, trunk_path[1:]))
    trunk_uids = frozenset(trunk_path)
    virtual_uids = frozenset({VIRTUAL_SMAPI_UID}) if _should_add_virtual_smapi_start(scan, trunk_roots) else frozenset()
    layer_offset = 1 if virtual_uids else 0
    if virtual_uids:
        labels[VIRTUAL_SMAPI_UID] = VIRTUAL_SMAPI_LABEL

    optional_uids: set[str] = set()
    edges: list[RouteEdge] = []
    if virtual_uids:
        for root_uid in trunk_roots:
            edges.append(
                RouteEdge(
                    source_uid=VIRTUAL_SMAPI_UID,
                    target_uid=root_uid,
                    required=True,
                    kind="main" if root_uid == trunk_roots[0] else "branch",
                )
            )
    for target in sorted(scan.nodes.values(), key=_node_sort_key):
        for dep in sorted(target.dependencies, key=lambda item: item.unique_id.lower()):
            if dep.unique_id not in scan.nodes:
                continue
            source_uid = dep.unique_id
            if not dep.required:
                kind = "optional"
                optional_uids.update({source_uid, target.unique_id})
            elif (source_uid, target.unique_id) in trunk_edges:
                kind = "main"
            elif source_uid in trunk_uids or target.unique_id in trunk_uids:
                kind = "branch"
            else:
                kind = "secondary"
            edges.append(
                RouteEdge(
                    source_uid=source_uid,
                    target_uid=target.unique_id,
                    required=dep.required,
                    kind=kind,
                )
            )

    route_uids = [uid for uid in scan.nodes if uid not in orphan_uids]
    route_layers: dict[int, list[str]] = {}
    for uid in route_uids:
        route_layers.setdefault(dependency_layers.get(uid, 0), []).append(uid)

    rects: dict[str, GraphRect] = {}
    if virtual_uids:
        rects[VIRTUAL_SMAPI_UID] = _station_rect(VIRTUAL_SMAPI_UID, ROUTE_LEFT_PAD, ROUTE_MAIN_Y)
    for layer, uids in sorted(route_layers.items()):
        for row, uid in enumerate(sorted(uids, key=lambda item: _route_sort_key(scan, item, trunk_uids, influence))):
            center_x = ROUTE_LEFT_PAD + (layer + layer_offset) * ROUTE_X_GAP
            center_y = _route_track_y(row)
            rects[uid] = _station_rect(uid, center_x, center_y)

    max_layer = max(route_layers, default=0)
    orphan_x = ROUTE_LEFT_PAD + (max_layer + layer_offset + 1) * ROUTE_X_GAP + ROUTE_ORPHAN_GAP
    for row, uid in enumerate(sorted(orphan_uids, key=lambda item: _node_sort_key(scan.nodes[item]))):
        rects[uid] = _station_rect(uid, orphan_x, ROUTE_TOP_PAD + row * ROUTE_TRACK_GAP)

    rects = _shift_route_into_view(rects)
    max_x = max((rect.center_x + ROUTE_LABEL_WIDTH for rect in rects.values()), default=ROUTE_LEFT_PAD)
    max_y = max((rect.bottom for rect in rects.values()), default=ROUTE_TOP_PAD)
    optional_primary = frozenset(optional_uids - trunk_uids - orphan_uids)
    branch_uids = frozenset(set(route_uids) - trunk_uids - optional_primary)
    roles: dict[str, str] = {}
    for uid in scan.nodes:
        if uid in orphan_uids:
            roles[uid] = "orphan"
        elif uid in trunk_uids:
            roles[uid] = "trunk"
        elif uid in optional_primary:
            roles[uid] = "optional"
        else:
            roles[uid] = "branch"

    groups = {
        "trunk": _sort_group(scan, trunk_uids),
        "branch": _sort_group(scan, branch_uids),
        "optional": _sort_group(scan, optional_primary),
        "orphan": _sort_group(scan, orphan_uids),
        "risk": _sort_group(scan, risk_uids),
    }
    route = RouteGraphInfo(
        edges=tuple(edges),
        labels=labels,
        roles=roles,
        trunk_uids=trunk_uids,
        trunk_roots=trunk_roots,
        branch_uids=branch_uids,
        optional_uids=optional_primary,
        orphan_uids=orphan_uids,
        risk_uids=risk_uids,
        virtual_uids=virtual_uids,
        match_uids=frozenset(matched),
        groups=groups,
    )
    layout = GraphLayout(
        rects=rects,
        width=max_x + ROUTE_LEFT_PAD,
        height=max_y + ROUTE_TOP_PAD,
        mode="route",
        route=route,
    )
    return layout


def route_highlight_info(scan: ScanResult, selected_uid: str | None) -> FocusGraphInfo | None:
    if not selected_uid or selected_uid not in scan.nodes:
        return None
    return focus_graph_info(scan, selected_uid, set(scan.nodes))


def related_nodes(scan: ScanResult, selected_uid: str | None) -> set[str]:
    if not selected_uid or selected_uid not in scan.nodes:
        return set()
    selected = scan.nodes[selected_uid]
    related = {selected_uid}
    related.update(dep.unique_id for dep in selected.dependencies if dep.unique_id in scan.nodes)
    related.update(selected.dependents)
    return related


def dependency_tree_roots(scan: ScanResult, visible_uids: Iterable[str]) -> list[str]:
    visible = set(visible_uids)
    roots = []
    for uid in visible:
        node = scan.nodes.get(uid)
        if not node:
            continue
        if not any(dep.unique_id in visible for dep in node.dependencies):
            roots.append(uid)
    return sorted(roots, key=lambda uid: _node_sort_key(scan.nodes[uid]))


def dependency_tree_children(scan: ScanResult, parent_uid: str, visible_uids: Iterable[str]) -> list[str]:
    visible = set(visible_uids)
    parent = scan.nodes.get(parent_uid)
    if not parent:
        return []
    children = [uid for uid in parent.dependents if uid in visible]
    return sorted(children, key=lambda uid: _node_sort_key(scan.nodes[uid]))


def _recursive_dependencies(scan: ScanResult, starting_uids: Iterable[str], visible: set[str], selected_uid: str) -> set[str]:
    result: set[str] = set()
    stack = list(starting_uids)
    while stack:
        uid = stack.pop()
        if uid == selected_uid or uid in result or uid not in visible:
            continue
        node = scan.nodes.get(uid)
        if not node:
            continue
        result.add(uid)
        stack.extend(dep.unique_id for dep in node.dependencies if dep.unique_id in scan.nodes)
    return result


def _recursive_dependents(scan: ScanResult, starting_uids: Iterable[str], visible: set[str], selected_uid: str) -> set[str]:
    result: set[str] = set()
    stack = list(starting_uids)
    while stack:
        uid = stack.pop()
        if uid == selected_uid or uid in result or uid not in visible:
            continue
        node = scan.nodes.get(uid)
        if not node:
            continue
        result.add(uid)
        stack.extend(node.dependents)
    return result


def short_route_label(node: ModNode, limit: int = 24) -> str:
    unique_id = " ".join(node.unique_id.split())
    parts = [part for part in unique_id.replace("_", ".").split(".") if part]
    label = parts[-1] if len(parts) > 1 else (node.name or unique_id)
    if len(label) < 3 and node.name:
        label = node.name
    label = " ".join(label.split())
    if len(label) <= limit:
        return label
    return f"{label[: max(1, limit - 3)]}..."


def _station_rect(uid: str, center_x: float, center_y: float) -> GraphRect:
    size = ROUTE_NODE_HITBOX
    return GraphRect(uid=uid, x=center_x - size / 2, y=center_y - size / 2, width=size, height=size)


def _route_track_y(row: int) -> float:
    if row == 0:
        return ROUTE_MAIN_Y
    magnitude = (row + 1) // 2
    direction = -1 if row % 2 else 1
    return ROUTE_MAIN_Y + direction * magnitude * ROUTE_TRACK_GAP


def _shift_route_into_view(rects: dict[str, GraphRect]) -> dict[str, GraphRect]:
    if not rects:
        return rects
    min_y = min(rect.y for rect in rects.values())
    if min_y >= ROUTE_TOP_PAD:
        return rects
    dy = ROUTE_TOP_PAD - min_y
    return {
        uid: GraphRect(uid=rect.uid, x=rect.x, y=rect.y + dy, width=rect.width, height=rect.height)
        for uid, rect in rects.items()
    }


def _dependency_layer_map(scan: ScanResult, include_optional: bool = False) -> dict[str, int]:
    cache: dict[str, int] = {}
    visiting: set[str] = set()

    def layer_for(uid: str) -> int:
        if uid in cache:
            return cache[uid]
        if uid in visiting:
            return 0
        visiting.add(uid)
        deps = [
            layer_for(dep.unique_id)
            for dep in scan.nodes[uid].dependencies
            if (include_optional or dep.required) and dep.unique_id in scan.nodes
        ]
        visiting.remove(uid)
        cache[uid] = 1 + max(deps) if deps else 0
        return cache[uid]

    for uid in scan.nodes:
        layer_for(uid)
    return cache


def _resolved_required_dependencies(node: ModNode, scan: ScanResult) -> list[str]:
    return [
        dep.unique_id
        for dep in node.dependencies
        if dep.required and dep.unique_id in scan.nodes
    ]


def _resolved_dependencies(node: ModNode, scan: ScanResult) -> list[str]:
    return [dep.unique_id for dep in node.dependencies if dep.unique_id in scan.nodes]


def _required_dependents_map(scan: ScanResult) -> dict[str, set[str]]:
    result = {uid: set() for uid in scan.nodes}
    for node in scan.nodes.values():
        for dep in node.dependencies:
            if dep.required and dep.unique_id in scan.nodes:
                result[dep.unique_id].add(node.unique_id)
    return result


def _recursive_required_dependents(required_dependents: dict[str, set[str]], uid: str) -> set[str]:
    result: set[str] = set()
    stack = list(required_dependents.get(uid, ()))
    while stack:
        current = stack.pop()
        if current in result:
            continue
        result.add(current)
        stack.extend(required_dependents.get(current, ()))
    return result


def _main_trunk_path(
    scan: ScanResult,
    required_dependents: dict[str, set[str]],
    influence: dict[str, int],
    trunk_roots: tuple[str, ...],
) -> tuple[str, ...]:
    if not trunk_roots:
        return tuple()
    path = [trunk_roots[0]]
    seen = set(path)
    current = trunk_roots[0]
    while True:
        candidates = [uid for uid in required_dependents.get(current, ()) if uid not in seen]
        if not candidates:
            break
        candidates.sort(key=lambda uid: (-influence[uid], _node_sort_key(scan.nodes[uid])))
        current = candidates[0]
        path.append(current)
        seen.add(current)
    return tuple(path)


def _is_route_orphan(scan: ScanResult, node: ModNode) -> bool:
    return (
        not _resolved_dependencies(node, scan)
        and not node.dependents
        and not node.missing_required
        and not node.disabled_required
    )


def _should_add_virtual_smapi_start(scan: ScanResult, trunk_roots: tuple[str, ...]) -> bool:
    return bool(scan.smapi and scan.smapi.installed and trunk_roots)


def _route_sort_key(scan: ScanResult, uid: str, trunk_uids: frozenset[str], influence: dict[str, int]) -> tuple[int, int, str, str, str]:
    node = scan.nodes[uid]
    return (
        0 if uid in trunk_uids else 1,
        -influence[uid],
        node.top_dir_key.lower(),
        node.name.lower(),
        uid.lower(),
    )


def _sort_group(scan: ScanResult, uids: Iterable[str]) -> tuple[str, ...]:
    return tuple(sorted(uids, key=lambda uid: _node_sort_key(scan.nodes[uid])))


def matching_nodes(scan: ScanResult, search: str = "", status_filter: str = "全部") -> set[str]:
    query = search.strip().lower()
    result: set[str] = set()
    for uid, node in scan.nodes.items():
        if query:
            haystack = " ".join([node.name, node.unique_id, node.top_dir_key]).lower()
            if query not in haystack:
                continue
        if status_filter == "启用" and not node.enabled:
            continue
        if status_filter == "禁用" and node.enabled:
            continue
        if status_filter == "风险" and not (node.missing_required or node.disabled_required):
            continue
        if status_filter == "DLL" and not node.has_dll:
            continue
        if status_filter == "内容包" and not node.is_content_pack:
            continue
        result.add(uid)
    return result


def _node_sort_key(node: ModNode) -> tuple[int, str, str, str]:
    return (node.layer, node.top_dir_key.lower(), node.name.lower(), node.unique_id.lower())
