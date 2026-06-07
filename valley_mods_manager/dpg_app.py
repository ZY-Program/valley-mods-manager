from __future__ import annotations

import math
import os
import textwrap
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import dearpygui.dearpygui as dpg

from .actions import ActionPlan, ActionPlanner, apply_action_plan
from .dpi import get_system_dpi_scale
from .graph_layout import (
    GraphLayout,
    RouteGraphInfo,
    ViewTransform,
    build_route_graph_layout,
    matching_nodes,
    route_highlight_info,
    short_route_label,
)
from .models import ModNode, ScanResult
from .native_dialogs import choose_directory
from .scanner import discover_default_game_path, scan_game
from .state import Profile, StateStore
from .window_theme import apply_windows_dark_titlebar


STATUS_FILTERS = ["全部", "启用", "禁用", "风险", "DLL", "内容包"]
ROUTE_GROUP_LABELS = {
    "trunk": "主干依赖",
    "branch": "支线模组",
    "optional": "可选依赖",
    "orphan": "独立模组",
    "risk": "风险节点",
}
ROUTE_GROUP_ORDER = ("trunk", "branch", "optional", "orphan", "risk")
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
LIST_BADGE_COLORS = {
    "DLL": (93, 178, 255, 255),
    "内容包": (91, 202, 136, 255),
    "混合包": (132, 190, 255, 255),
    "普通内容": (174, 185, 198, 255),
    "启用": (91, 202, 136, 255),
    "禁用": (136, 145, 156, 255),
    "风险": (238, 105, 105, 255),
    "风险节点": (238, 105, 105, 255),
    "主干": (86, 166, 255, 255),
    "支线": (102, 210, 150, 255),
    "可选": (240, 185, 94, 255),
    "独立": (151, 166, 184, 255),
}
LIST_BADGE_THEMES = {
    "DLL": "badge_blue_theme",
    "混合包": "badge_blue_theme",
    "内容包": "badge_green_theme",
    "普通内容": "badge_gray_theme",
    "启用": "badge_green_theme",
    "禁用": "badge_gray_theme",
    "风险": "badge_red_theme",
    "风险节点": "badge_red_theme",
    "主干": "badge_blue_theme",
    "支线": "badge_green_theme",
    "可选": "badge_yellow_theme",
    "独立": "badge_gray_theme",
}
BADGE_DISPLAY_LABELS = {
    "混合包": "混合",
    "普通内容": "普通",
    "风险节点": "风险",
}
PACKAGE_RAIL_THEMES = {
    "DLL": "rail_blue_theme",
    "混合包": "rail_cyan_theme",
    "内容包": "rail_green_theme",
    "普通内容": "rail_gray_theme",
    "风险": "rail_red_theme",
    "禁用": "rail_gray_theme",
    "selected": "rail_selected_theme",
}
PACKAGE_TABLE_WEIGHTS = (0.60, 0.17, 0.14, 0.09)
COMPONENT_TABLE_WEIGHTS = (0.62, 0.20, 0.18)
MIN_SCALE = 0.45
MAX_SCALE = 2.4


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


def build_package_summaries(
    scan: ScanResult,
    route: RouteGraphInfo | None,
    match_uids: set[str] | frozenset[str] | None = None,
) -> tuple[PackageSummary, ...]:
    matches = set(match_uids) if match_uids is not None else set(scan.nodes)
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
        if not matched_uids:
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
                route_badge=_package_route_badge(scan, route, node_uids),
                risk_count=sum(1 for node in nodes if _is_risk_node(node)),
                upstream_uids=upstream_uids,
                downstream_uids=downstream_uids,
                required_issue_refs=required_issue_refs,
                optional_issue_refs=optional_issue_refs,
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
    has_disabled = any(not node.enabled for node in nodes)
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
    if has_disabled:
        badges.append("禁用")
    return tuple(badges)


def _package_route_badge(scan: ScanResult, route: RouteGraphInfo | None, node_uids: tuple[str, ...]) -> str:
    if any(_is_risk_node(scan.nodes[uid]) for uid in node_uids):
        return PACKAGE_ROLE_LABELS["risk"]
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


class DearPyGuiApp:
    def __init__(self, initial_game_path: Path | None = None, initial_mods_path: Path | None = None):
        self.store = StateStore()
        default_path = initial_game_path or _legacy_game_path(initial_mods_path) or self._initial_game_path()
        self.game_path = str(default_path) if default_path else ""

        self.scan: ScanResult | None = None
        self.planner: ActionPlanner | None = None
        self.layout: GraphLayout | None = None
        self.ui_scale = get_system_dpi_scale()
        self.graph_min_scale = MIN_SCALE * self.ui_scale
        self.graph_max_scale = MAX_SCALE * self.ui_scale
        self.transform = self._new_transform()
        self.selected_uid: str | None = None
        self.search_text = ""
        self.status_filter = "全部"
        self.pending_plan: ActionPlan | None = None
        self.pending_snapshot_reason: str | None = None
        self._graph_animation: dict[str, float] | None = None
        self._last_canvas_size = (0, 0)
        self._last_top_path_width = 0
        self._panning_graph = False
        self._last_pan_mouse_pos: tuple[float, float] | None = None
        self._module_tree_handlers: list[int | str] = []
        self._needs_redraw = True
        self._titlebar_themed = False
        self._default_font: int | str | None = None
        self._sidebar_font: int | str | None = None
        self._sidebar_meta_font: int | str | None = None

    def run(self) -> None:
        dpg.create_context()
        self._load_font()
        self._create_theme()
        self._build_ui()
        self._create_handlers()
        dpg.create_viewport(
            title="Valley Mods Manager",
            width=self.s(1420),
            height=self.s(860),
            min_width=self.s(1120),
            min_height=self.s(720),
            decorated=True,
            clear_color=(18, 22, 28, 255),
        )
        dpg.setup_dearpygui()
        dpg.show_viewport()
        dpg.set_primary_window("main_window", True)
        if self.game_path:
            dpg.set_value("mods_path_input", self.game_path)
            self.scan_current_path()

        while dpg.is_dearpygui_running():
            if not self._titlebar_themed:
                self._titlebar_themed = apply_windows_dark_titlebar("Valley Mods Manager")
            self._sync_top_bar_width()
            self._sync_canvas_size()
            self._tick_graph_animation()
            if self._needs_redraw:
                self.redraw_graph()
            dpg.render_dearpygui_frame()
        dpg.destroy_context()

    def _initial_game_path(self) -> Path | None:
        if self.store.data.last_game_path:
            stored = Path(self.store.data.last_game_path)
            if stored.exists():
                return stored
        return discover_default_game_path()

    def s(self, value: float) -> int:
        return max(1, int(round(value * self.ui_scale)))

    def sf(self, value: float) -> float:
        return value * self.ui_scale

    def ls(self, value: float) -> int:
        """Compact list scale: keep the sidebar dense on 150% Windows DPI."""
        density_scale = 1.0 + max(0.0, min(self.ui_scale - 1.0, 1.0)) * 0.35
        return max(1, int(round(value * density_scale)))

    def _new_transform(self) -> ViewTransform:
        return ViewTransform(scale=self.ui_scale, offset_x=self.sf(18), offset_y=self.sf(12))

    def _load_font(self) -> None:
        candidates = [
            Path(r"C:\Windows\Fonts\msyh.ttc"),
            Path(r"C:\Windows\Fonts\msyh.ttf"),
            Path(r"C:\Windows\Fonts\simhei.ttf"),
        ]
        with dpg.font_registry():
            for candidate in candidates:
                if candidate.exists():
                    try:
                        self._default_font = dpg.add_font(str(candidate), self.s(17))
                        self._sidebar_font = dpg.add_font(str(candidate), self.ls(15))
                        self._sidebar_meta_font = dpg.add_font(str(candidate), self.ls(13))
                        dpg.bind_font(self._default_font)
                        return
                    except Exception:
                        self._default_font = None
                        self._sidebar_font = None
                        self._sidebar_meta_font = None
                        continue

    def _create_theme(self) -> None:
        with dpg.theme(tag="dark_tool_theme"):
            with dpg.theme_component(dpg.mvAll):
                dpg.add_theme_color(dpg.mvThemeCol_WindowBg, (18, 22, 28, 255), category=dpg.mvThemeCat_Core)
                dpg.add_theme_color(dpg.mvThemeCol_ChildBg, (24, 29, 37, 255), category=dpg.mvThemeCat_Core)
                dpg.add_theme_color(dpg.mvThemeCol_FrameBg, (36, 43, 54, 255), category=dpg.mvThemeCat_Core)
                dpg.add_theme_color(dpg.mvThemeCol_FrameBgHovered, (47, 58, 72, 255), category=dpg.mvThemeCat_Core)
                dpg.add_theme_color(dpg.mvThemeCol_FrameBgActive, (56, 69, 86, 255), category=dpg.mvThemeCat_Core)
                dpg.add_theme_color(dpg.mvThemeCol_Button, (42, 71, 99, 255), category=dpg.mvThemeCat_Core)
                dpg.add_theme_color(dpg.mvThemeCol_ButtonHovered, (58, 94, 127, 255), category=dpg.mvThemeCat_Core)
                dpg.add_theme_color(dpg.mvThemeCol_ButtonActive, (73, 112, 146, 255), category=dpg.mvThemeCat_Core)
                dpg.add_theme_color(dpg.mvThemeCol_Header, (42, 55, 70, 255), category=dpg.mvThemeCat_Core)
                dpg.add_theme_color(dpg.mvThemeCol_HeaderHovered, (55, 73, 92, 255), category=dpg.mvThemeCat_Core)
                dpg.add_theme_color(dpg.mvThemeCol_Text, (224, 231, 239, 255), category=dpg.mvThemeCat_Core)
                dpg.add_theme_color(dpg.mvThemeCol_Border, (64, 76, 91, 255), category=dpg.mvThemeCat_Core)
                dpg.add_theme_style(dpg.mvStyleVar_WindowRounding, self.s(8), category=dpg.mvThemeCat_Core)
                dpg.add_theme_style(dpg.mvStyleVar_ChildRounding, self.s(8), category=dpg.mvThemeCat_Core)
                dpg.add_theme_style(dpg.mvStyleVar_FrameRounding, self.s(6), category=dpg.mvThemeCat_Core)
                dpg.add_theme_style(dpg.mvStyleVar_WindowPadding, self.s(10), self.s(10), category=dpg.mvThemeCat_Core)
                dpg.add_theme_style(dpg.mvStyleVar_FramePadding, self.s(8), self.s(5), category=dpg.mvThemeCat_Core)
                dpg.add_theme_style(dpg.mvStyleVar_ItemSpacing, self.s(8), self.s(7), category=dpg.mvThemeCat_Core)
        with dpg.theme(tag="selected_list_item_theme"):
            with dpg.theme_component(dpg.mvAll):
                dpg.add_theme_color(dpg.mvThemeCol_Text, (255, 229, 162, 255), category=dpg.mvThemeCat_Core)
                dpg.add_theme_color(dpg.mvThemeCol_Header, (52, 45, 32, 120), category=dpg.mvThemeCat_Core)
                dpg.add_theme_color(dpg.mvThemeCol_HeaderHovered, (64, 54, 37, 150), category=dpg.mvThemeCat_Core)
                dpg.add_theme_color(dpg.mvThemeCol_HeaderActive, (74, 60, 39, 180), category=dpg.mvThemeCat_Core)
        with dpg.theme(tag="muted_list_item_theme"):
            with dpg.theme_component(dpg.mvAll):
                dpg.add_theme_color(dpg.mvThemeCol_Text, (112, 124, 139, 210), category=dpg.mvThemeCat_Core)
        self._create_package_list_themes()
        dpg.bind_theme("dark_tool_theme")

    def _create_package_list_themes(self) -> None:
        self._create_package_block_theme()
        self._create_list_surface_theme("left_toolbar_theme", child_bg=(17, 23, 32, 255), border=(44, 59, 78, 150), rounding=6, padding=(8, 7), spacing=(6, 5))
        self._create_list_surface_theme("package_list_header_theme", child_bg=(0, 0, 0, 0), border=(0, 0, 0, 0), rounding=0, padding=(7, 1), spacing=(4, 1))
        self._create_list_surface_theme("package_row_theme", child_bg=(17, 23, 31, 255), border=(38, 50, 65, 145), rounding=5, padding=(7, 4), spacing=(5, 2))
        self._create_list_surface_theme("package_row_selected_theme", child_bg=(22, 34, 52, 255), border=(76, 123, 184, 210), rounding=6, padding=(7, 5), spacing=(5, 3))
        self._create_list_surface_theme("package_row_risk_theme", child_bg=(18, 23, 31, 255), border=(105, 61, 70, 165), rounding=5, padding=(7, 4), spacing=(5, 2))
        self._create_list_surface_theme("package_row_disabled_theme", child_bg=(16, 20, 27, 255), border=(35, 43, 54, 120), rounding=5, padding=(7, 4), spacing=(5, 2))
        self._create_list_surface_theme("package_inspector_card_theme", child_bg=(21, 33, 51, 255), border=(67, 114, 176, 225), rounding=6, padding=(7, 6), spacing=(6, 4))
        self._create_list_surface_theme("package_inline_inspector_theme", child_bg=(18, 25, 36, 255), border=(42, 57, 76, 140), rounding=5, padding=(7, 5), spacing=(5, 4))
        self._create_badge_theme("badge_blue_theme", bg=(23, 42, 58, 205), hover=(28, 50, 69, 220), text=(126, 191, 245, 255))
        self._create_badge_theme("badge_green_theme", bg=(22, 47, 37, 205), hover=(26, 57, 44, 220), text=(121, 217, 154, 255))
        self._create_badge_theme("badge_yellow_theme", bg=(59, 47, 27, 205), hover=(72, 56, 32, 220), text=(238, 189, 91, 255))
        self._create_badge_theme("badge_red_theme", bg=(62, 35, 40, 205), hover=(76, 43, 48, 220), text=(244, 126, 126, 255))
        self._create_badge_theme("badge_gray_theme", bg=(31, 37, 46, 205), hover=(38, 45, 55, 220), text=(158, 171, 186, 255))
        self._create_rail_theme("rail_blue_theme", (75, 155, 232, 190))
        self._create_rail_theme("rail_cyan_theme", (95, 190, 213, 190))
        self._create_rail_theme("rail_green_theme", (74, 187, 118, 180))
        self._create_rail_theme("rail_yellow_theme", (225, 174, 79, 210))
        self._create_rail_theme("rail_red_theme", (226, 88, 94, 255))
        self._create_rail_theme("rail_gray_theme", (95, 108, 123, 130))
        self._create_rail_theme("rail_selected_theme", (245, 199, 111, 255))

    def _create_package_block_theme(self) -> None:
        with dpg.theme(tag="package_block_theme"):
            with dpg.theme_component(dpg.mvAll):
                dpg.add_theme_color(dpg.mvThemeCol_ChildBg, (0, 0, 0, 0), category=dpg.mvThemeCat_Core)
                dpg.add_theme_color(dpg.mvThemeCol_Border, (0, 0, 0, 0), category=dpg.mvThemeCat_Core)
                dpg.add_theme_style(dpg.mvStyleVar_ChildRounding, 0, category=dpg.mvThemeCat_Core)
                dpg.add_theme_style(dpg.mvStyleVar_WindowPadding, 0, 0, category=dpg.mvThemeCat_Core)
                dpg.add_theme_style(dpg.mvStyleVar_ItemSpacing, 0, 0, category=dpg.mvThemeCat_Core)

    def _create_list_surface_theme(
        self,
        tag: str,
        child_bg: tuple[int, int, int, int],
        border: tuple[int, int, int, int],
        rounding: int = 2,
        padding: tuple[int, int] = (4, 2),
        spacing: tuple[int, int] = (4, 2),
    ) -> None:
        with dpg.theme(tag=tag):
            with dpg.theme_component(dpg.mvAll):
                dpg.add_theme_color(dpg.mvThemeCol_ChildBg, child_bg, category=dpg.mvThemeCat_Core)
                dpg.add_theme_color(dpg.mvThemeCol_Border, border, category=dpg.mvThemeCat_Core)
                dpg.add_theme_color(dpg.mvThemeCol_TableRowBg, child_bg, category=dpg.mvThemeCat_Core)
                dpg.add_theme_color(dpg.mvThemeCol_TableRowBgAlt, child_bg, category=dpg.mvThemeCat_Core)
                dpg.add_theme_style(dpg.mvStyleVar_ChildRounding, self.ls(rounding), category=dpg.mvThemeCat_Core)
                dpg.add_theme_style(dpg.mvStyleVar_WindowPadding, self.ls(padding[0]), self.ls(padding[1]), category=dpg.mvThemeCat_Core)
                dpg.add_theme_style(dpg.mvStyleVar_ItemSpacing, self.ls(spacing[0]), self.ls(spacing[1]), category=dpg.mvThemeCat_Core)

    def _create_child_theme(
        self,
        tag: str,
        child_bg: tuple[int, int, int, int],
        border: tuple[int, int, int, int],
    ) -> None:
        with dpg.theme(tag=tag):
            with dpg.theme_component(dpg.mvAll):
                dpg.add_theme_color(dpg.mvThemeCol_ChildBg, child_bg, category=dpg.mvThemeCat_Core)
                dpg.add_theme_color(dpg.mvThemeCol_Border, border, category=dpg.mvThemeCat_Core)
                dpg.add_theme_style(dpg.mvStyleVar_ChildRounding, self.s(6), category=dpg.mvThemeCat_Core)
                dpg.add_theme_style(dpg.mvStyleVar_WindowPadding, self.s(9), self.s(8), category=dpg.mvThemeCat_Core)
                dpg.add_theme_style(dpg.mvStyleVar_ItemSpacing, self.s(6), self.s(5), category=dpg.mvThemeCat_Core)

    def _create_badge_theme(
        self,
        tag: str,
        bg: tuple[int, int, int, int],
        hover: tuple[int, int, int, int],
        text: tuple[int, int, int, int],
    ) -> None:
        with dpg.theme(tag=tag):
            with dpg.theme_component(dpg.mvAll):
                dpg.add_theme_color(dpg.mvThemeCol_Button, bg, category=dpg.mvThemeCat_Core)
                dpg.add_theme_color(dpg.mvThemeCol_ButtonHovered, hover, category=dpg.mvThemeCat_Core)
                dpg.add_theme_color(dpg.mvThemeCol_ButtonActive, bg, category=dpg.mvThemeCat_Core)
                dpg.add_theme_color(dpg.mvThemeCol_Text, text, category=dpg.mvThemeCat_Core)
                dpg.add_theme_style(dpg.mvStyleVar_FrameRounding, self.ls(3), category=dpg.mvThemeCat_Core)
                dpg.add_theme_style(dpg.mvStyleVar_FramePadding, self.ls(4), self.ls(1), category=dpg.mvThemeCat_Core)

    def _create_rail_theme(self, tag: str, color: tuple[int, int, int, int]) -> None:
        with dpg.theme(tag=tag):
            with dpg.theme_component(dpg.mvAll):
                dpg.add_theme_color(dpg.mvThemeCol_Button, color, category=dpg.mvThemeCat_Core)
                dpg.add_theme_color(dpg.mvThemeCol_ButtonHovered, color, category=dpg.mvThemeCat_Core)
                dpg.add_theme_color(dpg.mvThemeCol_ButtonActive, color, category=dpg.mvThemeCat_Core)
                dpg.add_theme_color(dpg.mvThemeCol_Border, color, category=dpg.mvThemeCat_Core)
                dpg.add_theme_style(dpg.mvStyleVar_FrameRounding, self.ls(1), category=dpg.mvThemeCat_Core)
                dpg.add_theme_style(dpg.mvStyleVar_FramePadding, 0, 0, category=dpg.mvThemeCat_Core)

    def _build_ui(self) -> None:
        with dpg.window(tag="main_window", no_title_bar=True, no_resize=True, no_move=True, no_scrollbar=True, no_scroll_with_mouse=True):
            with dpg.group(horizontal=True):
                dpg.add_text("游戏目录", tag="mods_path_label")
                dpg.add_input_text(tag="mods_path_input", default_value=self.game_path, width=self.s(520), callback=self._on_path_edited)
                dpg.add_button(label="浏览", tag="browse_button", width=self.s(72), callback=self.browse_mods_path)
                dpg.add_button(label="扫描", tag="scan_button", width=self.s(72), callback=self.scan_current_path)
            dpg.add_separator()
            dpg.add_text("请选择 Stardew Valley 游戏根目录并扫描。", tag="status_text", color=(164, 178, 196, 255))

            with dpg.table(tag="main_table", header_row=False, resizable=True, policy=dpg.mvTable_SizingStretchProp):
                dpg.add_table_column(init_width_or_weight=0.24)
                dpg.add_table_column(init_width_or_weight=0.52)
                dpg.add_table_column(init_width_or_weight=0.24)
                with dpg.table_row():
                    with dpg.table_cell():
                        self._build_left_panel()
                    with dpg.table_cell():
                        self._build_graph_panel()
                    with dpg.table_cell():
                        self._build_right_panel()

        with dpg.file_dialog(
            tag="mods_dialog",
            show=False,
            modal=True,
            directory_selector=True,
            width=self.s(760),
            height=self.s(480),
            callback=self._on_directory_selected,
        ):
            dpg.add_file_extension(".*")

        self._build_plan_dialog()
        self._build_message_dialog()

    def _build_left_panel(self) -> None:
        with dpg.child_window(tag="left_panel", height=-1, border=True):
            with dpg.child_window(tag="left_toolbar", height=self.ls(116), border=True, no_scrollbar=True, no_scroll_with_mouse=True) as toolbar:
                with dpg.group(horizontal=True):
                    title = dpg.add_button(label="模组包", width=self.ls(62), height=self.ls(20), callback=lambda *_: None)
                    dpg.bind_item_theme(title, "badge_blue_theme")
                    self._add_sidebar_text("检查器列表", color=(160, 176, 196, 255), meta=True)
                dpg.add_input_text(tag="search_input", hint="搜索名称 / UniqueID / 顶层目录", callback=self._on_search_changed)
                dpg.add_combo(STATUS_FILTERS, tag="status_filter", default_value="全部", callback=self._on_status_filter_changed)
                self._add_sidebar_text("0 个组件", tag="left_count_text", color=(126, 143, 164, 255), meta=True)
            dpg.bind_item_theme(toolbar, "left_toolbar_theme")
            dpg.add_spacer(height=self.ls(6))
            with dpg.child_window(tag="module_list", height=-1, border=False):
                dpg.add_text("尚未扫描。", color=(142, 157, 176, 255))

    def _build_graph_panel(self) -> None:
        with dpg.child_window(tag="graph_panel", height=-1, border=True):
            with dpg.group(horizontal=True):
                dpg.add_text("依赖路线图", color=(237, 190, 114, 255))
                dpg.add_button(label="重置视图", width=self.s(86), callback=self.reset_graph_view)
                dpg.add_text("右键拖拽平移，滚轮缩放，左键选择节点", color=(142, 157, 176, 255))
            dpg.add_separator()
            with dpg.child_window(tag="graph_canvas_host", height=-1, border=False):
                with dpg.drawlist(tag="graph_canvas", width=self.s(820), height=self.s(620)):
                    pass

    def _build_right_panel(self) -> None:
        with dpg.child_window(tag="right_panel", height=-1, border=True):
            dpg.add_text("详情", color=(237, 190, 114, 255))
            dpg.add_separator()
            dpg.add_text("未选择组件。", tag="details_text", wrap=330)
            dpg.add_spacer(height=8)
            with dpg.group(horizontal=True):
                dpg.add_button(label="预览关闭", width=self.s(112), callback=self.preview_disable_selected)
                dpg.add_button(label="预览启用", width=self.s(112), callback=self.preview_enable_selected)
            dpg.add_separator()
            dpg.add_text("配置组", color=(237, 190, 114, 255))
            dpg.add_combo([], tag="profile_combo", width=-1)
            dpg.add_input_text(tag="profile_name_input", hint="新配置组名称", width=-1)
            with dpg.group(horizontal=True):
                dpg.add_button(label="保存当前", width=self.s(112), callback=self.save_profile)
                dpg.add_button(label="预览应用", width=self.s(112), callback=self.preview_apply_profile)
            self.refresh_profiles()

    def _build_plan_dialog(self) -> None:
        with dpg.window(tag="plan_dialog", label="操作预览", modal=True, show=False, width=self.s(680), height=self.s(560)):
            dpg.add_text("", tag="plan_title", color=(237, 190, 114, 255))
            dpg.add_separator()
            with dpg.child_window(height=self.s(430), border=False):
                dpg.add_text("", tag="plan_body", wrap=self.s(640))
            dpg.add_separator()
            with dpg.group(horizontal=True):
                dpg.add_button(label="取消", width=self.s(110), callback=lambda: dpg.hide_item("plan_dialog"))
                dpg.add_button(label="确认应用", tag="plan_confirm_button", width=self.s(130), callback=self.apply_pending_plan)

    def _build_message_dialog(self) -> None:
        with dpg.window(tag="message_dialog", label="提示", modal=True, show=False, width=self.s(560), height=self.s(260)):
            dpg.add_text("", tag="message_title", color=(237, 190, 114, 255))
            dpg.add_separator()
            dpg.add_text("", tag="message_body", wrap=self.s(520))
            dpg.add_spacer(height=12)
            dpg.add_button(label="关闭", width=self.s(100), callback=lambda: dpg.hide_item("message_dialog"))

    def _create_handlers(self) -> None:
        with dpg.handler_registry():
            dpg.add_mouse_wheel_handler(callback=self._on_mouse_wheel)
            dpg.add_mouse_drag_handler(button=dpg.mvMouseButton_Right, threshold=0.0, callback=self._on_mouse_drag)
            dpg.add_mouse_release_handler(button=dpg.mvMouseButton_Right, callback=self._on_mouse_release)
            dpg.add_mouse_click_handler(button=dpg.mvMouseButton_Left, callback=self._on_mouse_click)

    def _on_path_edited(self, _sender: int | str, app_data: str) -> None:
        self.game_path = app_data

    def _on_directory_selected(self, _sender: int | str, app_data: dict[str, Any]) -> None:
        path = app_data.get("file_path_name") or app_data.get("current_path")
        if path:
            self.game_path = str(path)
            dpg.set_value("mods_path_input", self.game_path)
            self.scan_current_path()

    def browse_mods_path(self) -> None:
        selected = choose_directory("选择 Stardew Valley 游戏根目录", self.game_path)
        if selected:
            self.game_path = str(selected)
            dpg.set_value("mods_path_input", self.game_path)
            self.scan_current_path()
        elif os.name != "nt":
            dpg.show_item("mods_dialog")

    def scan_current_path(self) -> None:
        path = Path(dpg.get_value("mods_path_input") or self.game_path)
        if not path.exists() or not path.is_dir():
            self.show_message("路径无效", "请选择有效的 Stardew Valley 游戏根目录。")
            return
        try:
            self.scan = scan_game(path)
            self.planner = ActionPlanner(self.scan)
            self.selected_uid = None
            self.transform = self._new_transform()
            self.store.set_last_game_path(path)
            self.update_layout()
            self.rebuild_module_list()
            self.show_overview()
            self.refresh_profiles()
            smapi_status = "已检测到 SMAPI" if self.scan.smapi and self.scan.smapi.installed else "未检测到 SMAPI"
            self.set_status(f"已扫描 {len(self.scan.nodes)} 个组件，{len(self.scan.top_dirs)} 个顶层模组组；{smapi_status}。")
        except Exception as exc:  # noqa: BLE001
            self.show_message("扫描失败", str(exc))

    def update_layout(self) -> None:
        if not self.scan:
            self.layout = None
            return
        matches = matching_nodes(self.scan, self.search_text, self.status_filter)
        self.layout = build_route_graph_layout(
            self.scan,
            matches,
        )
        self._needs_redraw = True

    def rebuild_module_list(self) -> None:
        self._clear_module_tree_handlers()
        dpg.delete_item("module_list", children_only=True)
        if not self.scan:
            dpg.add_text("尚未扫描。", parent="module_list", color=(142, 157, 176, 255))
            dpg.set_value("left_count_text", "0 个组件")
            return
        matches = matching_nodes(self.scan, self.search_text, self.status_filter)
        if not self.layout or not self.layout.route:
            self.layout = build_route_graph_layout(
                self.scan,
                matches,
            )
        assert self.layout and self.layout.route
        summaries = build_package_summaries(self.scan, self.layout.route, matches)
        dpg.set_value("left_count_text", f"{len(summaries)} 个包 / {len(matches)} / {len(self.scan.nodes)} 个组件（按包分组）")
        if not summaries:
            dpg.add_text("没有匹配的组件。", parent="module_list", color=(142, 157, 176, 255))
            return

        self._add_package_list_header()
        for summary in summaries:
            self._add_package_summary(summary)

    def _add_package_list_header(self) -> None:
        header = dpg.add_child_window(
            parent="module_list",
            height=self.ls(22),
            border=False,
            no_scrollbar=True,
            no_scroll_with_mouse=True,
        )
        dpg.bind_item_theme(header, "package_list_header_theme")
        with dpg.table(
            parent=header,
            header_row=False,
            resizable=False,
            policy=dpg.mvTable_SizingStretchProp,
            borders_innerV=False,
            borders_innerH=False,
            borders_outerH=False,
            borders_outerV=False,
        ):
            self._add_package_table_columns()
            with dpg.table_row():
                for label in ("名称", "类型", "状态", "数量"):
                    with dpg.table_cell():
                        self._add_sidebar_text(label, color=(112, 128, 148, 255), meta=True)
        dpg.add_spacer(parent="module_list", height=self.ls(1))

    def _add_package_summary(self, summary: PackageSummary) -> None:
        selected = bool(self.selected_uid and self.selected_uid in summary.node_uids)
        container = dpg.add_child_window(
            parent="module_list",
            height=self._package_card_height(summary, selected),
            border=True,
            no_scrollbar=True,
            no_scroll_with_mouse=True,
        )
        dpg.bind_item_theme(container, "package_inspector_card_theme" if selected else self._package_row_theme(summary, selected))
        click_target = self._add_package_header(summary, selected, parent=container)
        if summary.representative_uid:
            self._bind_tree_node_select(click_target, summary.representative_uid)
        if selected:
            dpg.add_spacer(parent=container, height=self.ls(3))
            self._add_package_inspector(summary, parent=container)
        dpg.add_spacer(parent="module_list", height=self.ls(4))

    def _add_package_header(self, summary: PackageSummary, selected: bool, parent: int | str) -> int | str:
        with dpg.group(parent=parent) as header:
            with dpg.table(
                parent=header,
                header_row=False,
                resizable=False,
                policy=dpg.mvTable_SizingStretchProp,
                borders_innerV=False,
                borders_innerH=False,
                borders_outerH=False,
                borders_outerV=False,
            ):
                self._add_package_table_columns()
                with dpg.table_row():
                    with dpg.table_cell():
                        with dpg.group(horizontal=True):
                            self._add_package_marker(summary, selected)
                            name_color = (255, 224, 156, 255) if selected else (220, 229, 239, 255)
                            if not summary.enabled and not selected:
                                name_color = (150, 160, 172, 255)
                            self._add_sidebar_text(_shorten(summary.label, 27), color=name_color)
                            if summary.risk_count:
                                self._add_sidebar_text(f"!{summary.risk_count}", color=(238, 105, 105, 255), meta=True)
                    with dpg.table_cell():
                        self._add_tag_text(summary.type_badges[0])
                    with dpg.table_cell():
                        self._add_tag_text("禁用" if not summary.enabled else "启用", dim=not selected)
                    with dpg.table_cell():
                        marker = "^" if selected else "v"
                        self._add_sidebar_text(f"{len(summary.node_uids)} {marker}", color=(150, 166, 187, 255), meta=True)
        return header

    def _package_card_height(self, summary: PackageSummary, selected: bool) -> int:
        if not selected:
            return self.ls(38)
        issue_lines = int(bool(summary.required_issue_refs)) + int(bool(summary.optional_issue_refs))
        component_lines = max(1, len(summary.node_uids))
        return self.ls(58 + 2 * 26 + issue_lines * 22 + component_lines * 20)

    def _add_package_inspector(self, summary: PackageSummary, parent: int | str) -> None:
        inspector = dpg.add_child_window(
            parent=parent,
            height=-1,
            border=False,
            no_scrollbar=True,
            no_scroll_with_mouse=True,
        )
        dpg.bind_item_theme(inspector, "package_inline_inspector_theme")
        self._add_inspector_section_title("上游依赖", parent=inspector)
        self._add_relation_chip_row(summary.upstream_uids, parent=inspector, empty_text="无")
        self._add_inspector_section_title("下游依赖", parent=inspector)
        self._add_relation_chip_row(summary.downstream_uids, parent=inspector, empty_text="无")
        if summary.required_issue_refs or summary.optional_issue_refs:
            self._add_inspector_section_title("问题", parent=inspector)
            self._add_issue_chip_row(summary.required_issue_refs, summary.optional_issue_refs, parent=inspector)
        self._add_component_table(summary, parent=inspector)

    def _add_chip_row(self, label: str, uids: frozenset[str], parent: int | str, empty_text: str) -> None:
        with dpg.group(horizontal=True, parent=parent):
            dpg.add_text(label, color=(142, 157, 176, 255))
            if not uids:
                dpg.add_text(empty_text, color=(88, 102, 120, 255))
                return
            assert self.scan is not None
            nodes = sorted((self.scan.nodes[uid] for uid in uids if uid in self.scan.nodes), key=lambda node: node.name.lower())
            for node in nodes[:3]:
                self._add_list_badge(short_route_label(node), compact=True)
            if len(nodes) > 3:
                self._add_list_badge(f"+{len(nodes) - 3}", compact=True)

    def _add_relation_text_row(self, label: str, uids: frozenset[str], parent: int | str, empty_text: str) -> None:
        with dpg.group(horizontal=True, parent=parent):
            dpg.add_text(label, color=(126, 143, 164, 255))
            if not uids:
                dpg.add_text(empty_text, color=(82, 96, 114, 255))
                return
            assert self.scan is not None
            nodes = sorted((self.scan.nodes[uid] for uid in uids if uid in self.scan.nodes), key=lambda node: node.name.lower())
            labels = tuple(short_route_label(node, limit=18) for node in nodes)
            text = _compact_text_list(labels, limit=4, width=18)
            dpg.add_text(text, color=(177, 190, 207, 255))

    def _add_relation_summary_row(self, label: str, uids: frozenset[str], parent: int | str, empty_text: str) -> None:
        summary, count = self._format_relation_summary(uids, empty_text=empty_text)
        with dpg.group(horizontal=True, parent=parent):
            self._add_sidebar_text(f"{label} {count}", color=(124, 141, 162, 255), meta=True)
            self._add_sidebar_text(summary, color=(176, 189, 206, 255), meta=True, wrap=self.s(300))

    def _add_inspector_section_title(self, label: str, parent: int | str) -> None:
        self._add_sidebar_text(label, color=(128, 146, 169, 255), meta=True, parent=parent)

    def _add_relation_chip_row(self, uids: frozenset[str], parent: int | str, empty_text: str) -> None:
        with dpg.group(horizontal=True, parent=parent):
            if not uids or not self.scan:
                self._add_sidebar_text(empty_text, color=(86, 101, 120, 255), meta=True)
                return
            nodes = sorted((self.scan.nodes[uid] for uid in uids if uid in self.scan.nodes), key=lambda node: node.name.lower())
            for node in nodes[:4]:
                self._add_list_badge(short_route_label(node, limit=16), compact=True)
            if len(nodes) > 4:
                self._add_list_badge(f"+{len(nodes) - 4}", compact=True)

    def _add_issue_chip_row(self, required_refs: tuple[str, ...], optional_refs: tuple[str, ...], parent: int | str) -> None:
        with dpg.group(horizontal=True, parent=parent):
            if required_refs:
                self._add_list_badge("风险", compact=True)
                self._add_sidebar_text(_shorten(required_refs[0], 18), color=(238, 105, 105, 255), meta=True)
                if len(required_refs) > 1:
                    self._add_list_badge(f"+{len(required_refs) - 1}", compact=True)
            if optional_refs:
                self._add_list_badge("可选", compact=True)
                self._add_sidebar_text(_shorten(optional_refs[0], 18), color=(240, 185, 94, 255), meta=True)
                if len(optional_refs) > 1:
                    self._add_list_badge(f"+{len(optional_refs) - 1}", compact=True)

    def _add_issue_summary_row(
        self,
        label: str,
        refs: tuple[str, ...],
        color: tuple[int, int, int, int],
        parent: int | str,
    ) -> None:
        if not refs:
            return
        shown = _shorten(refs[0], 22)
        if len(refs) > 1:
            shown = f"{shown} +{len(refs) - 1}"
        with dpg.group(horizontal=True, parent=parent):
            self._add_sidebar_text(f"{label} {len(refs)}", color=color, meta=True)
            self._add_sidebar_text(shown, color=color, meta=True, wrap=self.s(300))

    def _format_relation_summary(self, uids: frozenset[str], empty_text: str) -> tuple[str, int]:
        if not uids or not self.scan:
            return empty_text, 0
        nodes = sorted((self.scan.nodes[uid] for uid in uids if uid in self.scan.nodes), key=lambda node: node.name.lower())
        labels = [_shorten(short_route_label(node), 18) for node in nodes[:3]]
        if len(nodes) > 3:
            labels.append(f"+{len(nodes) - 3}")
        return ", ".join(labels), len(nodes)

    def _add_component_card_row(self, node: ModNode, matched: bool, parent: int | str) -> None:
        item = dpg.add_selectable(
            label=self._component_row_label(node, matched),
            parent=parent,
            user_data=node.unique_id,
            callback=self._on_list_select,
            default_value=node.unique_id == self.selected_uid,
            span_columns=True,
        )
        if node.unique_id == self.selected_uid:
            dpg.bind_item_theme(item, "selected_list_item_theme")
        elif self._route_match_active() and not matched:
            dpg.bind_item_theme(item, "muted_list_item_theme")
        with dpg.group(horizontal=True, parent=parent):
            dpg.add_text("  ", color=(142, 157, 176, 0))
            for badge in self._component_badges(node):
                self._add_list_badge(badge)
            self._add_list_badge(self._component_route_badge(node.unique_id))

    def _add_component_table(self, summary: PackageSummary, parent: int | str) -> None:
        self._add_sidebar_text(f"组件 {len(summary.node_uids)}", color=(132, 148, 169, 255), meta=True, parent=parent)
        if not self.scan:
            return
        with dpg.table(
            parent=parent,
            header_row=False,
            resizable=False,
            policy=dpg.mvTable_SizingStretchProp,
            borders_innerH=False,
            borders_innerV=False,
            borders_outerH=False,
            borders_outerV=False,
        ):
            self._add_component_table_columns()
            for uid in summary.node_uids:
                node = self.scan.nodes[uid]
                matched = uid in summary.matched_uids
                self._add_component_compact_row(node, matched)

    def _add_component_compact_row(self, node: ModNode, matched: bool) -> None:
        with dpg.table_row():
            with dpg.table_cell():
                item = dpg.add_selectable(
                    label=self._component_row_label(node, matched),
                    user_data=node.unique_id,
                    callback=self._on_list_select,
                    default_value=node.unique_id == self.selected_uid,
                )
                if node.unique_id == self.selected_uid:
                    dpg.bind_item_theme(item, "selected_list_item_theme")
                elif self._route_match_active() and not matched:
                    dpg.bind_item_theme(item, "muted_list_item_theme")
                self._bind_sidebar_font(item)
            with dpg.table_cell():
                self._add_tag_text(self._component_type_badge(node), dim=self._route_match_active() and not matched)
            with dpg.table_cell():
                self._add_tag_text(self._component_state_badge(node), dim=self._route_match_active() and not matched)

    def _component_row_label(self, node: ModNode, matched: bool) -> str:
        prefix = ">" if node.unique_id == self.selected_uid else " "
        suffix = "" if matched or not self._route_match_active() else " · 未匹配"
        return f"{prefix} {short_route_label(node)}{suffix}"

    def _component_badges(self, node: ModNode) -> list[str]:
        badges = []
        if node.has_dll:
            badges.append("DLL")
        if node.is_content_pack:
            badges.append("内容包")
        if not node.has_dll and not node.is_content_pack:
            badges.append("普通内容")
        if _is_risk_node(node):
            badges.append("风险")
        if not node.enabled:
            badges.append("禁用")
        return badges

    def _component_type_badge(self, node: ModNode) -> str:
        if node.has_dll and node.is_content_pack:
            return "混合包"
        if node.has_dll:
            return "DLL"
        if node.is_content_pack:
            return "内容包"
        return "普通内容"

    def _component_state_badge(self, node: ModNode) -> str:
        return "禁用" if not node.enabled else "启用"

    def _component_route_badge(self, uid: str) -> str:
        if not self.scan or uid not in self.scan.nodes:
            return PACKAGE_ROLE_LABELS["branch"]
        if _is_risk_node(self.scan.nodes[uid]):
            return PACKAGE_ROLE_LABELS["risk"]
        role = "branch"
        if self.layout and self.layout.route:
            role = self.layout.route.roles.get(uid, "branch")
        return PACKAGE_ROLE_LABELS.get(role, PACKAGE_ROLE_LABELS["branch"])

    def _add_list_badge(self, label: str, compact: bool = False, parent: int | str | None = None) -> None:
        display_label = BADGE_DISPLAY_LABELS.get(label, label)
        width = self.ls(max(28 if compact else 40, 16 + len(display_label) * (7 if compact else 8)))
        kwargs: dict[str, Any] = {
            "label": display_label,
            "width": width,
            "height": self.ls(16 if compact else 18),
            "callback": lambda *_: None,
        }
        if parent is not None:
            kwargs["parent"] = parent
        item = dpg.add_button(**kwargs)
        dpg.bind_item_theme(item, LIST_BADGE_THEMES.get(label, "badge_gray_theme"))

    def _add_tag_text(self, label: str, dim: bool = False) -> None:
        color = LIST_BADGE_COLORS.get(label, (164, 178, 196, 255))
        if dim:
            color = (max(70, int(color[0] * 0.68)), max(75, int(color[1] * 0.68)), max(82, int(color[2] * 0.68)), 210)
        self._add_sidebar_text(BADGE_DISPLAY_LABELS.get(label, label), color=color, meta=True)

    def _add_sidebar_text(
        self,
        text: str,
        color: tuple[int, int, int, int],
        meta: bool = False,
        parent: int | str | None = None,
        tag: int | str | None = None,
        wrap: int | None = None,
    ) -> int | str:
        kwargs: dict[str, Any] = {"color": color}
        if parent is not None:
            kwargs["parent"] = parent
        if tag is not None:
            kwargs["tag"] = tag
        if wrap is not None:
            kwargs["wrap"] = wrap
        item = dpg.add_text(text, **kwargs)
        self._bind_sidebar_font(item, meta=meta)
        return item

    def _bind_sidebar_font(self, item: int | str, meta: bool = False) -> None:
        font = self._sidebar_meta_font if meta else self._sidebar_font
        if not font:
            return
        try:
            if dpg.does_item_exist(font) and dpg.does_item_exist(item):
                dpg.bind_item_font(item, font)
        except Exception:
            return

    def _add_package_table_columns(self) -> None:
        for weight in PACKAGE_TABLE_WEIGHTS:
            dpg.add_table_column(init_width_or_weight=weight)

    def _add_component_table_columns(self) -> None:
        for weight in COMPONENT_TABLE_WEIGHTS:
            dpg.add_table_column(init_width_or_weight=weight)

    def _package_row_theme(self, summary: PackageSummary, selected: bool) -> str:
        if selected:
            return "package_row_selected_theme"
        if summary.risk_count:
            return "package_row_risk_theme"
        if not summary.enabled:
            return "package_row_disabled_theme"
        return "package_row_theme"

    def _add_package_marker(self, summary: PackageSummary, selected: bool) -> None:
        color = self._package_accent_color(summary)
        if selected:
            color = (107, 175, 255, 255)
        self._add_sidebar_text(self._package_icon(summary), color=color, meta=True)

    def _add_package_rail(self, summary: PackageSummary, selected: bool) -> None:
        item = dpg.add_button(label="", width=self.ls(2), height=self.ls(22), callback=lambda *_: None)
        dpg.bind_item_theme(item, self._package_rail_theme(summary, selected))

    def _package_rail_theme(self, summary: PackageSummary, selected: bool) -> str:
        if selected:
            return PACKAGE_RAIL_THEMES["selected"]
        if summary.risk_count:
            return PACKAGE_RAIL_THEMES["风险"]
        if not summary.enabled:
            return PACKAGE_RAIL_THEMES["禁用"]
        primary = summary.type_badges[0] if summary.type_badges else "普通内容"
        return PACKAGE_RAIL_THEMES.get(primary, PACKAGE_RAIL_THEMES["普通内容"])

    def _package_icon(self, summary: PackageSummary) -> str:
        if summary.risk_count:
            return "!"
        if not summary.enabled:
            return "x"
        primary = summary.type_badges[0] if summary.type_badges else ""
        if primary == "混合包":
            return "◇"
        if primary == "DLL":
            return "○"
        if primary == "内容包":
            return "□"
        return "•"

    def _component_icon(self, node: ModNode) -> str:
        if _is_risk_node(node):
            return "!"
        if not node.enabled:
            return "x"
        if node.has_dll:
            return "○"
        if node.is_content_pack:
            return "□"
        return "•"

    def _package_accent_color(self, summary: PackageSummary) -> tuple[int, int, int, int]:
        if summary.risk_count:
            return (238, 105, 105, 255)
        if not summary.enabled:
            return (136, 145, 156, 255)
        primary = summary.type_badges[0] if summary.type_badges else ""
        return LIST_BADGE_COLORS.get(primary, (91, 202, 136, 255))

    def _format_node_refs(self, uids: frozenset[str]) -> str:
        if not self.scan:
            return ""
        labels = []
        for uid in sorted(uids, key=str.lower):
            node = self.scan.nodes.get(uid)
            labels.append(short_route_label(node) if node else uid)
        return _compact_text_list(tuple(labels))

    def _on_package_select(self, _sender: int | str, _app_data: bool, user_data: str | None) -> None:
        if user_data:
            self.select_node(user_data)

    def _bind_tree_node_select(self, item: int | str, uid: str) -> None:
        handler_tag = dpg.add_item_handler_registry()
        dpg.add_item_clicked_handler(button=dpg.mvMouseButton_Left, parent=handler_tag, user_data=uid, callback=self._on_tree_node_click)
        dpg.bind_item_handler_registry(item, handler_tag)
        self._module_tree_handlers.append(handler_tag)

    def _clear_module_tree_handlers(self) -> None:
        for handler in self._module_tree_handlers:
            if dpg.does_item_exist(handler):
                dpg.delete_item(handler)
        self._module_tree_handlers.clear()

    def _on_tree_node_click(self, _sender: int | str, _app_data: Any, user_data: str) -> None:
        self.select_node(user_data)

    def _route_tree_label(self, node: ModNode) -> str:
        badges = []
        if not node.enabled:
            badges.append("禁用")
        if node.has_dll:
            badges.append("DLL")
        if node.is_content_pack:
            badges.append("内容包")
        if node.missing_required or node.disabled_required:
            badges.append("风险")
        suffix = "" if not badges else f" [{', '.join(badges)}]"
        return f"{self._node_marker(node)} {short_route_label(node)}{suffix}"

    def _node_marker(self, node: ModNode) -> str:
        if node.missing_required or node.disabled_required:
            return "!"
        if not node.enabled:
            return "○"
        if node.has_dll:
            return "◆"
        if node.is_content_pack:
            return "◇"
        return "●"

    def _on_search_changed(self, _sender: int | str, app_data: str) -> None:
        self.search_text = app_data or ""
        self.update_layout()
        self.rebuild_module_list()

    def _on_status_filter_changed(self, _sender: int | str, app_data: str) -> None:
        self.status_filter = app_data or "全部"
        self.update_layout()
        self.rebuild_module_list()

    def _on_list_select(self, _sender: int | str, _app_data: bool, user_data: str) -> None:
        self.select_node(user_data)

    def select_node(self, uid: str | None) -> None:
        if not uid or not self.scan:
            return
        if not self.layout:
            self.update_layout()
        is_virtual = self._is_virtual_route_uid(uid)
        if uid not in self.scan.nodes and not is_virtual:
            return
        changed = uid != self.selected_uid
        self.selected_uid = uid
        if changed:
            self._center_graph_on_node(uid, animate=True)
        if is_virtual:
            self.show_virtual_smapi_details()
        else:
            self.show_node_details(self.scan.nodes[uid])
        self.rebuild_module_list()
        self._needs_redraw = True

    def clear_selection(self) -> None:
        if not self.selected_uid:
            return
        self.selected_uid = None
        self.rebuild_module_list()
        self.show_overview()
        self._needs_redraw = True

    def _center_graph_on_node(self, uid: str, animate: bool = False) -> None:
        if not self.layout or uid not in self.layout.rects:
            return
        rect = self.layout.rects[uid]
        viewport = self._canvas_viewport()
        width = max(1.0, viewport[2] - viewport[0])
        height = max(1.0, viewport[3] - viewport[1])
        scale = self.transform.scale
        target_x = width / 2 - rect.center_x * scale
        target_y = height / 2 - rect.center_y * scale
        if not animate:
            self._cancel_graph_animation()
            self.transform.offset_x = target_x
            self.transform.offset_y = target_y
            self._needs_redraw = True
            return
        self._graph_animation = {
            "start_time": time.monotonic(),
            "duration": 0.26,
            "start_x": self.transform.offset_x,
            "start_y": self.transform.offset_y,
            "target_x": target_x,
            "target_y": target_y,
        }
        self._needs_redraw = True

    def _tick_graph_animation(self) -> None:
        if not self._graph_animation:
            return
        elapsed = time.monotonic() - self._graph_animation["start_time"]
        duration = max(0.001, self._graph_animation["duration"])
        progress = min(1.0, elapsed / duration)
        eased = 1.0 - (1.0 - progress) ** 3
        self.transform.offset_x = _lerp(self._graph_animation["start_x"], self._graph_animation["target_x"], eased)
        self.transform.offset_y = _lerp(self._graph_animation["start_y"], self._graph_animation["target_y"], eased)
        if progress >= 1.0:
            self.transform.offset_x = self._graph_animation["target_x"]
            self.transform.offset_y = self._graph_animation["target_y"]
            self._graph_animation = None
        self._needs_redraw = True

    def _cancel_graph_animation(self) -> None:
        self._graph_animation = None

    def show_overview(self) -> None:
        if not self.scan:
            dpg.set_value("details_text", "未扫描。")
            return
        missing_required = sum(len(node.missing_required) for node in self.scan.nodes.values())
        missing_optional = sum(len(node.missing_optional) for node in self.scan.nodes.values())
        spacecore = [
            node.name
            for node in self.scan.nodes.values()
            for dep in node.dependencies
            if dep.unique_id == "spacechase0.SpaceCore"
        ]
        lines = [
            "扫描概览",
            "",
            f"游戏目录：{self.scan.game_path or '未知'}",
            f"Mods 目录：{self.scan.mods_path}",
            f"SMAPI：{self._smapi_status_text()}",
            f"组件数量：{len(self.scan.nodes)}",
            f"顶层模组组：{len(self.scan.top_dirs)}",
            f"缺失必需依赖：{missing_required}",
            f"缺失可选依赖：{missing_optional}",
            f"SpaceCore 引用：{len(spacecore)}",
        ]
        if self.scan.vortex:
            lines.extend(["", "Vortex", f"部署方式：{self.scan.vortex.deployment_method or '未知'}", f"记录文件数：{self.scan.vortex.file_count}"])
        dpg.set_value("details_text", "\n".join(lines))

    def _smapi_status_text(self) -> str:
        if not self.scan or not self.scan.smapi:
            return "未分析"
        if not self.scan.smapi.installed:
            return "未检测到"
        source = self.scan.smapi.executable_path or self.scan.smapi.config_path or self.scan.smapi.internal_path
        return f"已检测到（{source}）" if source else "已检测到"

    def show_virtual_smapi_details(self) -> None:
        if not self.scan or not self.layout or not self.layout.route:
            return
        source = None
        if self.scan.smapi:
            source = self.scan.smapi.executable_path or self.scan.smapi.config_path or self.scan.smapi.internal_path
        targets = [
            edge.target_uid
            for edge in self.layout.route.edges
            if edge.source_uid in self.layout.route.virtual_uids and edge.target_uid in self.scan.nodes
        ]
        target_names = [f"{self.scan.nodes[uid].name} ({uid})" for uid in targets]
        lines = [
            "SMAPI",
            "",
            "类型：虚拟路线起点",
            f"状态：{self._smapi_status_text()}",
            f"检测来源：{source or '未知'}",
            "",
            "连接到主干起点：",
            *(target_names or ["无"]),
            "",
            "说明：这是图上的路线入口，不是 Mods 目录中的真实模组节点。",
        ]
        dpg.set_value("details_text", "\n".join(lines))

    def show_node_details(self, node: ModNode) -> None:
        deps = [f"{'必需' if dep.required else '可选'}：{dep.unique_id}" for dep in node.dependencies]
        dependents = sorted(node.dependents)
        risks = node.missing_required + node.disabled_required
        lines = [
            node.name,
            "",
            f"UniqueID：{node.unique_id}",
            f"版本：{node.version or '未知'}",
            f"顶层模组组：{node.top_dir_key}",
            f"状态：{'启用' if node.enabled else '禁用'}",
            f"类型：{'DLL 模组' if node.has_dll else '内容/资源'}{'，内容包' if node.is_content_pack else ''}",
            f"Manifest：{node.manifest_path}",
            "",
            "依赖：",
            *(deps or ["无"]),
            "",
            "依赖它的组件：",
            *(dependents or ["无"]),
        ]
        if risks:
            lines.extend(["", "风险：", *risks])
        dpg.set_value("details_text", "\n".join(lines))

    def redraw_graph(self) -> None:
        dpg.delete_item("graph_canvas", children_only=True)
        self._needs_redraw = False
        if not self.scan or not self.layout:
            dpg.draw_text((self.sf(26), self.sf(26)), "尚未扫描游戏目录。", parent="graph_canvas", color=(142, 157, 176, 255), size=self.sf(18))
            return

        visible = set(self.layout.rects)
        highlight = route_highlight_info(self.scan, self.selected_uid)
        related = self._related_for_current_layout(highlight)
        viewport = self._canvas_viewport()
        visible_nodes = self._visible_node_uids(visible, viewport)
        self._draw_grid()
        if self.layout.route:
            self._draw_route_labels(viewport)
            self._draw_edges(visible, visible_nodes, related, viewport)
            for uid in sorted(visible_nodes, key=self._route_draw_sort_key):
                if uid in self.scan.nodes:
                    self._draw_node(self.scan.nodes[uid], related)
                elif uid in self.layout.route.virtual_uids:
                    self._draw_virtual_route_node(uid, related)
            return

        if self.layout.mode == "focus":
            self._draw_focus_column_labels(viewport)
        else:
            self._draw_layer_labels(visible_nodes, viewport)
        self._draw_edges(visible, visible_nodes, related, viewport)
        for uid in sorted(visible_nodes, key=lambda item: (self.layout.rects[item].x, self.layout.rects[item].y, self.scan.nodes[item].name.lower())):
            self._draw_node(self.scan.nodes[uid], related)
        if self.layout.mode == "focus":
            self._draw_focus_hint(viewport)

    def _related_for_current_layout(self, highlight: Any | None = None) -> set[str]:
        if self._is_virtual_route_uid(self.selected_uid):
            return self._virtual_route_related()
        if highlight is not None:
            related = {highlight.selected_uid} | set(highlight.upstream) | set(highlight.downstream)
            if self.layout and self.layout.route:
                upstream = set(highlight.upstream)
                for edge in self.layout.route.edges:
                    if edge.source_uid in self.layout.route.virtual_uids and edge.target_uid in upstream:
                        related.add(edge.source_uid)
            return related
        if self.layout and self.layout.focus:
            return set(self.layout.focus.visible_uids)
        return set()

    def _is_virtual_route_uid(self, uid: str | None) -> bool:
        return bool(self.layout and self.layout.route and uid in self.layout.route.virtual_uids)

    def _virtual_route_related(self) -> set[str]:
        if not self.scan or not self.layout or not self.layout.route or not self.selected_uid:
            return set()
        related = {self.selected_uid}
        stack = [
            edge.target_uid
            for edge in self.layout.route.edges
            if edge.source_uid == self.selected_uid and edge.target_uid in self.scan.nodes
        ]
        while stack:
            uid = stack.pop()
            if uid in related or uid not in self.scan.nodes:
                continue
            related.add(uid)
            stack.extend(self.scan.nodes[uid].dependents)
        return related

    def _draw_grid(self) -> None:
        if not self.layout:
            return
        step = 120 * self.transform.scale
        if step < 42:
            step = 42
        size = dpg.get_item_rect_size("graph_canvas")
        width, height = size[0], size[1]
        ox = self.transform.offset_x % step
        oy = self.transform.offset_y % step
        x = ox
        while x < width:
            dpg.draw_line((x, 0), (x, height), parent="graph_canvas", color=(31, 39, 49, 145), thickness=1)
            x += step
        y = oy
        while y < height:
            dpg.draw_line((0, y), (width, y), parent="graph_canvas", color=(31, 39, 49, 145), thickness=1)
            y += step

    def _draw_layer_labels(self, visible: set[str], viewport: tuple[float, float, float, float]) -> None:
        if not self.scan:
            return
        layers = sorted({self.scan.nodes[uid].layer for uid in visible})
        for layer in layers:
            x, y = self.transform.world_to_screen(60 + layer * 360, 28)
            if not _point_visible(x, y, viewport, margin=self.sf(80)):
                continue
            dpg.draw_text((x, y), f"第 {layer} 层", parent="graph_canvas", color=(142, 157, 176, 255), size=self._scaled_text_size(14, 12, 16))

    def _draw_route_labels(self, viewport: tuple[float, float, float, float]) -> None:
        if not self.layout or not self.layout.route:
            return
        route = self.layout.route
        label_specs = []
        if route.trunk_uids:
            rects = [self.layout.rects[uid] for uid in route.trunk_uids if uid in self.layout.rects]
            if rects:
                label_specs.append(("主干依赖", min(rect.center_x for rect in rects), min(rect.center_y for rect in rects) - 58))
        if route.orphan_uids:
            rects = [self.layout.rects[uid] for uid in route.orphan_uids if uid in self.layout.rects]
            if rects:
                label_specs.append(("独立模组", min(rect.center_x for rect in rects), min(rect.center_y for rect in rects) - 58))
        for label, world_x, world_y in label_specs:
            x, y = self.transform.world_to_screen(world_x, world_y)
            if _point_visible(x, y, viewport, margin=self.sf(120)):
                dpg.draw_text((x, y), label, parent="graph_canvas", color=(142, 157, 176, 220), size=self._scaled_text_size(14, 12, 17))

    def _draw_route_edges(self, visible_nodes: set[str], related: set[str], viewport: tuple[float, float, float, float]) -> None:
        if not self.layout or not self.layout.route:
            return
        for edge in self.layout.route.edges:
            source = self.layout.rects.get(edge.source_uid)
            target = self.layout.rects.get(edge.target_uid)
            if not source or not target:
                continue
            start = self.transform.world_to_screen(source.center_x, source.center_y)
            end = self.transform.world_to_screen(target.center_x, target.center_y)
            if (
                edge.source_uid not in visible_nodes
                and edge.target_uid not in visible_nodes
                and not _edge_visible(start[0], start[1], end[0], end[1], viewport, self.sf(120))
            ):
                continue
            highlighted = bool(self.selected_uid and edge.source_uid in related and edge.target_uid in related)
            opacity = self._route_edge_opacity(edge.source_uid, edge.target_uid, highlighted)
            color = _with_alpha(self._route_edge_color(edge.kind), opacity)
            thickness = self._route_edge_thickness(edge.kind, highlighted)
            start, end = self._route_arrow_points(start, end)
            if edge.kind == "optional" or not edge.required:
                self._draw_dashed_line(start, end, color=color, thickness=thickness)
            else:
                dpg.draw_line(start, end, parent="graph_canvas", color=color, thickness=thickness)
            self._draw_arrow_head(start, end, color=color, thickness=thickness)

    def _route_edge_color(self, kind: str) -> tuple[int, int, int, int]:
        if kind == "main":
            return (86, 166, 255, 235)
        if kind == "branch":
            return (91, 202, 136, 225)
        if kind == "optional":
            return (240, 185, 94, 230)
        return (78, 152, 170, 180)

    def _route_edge_thickness(self, kind: str, highlighted: bool) -> float:
        base = 2.4 if kind == "main" else 1.8
        if kind == "optional":
            base = 1.2
        elif kind == "secondary":
            base = 1.2
        if highlighted:
            base += 0.8
        return max(1.0, base * min(self.transform.scale, 1.25))

    def _route_edge_opacity(self, source_uid: str, target_uid: str, highlighted: bool) -> float:
        opacity = 1.0
        if self.selected_uid and not highlighted:
            opacity = min(opacity, 0.14)
        if self._route_match_active() and self.layout and self.layout.route:
            if source_uid not in self.layout.route.match_uids and target_uid not in self.layout.route.match_uids:
                opacity = min(opacity, 0.18)
        return opacity

    def _draw_focus_column_labels(self, viewport: tuple[float, float, float, float]) -> None:
        if not self.layout or not self.layout.focus:
            return
        info = self.layout.focus
        selected_rect = self.layout.rects.get(info.selected_uid)
        if not selected_rect:
            return
        columns = [
            ("前置依赖", len(info.upstream), set(info.upstream), selected_rect.x - 420),
            ("当前选中", 1, {info.selected_uid}, selected_rect.x),
            ("受影响组件", len(info.downstream), set(info.downstream), selected_rect.x + 420),
        ]
        for label, count, uids, fallback_x in columns:
            rects = [self.layout.rects[uid] for uid in uids if uid in self.layout.rects]
            world_x = min((rect.x for rect in rects), default=fallback_x)
            x, y = self.transform.world_to_screen(world_x, 48)
            if not _point_visible(x, y, viewport, margin=self.sf(160)):
                continue
            dpg.draw_text((x, y), label, parent="graph_canvas", color=(206, 216, 228, 255), size=self._scaled_text_size(15, 12, 17))
            dpg.draw_text((x, y + self.sf(22)), f"{count} 个组件", parent="graph_canvas", color=(127, 148, 173, 255), size=self._scaled_text_size(12, 10, 14))

    def _draw_focus_hint(self, viewport: tuple[float, float, float, float]) -> None:
        if not self.layout or not self.layout.focus:
            return
        info = self.layout.focus
        shown = len(info.visible_uids)
        label = _shorten(info.selected_uid, 38)
        message = f"聚焦：{label}，显示 {shown} 个，已隐藏 {info.hidden_count} 个无关组件，点击空白返回总览。"
        width = min(max(360.0, viewport[2] - self.sf(36)), self.sf(760))
        x1 = self.sf(18)
        y1 = max(self.sf(18), viewport[3] - self.sf(46))
        x2 = x1 + width
        y2 = y1 + self.sf(32)
        dpg.draw_rectangle((x1, y1), (x2, y2), parent="graph_canvas", fill=(18, 29, 41, 238), color=(51, 69, 91, 255), rounding=self.sf(16))
        dpg.draw_text((x1 + self.sf(16), y1 + self.sf(8)), message, parent="graph_canvas", color=(172, 189, 210, 255), size=self.sf(12))

    def _draw_route_hint(self, viewport: tuple[float, float, float, float], highlight: Any | None) -> None:
        return
        if not self.scan or not self.layout or not self.layout.route:
            return
        if self._is_virtual_route_uid(self.selected_uid):
            target_count = sum(1 for edge in self.layout.route.edges if edge.source_uid == self.selected_uid)
            message = f"选中：SMAPI；虚拟路线起点，连接 {target_count} 个主干起点。其他节点保留为背景。"
        elif highlight is not None:
            node = self.scan.nodes.get(highlight.selected_uid)
            label = self.layout.route.labels.get(highlight.selected_uid, highlight.selected_uid)
            upstream = len(highlight.upstream)
            downstream = len(highlight.downstream)
            status = "" if node and node.enabled else "，当前禁用"
            message = f"选中：{label}{status}；高亮 {upstream} 个前置依赖、{downstream} 个受影响组件。其他节点保留为背景。"
        elif self._route_match_active():
            total = len(self.scan.nodes)
            matched = len(self.layout.route.match_uids)
            message = f"搜索/筛选匹配 {matched} / {total} 个组件；非匹配节点已降权显示。"
        else:
            return

        width = min(max(420.0, viewport[2] - self.sf(70)), self.sf(940))
        x1 = self.sf(32)
        y1 = max(self.sf(18), viewport[3] - self.sf(58))
        x2 = x1 + width
        y2 = y1 + self.sf(40)
        dpg.draw_rectangle((x1, y1), (x2, y2), parent="graph_canvas", fill=(44, 30, 16, 238), color=(237, 190, 114, 235), rounding=self.sf(18), thickness=1)
        dpg.draw_text((x1 + self.sf(18), y1 + self.sf(11)), message, parent="graph_canvas", color=(255, 224, 166, 255), size=self.sf(13))

    def _draw_edges(self, visible: set[str], visible_nodes: set[str], related: set[str], viewport: tuple[float, float, float, float]) -> None:
        if not self.scan or not self.layout:
            return
        if self.layout.route:
            self._draw_route_edges(visible_nodes, related, viewport)
            return
        focus = self.layout.focus
        for node in self.scan.nodes.values():
            if node.unique_id not in visible:
                continue
            target = self.layout.rects[node.unique_id]
            target_x, target_y = self.transform.world_to_screen(target.x, target.center_y)
            for dep in node.dependencies:
                if dep.unique_id not in visible:
                    continue
                source = self.layout.rects[dep.unique_id]
                source_x, source_y = self.transform.world_to_screen(source.right, source.center_y)
                if node.unique_id not in visible_nodes and dep.unique_id not in visible_nodes and not _edge_visible(source_x, source_y, target_x, target_y, viewport, self.sf(120)):
                    continue
                if focus:
                    direct = node.unique_id == focus.selected_uid or dep.unique_id == focus.selected_uid
                    if node.unique_id == focus.selected_uid:
                        color = (86, 166, 255, 230)
                    elif dep.unique_id == focus.selected_uid:
                        color = (237, 190, 114, 235)
                    else:
                        color = (99, 121, 145, 140)
                    thickness = 3 if direct else (2 if dep.required else 1)
                else:
                    highlighted = node.unique_id in related and dep.unique_id in related
                    color = (237, 190, 114, 235) if highlighted else ((81, 101, 124, 135) if dep.required else (84, 92, 104, 105))
                    thickness = 3 if highlighted else (2 if dep.required else 1)
                if dep.required:
                    mid = max(70 * self.transform.scale, abs(target_x - source_x) * 0.42)
                    dpg.draw_bezier_cubic(
                        (source_x, source_y),
                        (source_x + mid, source_y),
                        (target_x - mid, target_y),
                        (target_x, target_y),
                        parent="graph_canvas",
                        color=color,
                        thickness=thickness,
                        segments=24,
                    )
                else:
                    self._draw_dashed_line((source_x, source_y), (target_x, target_y), color=color)
                self._draw_arrow(target_x, target_y, color)

    def _draw_dashed_line(self, start: tuple[float, float], end: tuple[float, float], color: tuple[int, int, int, int], thickness: float = 1.0) -> None:
        sx, sy = start
        ex, ey = end
        distance = math.hypot(ex - sx, ey - sy)
        if distance <= 0:
            return
        dash = max(10.0, 10.0 * min(self.transform.scale, 3.0))
        gap = max(7.0, 7.0 * min(self.transform.scale, 3.0))
        steps = int(distance // (dash + gap)) + 1
        if steps > 96:
            dpg.draw_line(start, end, parent="graph_canvas", color=color, thickness=thickness)
            return
        ux = (ex - sx) / distance
        uy = (ey - sy) / distance
        for i in range(steps):
            a = i * (dash + gap)
            b = min(a + dash, distance)
            if a >= distance:
                break
            dpg.draw_line((sx + ux * a, sy + uy * a), (sx + ux * b, sy + uy * b), parent="graph_canvas", color=color, thickness=thickness)

    def _draw_arrow(self, x: float, y: float, color: tuple[int, int, int, int]) -> None:
        size = max(5.0, min(10.0, 7.0 * self.transform.scale))
        dpg.draw_triangle((x, y), (x - size, y - size * 0.7), (x - size, y + size * 0.7), parent="graph_canvas", color=color, fill=color)

    def _route_arrow_points(self, start: tuple[float, float], end: tuple[float, float]) -> tuple[tuple[float, float], tuple[float, float]]:
        sx, sy = start
        ex, ey = end
        distance = math.hypot(ex - sx, ey - sy)
        if distance <= 1.0:
            return start, end
        ux = (ex - sx) / distance
        uy = (ey - sy) / distance
        station_radius = max(7.0, 13.0 * self.transform.scale)
        source_gap = min(station_radius + self.sf(3), distance * 0.35)
        target_gap = min(station_radius + self.sf(7), distance * 0.35)
        return (
            (sx + ux * source_gap, sy + uy * source_gap),
            (ex - ux * target_gap, ey - uy * target_gap),
        )

    def _draw_arrow_head(self, start: tuple[float, float], end: tuple[float, float], color: tuple[int, int, int, int], thickness: float = 1.0) -> None:
        sx, sy = start
        ex, ey = end
        distance = math.hypot(ex - sx, ey - sy)
        if distance <= 1.0:
            return
        ux = (ex - sx) / distance
        uy = (ey - sy) / distance
        arrow_length = max(self.sf(7), min(self.sf(14), self.sf(7.5) + thickness * 1.15))
        half_base = arrow_length * 0.24
        base_x = ex - ux * arrow_length
        base_y = ey - uy * arrow_length
        left = (base_x - uy * half_base, base_y + ux * half_base)
        right = (base_x + uy * half_base, base_y - ux * half_base)
        dpg.draw_triangle((ex, ey), left, right, parent="graph_canvas", color=color, fill=color)

    def _draw_route_node(self, node: ModNode, related: set[str]) -> None:
        if not self.layout or not self.layout.route:
            return
        rect = self.layout.rects[node.unique_id]
        cx, cy = self.transform.world_to_screen(rect.center_x, rect.center_y)
        selected = node.unique_id == self.selected_uid
        highlighted = node.unique_id in related
        opacity = self._route_node_opacity(node.unique_id, highlighted)
        radius = max(7.0, 13.0 * self.transform.scale)
        fill = (15, 21, 30, int(245 * opacity))
        outline = _with_alpha(self._route_node_color(node), opacity)
        label_color = _with_alpha((236, 244, 250, 255), opacity)
        if selected:
            dpg.draw_circle(
                (cx, cy),
                radius + self.sf(8),
                parent="graph_canvas",
                color=(237, 190, 114, 250),
                fill=(0, 0, 0, 0),
                thickness=max(2.0, 3.0 * self.transform.scale),
            )
            label_color = (255, 229, 162, 255)

        dpg.draw_circle(
            (cx, cy),
            radius,
            parent="graph_canvas",
            color=outline,
            fill=fill,
            thickness=max(2.0, 4.0 * self.transform.scale),
        )
        if node.missing_required or node.disabled_required:
            dpg.draw_circle(
                (cx, cy),
                radius + self.sf(2),
                parent="graph_canvas",
                color=_with_alpha((238, 105, 105, 255), opacity),
                fill=(0, 0, 0, 0),
                thickness=max(2.0, 3.0 * self.transform.scale),
            )

        text_size = self._scaled_text_size(14, 11, 18)
        label = self.layout.route.labels.get(node.unique_id, short_route_label(node))
        dpg.draw_text(
            (cx + radius + self.sf(7), cy - text_size / 2),
            label,
            parent="graph_canvas",
            color=label_color,
            size=text_size,
        )
        badges = self._badge_items(node)
        if badges and (selected or highlighted or opacity > 0.5):
            self._draw_badges(badges, cx + radius + self.sf(7), cy + text_size / 2 + self.sf(4), self._scaled_text_size(10, 9, 13))

    def _draw_virtual_route_node(self, uid: str, related: set[str]) -> None:
        if not self.layout or not self.layout.route:
            return
        rect = self.layout.rects.get(uid)
        if not rect:
            return
        cx, cy = self.transform.world_to_screen(rect.center_x, rect.center_y)
        selected = uid == self.selected_uid
        highlighted = uid in related
        opacity = self._route_node_opacity(uid, highlighted)
        radius = max(8.0, 15.0 * self.transform.scale)
        outline = _with_alpha((237, 190, 114, 245), opacity)
        fill = (23, 28, 36, int(238 * opacity))
        if selected:
            dpg.draw_circle(
                (cx, cy),
                radius + self.sf(8),
                parent="graph_canvas",
                color=(237, 190, 114, 250),
                fill=(0, 0, 0, 0),
                thickness=max(2.0, 3.0 * self.transform.scale),
            )
        dpg.draw_circle(
            (cx, cy),
            radius,
            parent="graph_canvas",
            color=outline,
            fill=fill,
            thickness=max(2.0, 4.0 * self.transform.scale),
        )
        text_size = self._scaled_text_size(14, 11, 18)
        label = self.layout.route.labels.get(uid, "SMAPI")
        dpg.draw_text(
            (cx + radius + self.sf(7), cy - text_size / 2),
            label,
            parent="graph_canvas",
            color=_with_alpha((255, 225, 166, 255), opacity),
            size=text_size,
        )

    def _route_node_color(self, node: ModNode) -> tuple[int, int, int, int]:
        if node.missing_required or node.disabled_required:
            return (238, 105, 105, 255)
        if not node.enabled:
            return (126, 135, 146, 235)
        if not self.layout or not self.layout.route:
            return (86, 166, 255, 240)
        role = self.layout.route.roles.get(node.unique_id, "branch")
        if role == "trunk":
            return (86, 166, 255, 245)
        if role == "optional":
            return (240, 185, 94, 245)
        if role == "orphan":
            return (151, 166, 184, 220)
        if node.is_content_pack:
            return (91, 202, 136, 245)
        if node.has_dll:
            return (93, 178, 255, 245)
        return (91, 202, 136, 235)

    def _route_node_opacity(self, uid: str, highlighted: bool) -> float:
        opacity = 1.0
        if self.selected_uid and not highlighted:
            opacity = min(opacity, 0.22)
        if self._route_match_active() and self.layout and self.layout.route and uid not in self.layout.route.match_uids:
            opacity = min(opacity, 0.24)
        return opacity

    def _route_match_active(self) -> bool:
        return bool(self.search_text.strip() or self.status_filter != "全部")

    def _route_draw_sort_key(self, uid: str) -> tuple[float, float, str]:
        assert self.layout is not None
        rect = self.layout.rects[uid]
        if self.layout.route:
            label = self.layout.route.labels.get(uid, uid).lower()
        else:
            label = self.scan.nodes[uid].name.lower() if self.scan and uid in self.scan.nodes else uid.lower()
        return (rect.x, rect.y, label)

    def _draw_node(self, node: ModNode, related: set[str]) -> None:
        if not self.layout:
            return
        if self.layout.route:
            self._draw_route_node(node, related)
            return
        rect = self.layout.rects[node.unique_id]
        x1, y1 = self.transform.world_to_screen(rect.x, rect.y)
        x2, y2 = self.transform.world_to_screen(rect.right, rect.bottom)
        selected = node.unique_id == self.selected_uid
        is_related = node.unique_id in related
        fill = (31, 40, 52, 245)
        border = (77, 94, 116, 235)
        if not node.enabled:
            fill = (43, 47, 54, 225)
        elif node.missing_required or node.disabled_required:
            fill = (86, 48, 57, 245)
            border = (218, 89, 89, 255)
        elif node.is_content_pack:
            fill = (25, 63, 47, 245)
        elif node.has_dll:
            fill = (24, 50, 75, 245)
        if selected:
            border = (237, 190, 114, 255)
        elif is_related:
            border = (96, 158, 218, 245)

        rounding = max(4.0, 8.0 * self.transform.scale)
        if selected:
            dpg.draw_rectangle(
                (x1 + self.sf(4), y1 + self.sf(6)),
                (x2 + self.sf(4), y2 + self.sf(6)),
                parent="graph_canvas",
                fill=(5, 9, 15, 88),
                color=(5, 9, 15, 0),
                rounding=rounding,
            )
        dpg.draw_rectangle((x1, y1), (x2, y2), parent="graph_canvas", fill=fill, color=border, rounding=rounding, thickness=3 if selected else 2)
        accent = self._accent_color(node)
        dpg.draw_rectangle((x1, y1), (x1 + 6 * self.transform.scale, y2), parent="graph_canvas", fill=accent, color=accent, rounding=max(3.0, 4.0 * self.transform.scale))

        text_scale = self._scaled_text_size(15, 12, 22)
        small_scale = self._scaled_text_size(12, 10, 17)
        uid = _shorten(node.unique_id, 42)
        dpg.draw_text((x1 + 16 * self.transform.scale, y1 + 18 * self.transform.scale), uid, parent="graph_canvas", color=(238, 244, 250, 255), size=text_scale)
        self._draw_badges(self._badge_items(node), x1 + 16 * self.transform.scale, y2 - 27 * self.transform.scale, small_scale)

    def _draw_badges(self, badges: list[str], x: float, y: float, text_size: float) -> None:
        cursor = x
        for badge in badges:
            width = max(self.sf(38), self.sf(12 + len(badge) * 7))
            height = max(self.sf(18), text_size + self.sf(6))
            dpg.draw_rectangle((cursor, y), (cursor + width, y + height), parent="graph_canvas", fill=(0, 0, 0, 88), color=(0, 0, 0, 0), rounding=height / 2)
            dpg.draw_text((cursor + self.sf(8), y + self.sf(3)), badge, parent="graph_canvas", color=(248, 222, 135, 255), size=text_size)
            cursor += width + self.sf(6)

    def _accent_color(self, node: ModNode) -> tuple[int, int, int, int]:
        if node.missing_required or node.disabled_required:
            return (225, 80, 80, 255)
        if not node.enabled:
            return (122, 129, 139, 255)
        if node.has_dll:
            return (74, 144, 226, 255)
        if node.is_content_pack:
            return (84, 178, 121, 255)
        return (237, 190, 114, 255)

    def _badges(self, node: ModNode) -> str:
        return "  ".join(self._badge_items(node))

    def _badge_items(self, node: ModNode) -> list[str]:
        badges = []
        if not node.enabled:
            badges.append("禁用")
        if node.missing_required or node.disabled_required:
            badges.append("风险")
        return badges

    def _canvas_viewport(self) -> tuple[float, float, float, float]:
        if not dpg.does_item_exist("graph_canvas"):
            width, height = self._last_canvas_size
        else:
            width, height = dpg.get_item_rect_size("graph_canvas")
        return 0.0, 0.0, float(max(1, width)), float(max(1, height))

    def _visible_node_uids(self, candidates: set[str], viewport: tuple[float, float, float, float]) -> set[str]:
        if not self.layout:
            return set()
        margin = self.sf(120)
        result = set()
        for uid in candidates:
            rect = self.layout.rects.get(uid)
            if not rect:
                continue
            x1, y1 = self.transform.world_to_screen(rect.x, rect.y)
            x2, y2 = self.transform.world_to_screen(rect.right, rect.bottom)
            if _rect_visible(x1, y1, x2, y2, viewport, margin):
                result.add(uid)
        return result

    def _scaled_text_size(self, base: float, minimum: float, maximum: float) -> float:
        return min(self.sf(maximum), max(self.sf(minimum), base * self.transform.scale))

    def _sync_top_bar_width(self) -> None:
        if not dpg.does_item_exist("main_window") or not dpg.does_item_exist("mods_path_input"):
            return
        main_size = dpg.get_item_rect_size("main_window")
        if not main_size or main_size[0] <= 0:
            return

        label_width = _item_width("mods_path_label", self.s(78))
        button_width = self.s(72)
        window_padding = self.s(10) * 2
        item_spacing = self.s(8) * 3
        slack = self.s(10)
        reserved_width = label_width + button_width * 2 + window_padding + item_spacing + slack
        width = max(self.s(260), int(main_size[0] - reserved_width))
        if width != self._last_top_path_width:
            self._last_top_path_width = width
            dpg.configure_item("mods_path_input", width=width)

    def _sync_canvas_size(self) -> None:
        if not dpg.does_item_exist("graph_canvas_host"):
            return
        size = dpg.get_item_rect_size("graph_canvas_host")
        width = max(320, int(size[0] - 4))
        height = max(320, int(size[1] - 4))
        if (width, height) != self._last_canvas_size:
            self._last_canvas_size = (width, height)
            dpg.configure_item("graph_canvas", width=width, height=height)
            self._needs_redraw = True

    def _graph_hovered(self) -> bool:
        return dpg.does_item_exist("graph_canvas") and dpg.is_item_hovered("graph_canvas")

    def _mouse_local(self) -> tuple[float, float]:
        mouse = dpg.get_mouse_pos(local=False)
        origin = dpg.get_item_rect_min("graph_canvas")
        return mouse[0] - origin[0], mouse[1] - origin[1]

    def _on_mouse_wheel(self, _sender: int | str, app_data: float) -> None:
        if not self._graph_hovered() or not self.layout:
            return
        self._cancel_graph_animation()
        mx, my = self._mouse_local()
        world_x, world_y = self.transform.screen_to_world(mx, my)
        factor = 1.12 if app_data > 0 else 0.89
        new_scale = min(self.graph_max_scale, max(self.graph_min_scale, self.transform.scale * factor))
        self.transform.scale = new_scale
        self.transform.offset_x = mx - world_x * new_scale
        self.transform.offset_y = my - world_y * new_scale
        self._needs_redraw = True

    def _on_mouse_drag(self, _sender: int | str, _app_data: list[float]) -> None:
        mouse = _mouse_screen()
        if not self._panning_graph:
            if not self._graph_hovered():
                return
            self._cancel_graph_animation()
            self._panning_graph = True
            self._last_pan_mouse_pos = mouse
            return

        if self._last_pan_mouse_pos is None:
            self._last_pan_mouse_pos = mouse
            return

        dx = mouse[0] - self._last_pan_mouse_pos[0]
        dy = mouse[1] - self._last_pan_mouse_pos[1]
        self._last_pan_mouse_pos = mouse
        self.transform.offset_x += dx
        self.transform.offset_y += dy
        self._needs_redraw = True

    def _on_mouse_release(self, _sender: int | str, _app_data: Any) -> None:
        self._panning_graph = False
        self._last_pan_mouse_pos = None

    def _on_mouse_click(self, _sender: int | str, _app_data: Any) -> None:
        if not self._graph_hovered() or not self.layout:
            return
        uid = self.layout.hit_test(*self._mouse_local(), self.transform)
        if uid:
            self.select_node(uid)
        elif self.selected_uid:
            self.clear_selection()

    def reset_graph_view(self) -> None:
        self._cancel_graph_animation()
        self.transform = self._new_transform()
        self._needs_redraw = True

    def preview_disable_selected(self) -> None:
        node = self._selected_node()
        if node and self.planner:
            self.preview_plan(self.planner.disable_top(node.top_dir_key))

    def preview_enable_selected(self) -> None:
        node = self._selected_node()
        if node and self.planner:
            self.preview_plan(self.planner.enable_top(node.top_dir_key))

    def _selected_node(self) -> ModNode | None:
        if not self.scan or not self.selected_uid:
            self.show_message("未选择", "请先选择一个模组组件。")
            return None
        return self.scan.nodes.get(self.selected_uid)

    def preview_plan(self, plan: ActionPlan, snapshot_reason: str | None = None) -> None:
        self.pending_plan = plan
        self.pending_snapshot_reason = snapshot_reason or plan.title
        dpg.set_value("plan_title", plan.title)
        dpg.set_value("plan_body", "\n".join(plan.summary_lines()))
        dpg.configure_item("plan_confirm_button", enabled=not plan.blocked)
        dpg.show_item("plan_dialog")

    def apply_pending_plan(self) -> None:
        if not self.pending_plan or not self.scan:
            return
        try:
            self.store.save_snapshot(self.scan, self.pending_snapshot_reason or self.pending_plan.title)
            apply_action_plan(self.pending_plan)
            dpg.hide_item("plan_dialog")
            self.scan_current_path()
            self.show_message("完成", "操作已应用。")
        except Exception as exc:  # noqa: BLE001
            self.show_message("应用失败", str(exc))

    def refresh_profiles(self) -> None:
        if dpg.does_item_exist("profile_combo"):
            names = sorted(self.store.data.profiles)
            dpg.configure_item("profile_combo", items=names)
            if names and not dpg.get_value("profile_combo"):
                dpg.set_value("profile_combo", names[0])

    def save_profile(self) -> None:
        if not self.scan:
            self.show_message("未扫描", "请先扫描游戏目录。")
            return
        name = (dpg.get_value("profile_name_input") or "").strip()
        if not name:
            self.show_message("名称为空", "请先输入配置组名称。")
            return
        profile = Profile.from_scan(name=name, scan=self.scan)
        self.store.save_profile(profile)
        self.refresh_profiles()
        dpg.set_value("profile_combo", profile.name)
        dpg.set_value("profile_name_input", "")
        self.show_message("已保存", f"配置组已保存：{profile.name}")

    def preview_apply_profile(self) -> None:
        if not self.scan or not self.planner:
            self.show_message("未扫描", "请先扫描游戏目录。")
            return
        name = dpg.get_value("profile_combo")
        profile = self.store.data.profiles.get(name)
        if not profile:
            self.show_message("未选择", "请选择一个配置组。")
            return
        plan = self.planner.apply_profile(profile)
        if Path(profile.mods_path) != self.scan.mods_path:
            plan.warnings.append("该配置组来自另一个 Mods 目录，请确认后再应用。")
        self.preview_plan(plan, snapshot_reason=f"应用配置组前：{profile.name}")

    def set_status(self, text: str) -> None:
        dpg.set_value("status_text", text)

    def show_message(self, title: str, body: str) -> None:
        dpg.set_value("message_title", title)
        dpg.set_value("message_body", body)
        dpg.show_item("message_dialog")


def _shorten(text: str, width: int) -> str:
    return textwrap.shorten(" ".join(text.split()), width=width, placeholder="...")


def _compact_text_list(values: tuple[str, ...], limit: int = 4, width: int = 26) -> str:
    shown = [_shorten(value, width) for value in values[:limit]]
    if len(values) > limit:
        shown.append(f"等 {len(values)} 个")
    return "、".join(shown)


def _item_width(item: str, fallback: int) -> int:
    if not dpg.does_item_exist(item):
        return fallback
    size = dpg.get_item_rect_size(item)
    if not size or size[0] <= 0:
        return fallback
    return int(size[0])


def _point_visible(x: float, y: float, viewport: tuple[float, float, float, float], margin: float = 0.0) -> bool:
    left, top, right, bottom = viewport
    return left - margin <= x <= right + margin and top - margin <= y <= bottom + margin


def _rect_visible(x1: float, y1: float, x2: float, y2: float, viewport: tuple[float, float, float, float], margin: float = 0.0) -> bool:
    left, top, right, bottom = viewport
    rect_left = min(x1, x2)
    rect_top = min(y1, y2)
    rect_right = max(x1, x2)
    rect_bottom = max(y1, y2)
    return rect_right >= left - margin and rect_left <= right + margin and rect_bottom >= top - margin and rect_top <= bottom + margin


def _edge_visible(sx: float, sy: float, ex: float, ey: float, viewport: tuple[float, float, float, float], margin: float = 0.0) -> bool:
    return _rect_visible(sx, sy, ex, ey, viewport, margin)


def _with_alpha(color: tuple[int, int, int, int], opacity: float) -> tuple[int, int, int, int]:
    r, g, b, a = color
    return (r, g, b, max(0, min(255, int(a * opacity))))


def _lerp(start: float, end: float, amount: float) -> float:
    return start + (end - start) * amount


def _mouse_screen() -> tuple[float, float]:
    mouse = dpg.get_mouse_pos(local=False)
    return float(mouse[0]), float(mouse[1])


def run_dpg_app(initial_game_path: Path | None = None, initial_mods_path: Path | None = None) -> None:
    DearPyGuiApp(initial_game_path=initial_game_path, initial_mods_path=initial_mods_path).run()


def _legacy_game_path(mods_path: Path | None) -> Path | None:
    if mods_path is None:
        return None
    return mods_path.parent if mods_path.name.lower() == "mods" else mods_path
