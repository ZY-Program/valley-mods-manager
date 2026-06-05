from __future__ import annotations

import math
import os
import textwrap
from pathlib import Path
from typing import Any

import dearpygui.dearpygui as dpg

from .actions import ActionPlan, ActionPlanner, apply_action_plan
from .dpi import get_system_dpi_scale
from .graph_layout import GraphLayout, ViewTransform, build_graph_layout, matching_nodes, related_nodes
from .models import ModNode, ScanResult
from .native_dialogs import choose_directory
from .scanner import discover_default_mods_path, scan_mods
from .state import Profile, StateStore
from .window_theme import apply_windows_dark_titlebar


STATUS_FILTERS = ["全部", "启用", "禁用", "风险", "DLL", "内容包"]
MIN_SCALE = 0.45
MAX_SCALE = 2.4


class DearPyGuiApp:
    def __init__(self, initial_mods_path: Path | None = None):
        self.store = StateStore()
        default_path = initial_mods_path or self._initial_mods_path()
        self.mods_path = str(default_path) if default_path else ""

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
        self._last_canvas_size = (0, 0)
        self._last_top_path_width = 0
        self._panning_graph = False
        self._last_pan_mouse_pos: tuple[float, float] | None = None
        self._needs_redraw = True
        self._titlebar_themed = False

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
        if self.mods_path:
            dpg.set_value("mods_path_input", self.mods_path)
            self.scan_current_path()

        while dpg.is_dearpygui_running():
            if not self._titlebar_themed:
                self._titlebar_themed = apply_windows_dark_titlebar("Valley Mods Manager")
            self._sync_top_bar_width()
            self._sync_canvas_size()
            if self._needs_redraw:
                self.redraw_graph()
            dpg.render_dearpygui_frame()
        dpg.destroy_context()

    def _initial_mods_path(self) -> Path | None:
        if self.store.data.last_mods_path:
            stored = Path(self.store.data.last_mods_path)
            if stored.exists():
                return stored
        return discover_default_mods_path()

    def s(self, value: float) -> int:
        return max(1, int(round(value * self.ui_scale)))

    def sf(self, value: float) -> float:
        return value * self.ui_scale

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
                        font = dpg.add_font(str(candidate), self.s(17))
                        dpg.bind_font(font)
                        return
                    except Exception:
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
        dpg.bind_theme("dark_tool_theme")

    def _build_ui(self) -> None:
        with dpg.window(tag="main_window", no_title_bar=True, no_resize=True, no_move=True, no_scrollbar=True, no_scroll_with_mouse=True):
            with dpg.group(horizontal=True):
                dpg.add_text("Mods 目录", tag="mods_path_label")
                dpg.add_input_text(tag="mods_path_input", default_value=self.mods_path, width=self.s(520), callback=self._on_path_edited)
                dpg.add_button(label="浏览", tag="browse_button", width=self.s(72), callback=self.browse_mods_path)
                dpg.add_button(label="扫描", tag="scan_button", width=self.s(72), callback=self.scan_current_path)
            dpg.add_separator()
            dpg.add_text("请选择 Mods 目录并扫描。", tag="status_text", color=(164, 178, 196, 255))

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
            dpg.add_text("模组组件", color=(237, 190, 114, 255))
            dpg.add_input_text(tag="search_input", hint="搜索名称 / UniqueID / 顶层目录", callback=self._on_search_changed)
            dpg.add_combo(STATUS_FILTERS, tag="status_filter", default_value="全部", callback=self._on_status_filter_changed)
            dpg.add_text("0 个组件", tag="left_count_text", color=(142, 157, 176, 255))
            dpg.add_separator()
            with dpg.child_window(tag="module_list", height=-1, border=False):
                dpg.add_text("尚未扫描。", color=(142, 157, 176, 255))

    def _build_graph_panel(self) -> None:
        with dpg.child_window(tag="graph_panel", height=-1, border=True):
            with dpg.group(horizontal=True):
                dpg.add_text("依赖图", color=(237, 190, 114, 255))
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
        self.mods_path = app_data

    def _on_directory_selected(self, _sender: int | str, app_data: dict[str, Any]) -> None:
        path = app_data.get("file_path_name") or app_data.get("current_path")
        if path:
            self.mods_path = str(path)
            dpg.set_value("mods_path_input", self.mods_path)
            self.scan_current_path()

    def browse_mods_path(self) -> None:
        selected = choose_directory("选择 Stardew Valley Mods 目录", self.mods_path)
        if selected:
            self.mods_path = str(selected)
            dpg.set_value("mods_path_input", self.mods_path)
            self.scan_current_path()
        elif os.name != "nt":
            dpg.show_item("mods_dialog")

    def scan_current_path(self) -> None:
        path = Path(dpg.get_value("mods_path_input") or self.mods_path)
        if not path.exists() or not path.is_dir():
            self.show_message("路径无效", "请选择有效的 Stardew Valley Mods 目录。")
            return
        try:
            self.scan = scan_mods(path)
            self.planner = ActionPlanner(self.scan)
            self.selected_uid = None
            self.transform = self._new_transform()
            self.store.set_last_mods_path(path)
            self.update_layout()
            self.rebuild_module_list()
            self.show_overview()
            self.refresh_profiles()
            self.set_status(f"已扫描 {len(self.scan.nodes)} 个组件，{len(self.scan.top_dirs)} 个顶层模组组。")
        except Exception as exc:  # noqa: BLE001
            self.show_message("扫描失败", str(exc))

    def update_layout(self) -> None:
        if not self.scan:
            self.layout = None
            return
        visible = matching_nodes(self.scan, self.search_text, self.status_filter)
        if self.selected_uid and self.selected_uid not in visible:
            self.selected_uid = None
        self.layout = build_graph_layout(self.scan, visible)
        self._needs_redraw = True

    def rebuild_module_list(self) -> None:
        dpg.delete_item("module_list", children_only=True)
        if not self.scan:
            dpg.add_text("尚未扫描。", parent="module_list", color=(142, 157, 176, 255))
            dpg.set_value("left_count_text", "0 个组件")
            return
        visible = matching_nodes(self.scan, self.search_text, self.status_filter)
        dpg.set_value("left_count_text", f"{len(visible)} / {len(self.scan.nodes)} 个组件")
        if not visible:
            dpg.add_text("没有匹配的组件。", parent="module_list", color=(142, 157, 176, 255))
            return

        for top_key in sorted(self.scan.top_dirs, key=str.lower):
            nodes = [node for node in self.scan.nodes_for_top(top_key) if node.unique_id in visible]
            if not nodes:
                continue
            state = self.scan.top_dirs[top_key]
            title = f"{'●' if state.enabled else '○'} {top_key} ({len(nodes)})"
            with dpg.tree_node(label=title, parent="module_list", default_open=True):
                for node in nodes:
                    marker = self._node_marker(node)
                    label = f"{marker} {node.name}"
                    dpg.add_selectable(
                        label=label,
                        user_data=node.unique_id,
                        callback=self._on_list_select,
                        default_value=node.unique_id == self.selected_uid,
                        span_columns=True,
                    )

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
        if not uid or not self.scan or uid not in self.scan.nodes:
            return
        self.selected_uid = uid
        self.show_node_details(self.scan.nodes[uid])
        self.rebuild_module_list()
        self._needs_redraw = True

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
            f"Mods 目录：{self.scan.mods_path}",
            f"组件数量：{len(self.scan.nodes)}",
            f"顶层模组组：{len(self.scan.top_dirs)}",
            f"缺失必需依赖：{missing_required}",
            f"缺失可选依赖：{missing_optional}",
            f"SpaceCore 引用：{len(spacecore)}",
        ]
        if self.scan.vortex:
            lines.extend(["", "Vortex", f"部署方式：{self.scan.vortex.deployment_method or '未知'}", f"记录文件数：{self.scan.vortex.file_count}"])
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
            dpg.draw_text((self.sf(26), self.sf(26)), "尚未扫描 Mods 目录。", parent="graph_canvas", color=(142, 157, 176, 255), size=self.sf(18))
            return

        visible = set(self.layout.rects)
        related = related_nodes(self.scan, self.selected_uid)
        viewport = self._canvas_viewport()
        visible_nodes = self._visible_node_uids(visible, viewport)
        self._draw_grid()
        self._draw_layer_labels(visible_nodes, viewport)
        self._draw_edges(visible, visible_nodes, related, viewport)
        for uid in sorted(visible_nodes, key=lambda item: (self.scan.nodes[item].layer, self.scan.nodes[item].top_dir_key.lower(), self.scan.nodes[item].name.lower())):
            self._draw_node(self.scan.nodes[uid], related)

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
            dpg.draw_line((x, 0), (x, height), parent="graph_canvas", color=(34, 40, 50, 255), thickness=1)
            x += step
        y = oy
        while y < height:
            dpg.draw_line((0, y), (width, y), parent="graph_canvas", color=(34, 40, 50, 255), thickness=1)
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

    def _draw_edges(self, visible: set[str], visible_nodes: set[str], related: set[str], viewport: tuple[float, float, float, float]) -> None:
        if not self.scan or not self.layout:
            return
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
                highlighted = node.unique_id in related and dep.unique_id in related
                color = (237, 190, 114, 235) if highlighted else ((90, 112, 135, 170) if dep.required else (96, 104, 112, 120))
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

    def _draw_dashed_line(self, start: tuple[float, float], end: tuple[float, float], color: tuple[int, int, int, int]) -> None:
        sx, sy = start
        ex, ey = end
        distance = math.hypot(ex - sx, ey - sy)
        if distance <= 0:
            return
        dash = max(10.0, 10.0 * min(self.transform.scale, 3.0))
        gap = max(7.0, 7.0 * min(self.transform.scale, 3.0))
        steps = int(distance // (dash + gap)) + 1
        if steps > 96:
            dpg.draw_line(start, end, parent="graph_canvas", color=color, thickness=1)
            return
        ux = (ex - sx) / distance
        uy = (ey - sy) / distance
        for i in range(steps):
            a = i * (dash + gap)
            b = min(a + dash, distance)
            if a >= distance:
                break
            dpg.draw_line((sx + ux * a, sy + uy * a), (sx + ux * b, sy + uy * b), parent="graph_canvas", color=color, thickness=1)

    def _draw_arrow(self, x: float, y: float, color: tuple[int, int, int, int]) -> None:
        size = 7
        dpg.draw_triangle((x, y), (x - size, y - size * 0.7), (x - size, y + size * 0.7), parent="graph_canvas", color=color, fill=color)

    def _draw_node(self, node: ModNode, related: set[str]) -> None:
        if not self.layout:
            return
        rect = self.layout.rects[node.unique_id]
        x1, y1 = self.transform.world_to_screen(rect.x, rect.y)
        x2, y2 = self.transform.world_to_screen(rect.right, rect.bottom)
        selected = node.unique_id == self.selected_uid
        is_related = node.unique_id in related
        fill = (35, 43, 54, 245)
        border = (88, 105, 126, 255)
        if not node.enabled:
            fill = (50, 54, 61, 235)
        elif node.missing_required or node.disabled_required:
            fill = (74, 42, 46, 245)
            border = (218, 89, 89, 255)
        elif node.is_content_pack:
            fill = (33, 60, 48, 245)
        elif node.has_dll:
            fill = (34, 55, 78, 245)
        if selected:
            border = (237, 190, 114, 255)
        elif is_related:
            border = (98, 157, 214, 255)

        dpg.draw_rectangle((x1, y1), (x2, y2), parent="graph_canvas", fill=fill, color=border, rounding=10 * self.transform.scale, thickness=3 if selected else 2)
        accent = self._accent_color(node)
        dpg.draw_rectangle((x1, y1), (x1 + 7 * self.transform.scale, y2), parent="graph_canvas", fill=accent, color=accent, rounding=4 * self.transform.scale)

        text_scale = self._scaled_text_size(15, 12, 22)
        small_scale = self._scaled_text_size(12, 10, 17)
        uid = _shorten(node.unique_id, 42)
        badges = self._badges(node)
        dpg.draw_text((x1 + 16 * self.transform.scale, y1 + 18 * self.transform.scale), uid, parent="graph_canvas", color=(239, 244, 250, 255), size=text_scale)
        if badges:
            dpg.draw_text((x1 + 16 * self.transform.scale, y2 - 24 * self.transform.scale), badges, parent="graph_canvas", color=(237, 190, 114, 255), size=small_scale)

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
        badges = []
        if not node.enabled:
            badges.append("禁用")
        if node.has_dll:
            badges.append("DLL")
        if node.is_content_pack:
            badges.append("Content Pack")
        if node.missing_required or node.disabled_required:
            badges.append("风险")
        return "  ".join(badges)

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

    def reset_graph_view(self) -> None:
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
            self.show_message("未扫描", "请先扫描 Mods 目录。")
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
            self.show_message("未扫描", "请先扫描 Mods 目录。")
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


def _mouse_screen() -> tuple[float, float]:
    mouse = dpg.get_mouse_pos(local=False)
    return float(mouse[0]), float(mouse[1])


def run_dpg_app(initial_mods_path: Path | None = None) -> None:
    DearPyGuiApp(initial_mods_path=initial_mods_path).run()
