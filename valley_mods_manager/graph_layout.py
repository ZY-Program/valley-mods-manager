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
class GraphLayout:
    rects: dict[str, GraphRect]
    width: float
    height: float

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


def related_nodes(scan: ScanResult, selected_uid: str | None) -> set[str]:
    if not selected_uid or selected_uid not in scan.nodes:
        return set()
    selected = scan.nodes[selected_uid]
    related = {selected_uid}
    related.update(dep.unique_id for dep in selected.dependencies if dep.unique_id in scan.nodes)
    related.update(selected.dependents)
    return related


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
