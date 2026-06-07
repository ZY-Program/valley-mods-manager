from __future__ import annotations

import textwrap
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from .actions import ActionPlan, ActionPlanner, apply_action_plan
from .models import ModNode, ScanResult
from .scanner import discover_default_game_path, scan_game
from .state import Profile, StateStore


NODE_WIDTH = 230
NODE_HEIGHT = 62
LAYER_GAP = 290
ROW_GAP = 92
LEFT_PAD = 50
TOP_PAD = 50


class ValleyModsManagerApp(tk.Tk):
    def __init__(self, initial_game_path: Path | None = None, initial_mods_path: Path | None = None):
        super().__init__()
        self.title("Valley Mods Manager")
        self.geometry("1320x820")
        self.minsize(1080, 680)

        self.store = StateStore()
        default_path = initial_game_path or _legacy_game_path(initial_mods_path) or self._initial_game_path()
        self.mods_path_var = tk.StringVar(value=str(default_path) if default_path else "")
        self.profile_var = tk.StringVar()
        self.status_var = tk.StringVar(value="请选择 Stardew Valley 游戏根目录并扫描。")

        self.scan: ScanResult | None = None
        self.planner: ActionPlanner | None = None
        self.selected_uid: str | None = None
        self.node_positions: dict[str, tuple[int, int, int, int]] = {}
        self._syncing_tree_selection = False

        self._build_ui()
        self._refresh_profiles()
        if default_path and default_path.exists():
            self.scan_current_path()

    def _initial_game_path(self) -> Path | None:
        if self.store.data.last_game_path:
            stored = Path(self.store.data.last_game_path)
            if stored.exists():
                return stored
        return discover_default_game_path()

    def _build_ui(self) -> None:
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        top = ttk.Frame(self, padding=(10, 8))
        top.grid(row=0, column=0, sticky="ew")
        top.columnconfigure(1, weight=1)
        ttk.Label(top, text="游戏目录").grid(row=0, column=0, sticky="w", padx=(0, 6))
        ttk.Entry(top, textvariable=self.mods_path_var).grid(row=0, column=1, sticky="ew", padx=(0, 6))
        ttk.Button(top, text="浏览", command=self.choose_mods_path).grid(row=0, column=2, padx=(0, 6))
        ttk.Button(top, text="扫描", command=self.scan_current_path).grid(row=0, column=3)

        main = ttk.PanedWindow(self, orient=tk.HORIZONTAL)
        main.grid(row=1, column=0, sticky="nsew")

        left = ttk.Frame(main, padding=8)
        left.columnconfigure(0, weight=1)
        left.rowconfigure(1, weight=1)
        ttk.Label(left, text="模组组 / 组件").grid(row=0, column=0, sticky="w")
        self.tree = ttk.Treeview(left, columns=("status", "layer"), show="tree headings", selectmode="browse")
        self.tree.heading("#0", text="名称")
        self.tree.heading("status", text="状态")
        self.tree.heading("layer", text="层")
        self.tree.column("#0", width=250)
        self.tree.column("status", width=70, anchor="center")
        self.tree.column("layer", width=42, anchor="center")
        self.tree.grid(row=1, column=0, sticky="nsew")
        self.tree.bind("<<TreeviewSelect>>", self.on_tree_select)
        main.add(left, weight=0)

        center = ttk.Frame(main, padding=(0, 8))
        center.columnconfigure(0, weight=1)
        center.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(center, background="#f7f8fa", highlightthickness=0)
        xscroll = ttk.Scrollbar(center, orient=tk.HORIZONTAL, command=self.canvas.xview)
        yscroll = ttk.Scrollbar(center, orient=tk.VERTICAL, command=self.canvas.yview)
        self.canvas.configure(xscrollcommand=xscroll.set, yscrollcommand=yscroll.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        yscroll.grid(row=0, column=1, sticky="ns")
        xscroll.grid(row=1, column=0, sticky="ew")
        main.add(center, weight=1)

        right = ttk.Frame(main, padding=8)
        right.columnconfigure(0, weight=1)
        right.rowconfigure(1, weight=1)
        ttk.Label(right, text="详情").grid(row=0, column=0, sticky="w")
        self.details = tk.Text(right, width=38, height=20, wrap="word", state="disabled")
        self.details.grid(row=1, column=0, sticky="nsew", pady=(4, 8))
        actions = ttk.Frame(right)
        actions.grid(row=2, column=0, sticky="ew")
        actions.columnconfigure((0, 1), weight=1)
        ttk.Button(actions, text="预览关闭", command=self.preview_disable_selected).grid(row=0, column=0, sticky="ew", padx=(0, 4))
        ttk.Button(actions, text="预览启用", command=self.preview_enable_selected).grid(row=0, column=1, sticky="ew", padx=(4, 0))

        profile_box = ttk.LabelFrame(right, text="配置组", padding=8)
        profile_box.grid(row=3, column=0, sticky="ew", pady=(10, 0))
        profile_box.columnconfigure(0, weight=1)
        self.profile_combo = ttk.Combobox(profile_box, textvariable=self.profile_var, state="readonly")
        self.profile_combo.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 6))
        ttk.Button(profile_box, text="保存当前配置组", command=self.save_profile).grid(row=1, column=0, sticky="ew", padx=(0, 4))
        ttk.Button(profile_box, text="预览应用", command=self.preview_apply_profile).grid(row=1, column=1, sticky="ew", padx=(4, 0))
        main.add(right, weight=0)

        status = ttk.Label(self, textvariable=self.status_var, anchor="w", padding=(10, 6))
        status.grid(row=2, column=0, sticky="ew")

    def choose_mods_path(self) -> None:
        initial = self.mods_path_var.get() or str(Path.home())
        selected = filedialog.askdirectory(title="选择 Stardew Valley 游戏根目录", initialdir=initial)
        if selected:
            self.mods_path_var.set(selected)
            self.scan_current_path()

    def scan_current_path(self) -> None:
        path = Path(self.mods_path_var.get())
        if not path.exists() or not path.is_dir():
            messagebox.showerror("路径无效", "请选择有效的 Stardew Valley 游戏根目录。")
            return
        try:
            self.scan = scan_game(path)
            self.planner = ActionPlanner(self.scan)
            self.selected_uid = None
            self.store.set_last_game_path(path)
            self.populate_tree()
            self.draw_graph()
            self.show_overview()
            self.status_var.set(
                f"已扫描 {len(self.scan.nodes)} 个组件，{len(self.scan.top_dirs)} 个顶层模组组。"
            )
        except Exception as exc:  # noqa: BLE001 - show UI error.
            messagebox.showerror("扫描失败", str(exc))

    def populate_tree(self) -> None:
        self.tree.delete(*self.tree.get_children())
        if not self.scan:
            return

        for top_key in sorted(self.scan.top_dirs, key=str.lower):
            state = self.scan.top_dirs[top_key]
            status = "启用" if state.enabled else "禁用"
            parent = f"top:{top_key}"
            self.tree.insert("", "end", iid=parent, text=top_key, values=(status, ""))
            for node in self.scan.nodes_for_top(top_key):
                flags = []
                if node.has_dll:
                    flags.append("DLL")
                if node.is_content_pack:
                    flags.append("内容包")
                if node.missing_required or node.disabled_required:
                    flags.append("风险")
                label = node.name if not flags else f"{node.name} [{', '.join(flags)}]"
                self.tree.insert(parent, "end", iid=f"node:{node.unique_id}", text=label, values=(status, node.layer))
            self.tree.item(parent, open=True)

    def draw_graph(self) -> None:
        self.canvas.delete("all")
        self.node_positions.clear()
        if not self.scan:
            return

        layers: dict[int, list[ModNode]] = {}
        for node in self.scan.nodes.values():
            layers.setdefault(node.layer, []).append(node)
        for nodes in layers.values():
            nodes.sort(key=lambda item: (item.top_dir_key.lower(), item.name.lower()))

        related = self._selected_related()
        max_x = LEFT_PAD + NODE_WIDTH
        max_y = TOP_PAD + NODE_HEIGHT
        for layer, nodes in sorted(layers.items()):
            x1 = LEFT_PAD + layer * LAYER_GAP
            self.canvas.create_text(x1, 24, text=f"第 {layer} 层", anchor="w", fill="#5b6472", font=("Microsoft YaHei UI", 10, "bold"))
            for row, node in enumerate(nodes):
                y1 = TOP_PAD + row * ROW_GAP
                self.node_positions[node.unique_id] = (x1, y1, x1 + NODE_WIDTH, y1 + NODE_HEIGHT)
                max_x = max(max_x, x1 + NODE_WIDTH)
                max_y = max(max_y, y1 + NODE_HEIGHT)

        self._draw_edges(related)
        for node in self.scan.nodes.values():
            self._draw_node(node, related)

        self.canvas.configure(scrollregion=(0, 0, max_x + 80, max_y + 80))

    def _draw_edges(self, related: set[str]) -> None:
        if not self.scan:
            return
        for node in self.scan.nodes.values():
            target_pos = self.node_positions.get(node.unique_id)
            if not target_pos:
                continue
            tx1, ty1, _, ty2 = target_pos
            for dep in node.dependencies:
                source_pos = self.node_positions.get(dep.unique_id)
                if not source_pos:
                    continue
                _, sy1, sx2, sy2 = source_pos
                highlighted = node.unique_id in related and dep.unique_id in related
                color = "#d28a1e" if highlighted else "#c9ced6"
                width = 3 if highlighted else 1
                dash = None if dep.required else (5, 4)
                self.canvas.create_line(
                    sx2,
                    (sy1 + sy2) / 2,
                    tx1,
                    (ty1 + ty2) / 2,
                    arrow=tk.LAST,
                    smooth=True,
                    splinesteps=12,
                    fill=color,
                    width=width,
                    dash=dash,
                )

    def _draw_node(self, node: ModNode, related: set[str]) -> None:
        x1, y1, x2, y2 = self.node_positions[node.unique_id]
        selected = node.unique_id == self.selected_uid
        is_related = node.unique_id in related
        fill = "#ffffff"
        outline = "#9aa4b2"
        width = 1
        if not node.enabled:
            fill = "#e3e5e8"
        elif node.missing_required or node.disabled_required:
            fill = "#fff0f0"
            outline = "#cf3434"
            width = 2
        elif node.is_content_pack:
            fill = "#effaf1"
        elif node.has_dll:
            fill = "#eef5ff"
        if selected:
            outline = "#d28a1e"
            width = 3
        elif is_related:
            outline = "#4f7db8"
            width = 2

        tag = f"node_tag:{node.unique_id}"
        self.canvas.create_rectangle(x1, y1, x2, y2, fill=fill, outline=outline, width=width, tags=(tag,))
        title = _ellipsize(node.name, 30)
        subtitle = _ellipsize(node.top_dir_key, 32)
        status = "禁用" if not node.enabled else ("风险" if node.missing_required or node.disabled_required else "")
        self.canvas.create_text(x1 + 10, y1 + 12, text=title, anchor="nw", fill="#1f2933", font=("Microsoft YaHei UI", 10, "bold"), tags=(tag,))
        self.canvas.create_text(x1 + 10, y1 + 33, text=subtitle, anchor="nw", fill="#5b6472", font=("Microsoft YaHei UI", 9), tags=(tag,))
        if status:
            self.canvas.create_text(x2 - 10, y1 + 12, text=status, anchor="ne", fill="#b72c2c", font=("Microsoft YaHei UI", 9, "bold"), tags=(tag,))
        self.canvas.tag_bind(tag, "<Button-1>", lambda _event, uid=node.unique_id: self.select_node(uid))

    def _selected_related(self) -> set[str]:
        if not self.scan or not self.selected_uid or self.selected_uid not in self.scan.nodes:
            return set()
        selected = self.scan.nodes[self.selected_uid]
        related = {self.selected_uid}
        related.update(dep.unique_id for dep in selected.dependencies if dep.unique_id in self.scan.nodes)
        related.update(selected.dependents)
        return related

    def on_tree_select(self, _event: object) -> None:
        if self._syncing_tree_selection:
            return
        selection = self.tree.selection()
        if not selection:
            return
        item = selection[0]
        if item.startswith("node:"):
            self.select_node(item[5:], sync_tree=False)
        elif item.startswith("top:") and self.scan:
            nodes = self.scan.nodes_for_top(item[4:])
            if nodes:
                self.select_node(nodes[0].unique_id)

    def select_node(self, uid: str, sync_tree: bool = True) -> None:
        if not self.scan or uid not in self.scan.nodes:
            return
        if self.selected_uid == uid:
            self.show_node_details(self.scan.nodes[uid])
            return
        self.selected_uid = uid
        self.draw_graph()
        self.show_node_details(self.scan.nodes[uid])
        tree_id = f"node:{uid}"
        if sync_tree and self.tree.exists(tree_id) and self.tree.selection() != (tree_id,):
            self._syncing_tree_selection = True
            try:
                self.tree.selection_set(tree_id)
                self.tree.see(tree_id)
            finally:
                self._syncing_tree_selection = False

    def show_overview(self) -> None:
        if not self.scan:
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
            f"游戏目录：{self.scan.game_path or '未知'}",
            f"SMAPI：{'已检测到' if self.scan.smapi and self.scan.smapi.installed else '未检测到'}",
            f"组件数量：{len(self.scan.nodes)}",
            f"顶层模组组：{len(self.scan.top_dirs)}",
            f"缺失必需依赖：{missing_required}",
            f"缺失可选依赖：{missing_optional}",
            f"SpaceCore 引用：{len(spacecore)}",
        ]
        if self.scan.vortex:
            lines.extend(
                [
                    "",
                    "Vortex",
                    f"部署方式：{self.scan.vortex.deployment_method or '未知'}",
                    f"记录文件数：{self.scan.vortex.file_count}",
                ]
            )
        self._set_details("\n".join(lines))

    def show_node_details(self, node: ModNode) -> None:
        deps = [f"{'必需' if dep.required else '可选'}：{dep.unique_id}" for dep in node.dependencies]
        dependents = sorted(node.dependents)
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
        warnings = node.missing_required + node.disabled_required
        if warnings:
            lines.extend(["", "风险：", *warnings])
        self._set_details("\n".join(lines))

    def _set_details(self, text: str) -> None:
        self.details.configure(state="normal")
        self.details.delete("1.0", tk.END)
        self.details.insert("1.0", text)
        self.details.configure(state="disabled")

    def preview_disable_selected(self) -> None:
        node = self._selected_node()
        if node and self.planner:
            self._preview_plan(self.planner.disable_top(node.top_dir_key))

    def preview_enable_selected(self) -> None:
        node = self._selected_node()
        if node and self.planner:
            self._preview_plan(self.planner.enable_top(node.top_dir_key))

    def _selected_node(self) -> ModNode | None:
        if not self.scan or not self.selected_uid:
            messagebox.showinfo("未选择", "请先选择一个模组组件。")
            return None
        return self.scan.nodes.get(self.selected_uid)

    def _preview_plan(self, plan: ActionPlan, snapshot_reason: str | None = None) -> None:
        text = "\n".join(plan.summary_lines())
        preview = PlanDialog(self, plan.title, text, blocked=plan.blocked)
        self.wait_window(preview)
        if not preview.confirmed:
            return
        if not self.scan:
            return
        try:
            self.store.save_snapshot(self.scan, snapshot_reason or plan.title)
            apply_action_plan(plan)
            self.scan_current_path()
            messagebox.showinfo("完成", "操作已应用。")
        except Exception as exc:  # noqa: BLE001 - show UI error.
            messagebox.showerror("应用失败", str(exc))

    def _refresh_profiles(self) -> None:
        names = sorted(self.store.data.profiles)
        self.profile_combo.configure(values=names)
        if names and self.profile_var.get() not in names:
            self.profile_var.set(names[0])

    def save_profile(self) -> None:
        if not self.scan:
            messagebox.showinfo("未扫描", "请先扫描游戏目录。")
            return
        name = simpledialog.askstring("保存配置组", "配置组名称：", parent=self)
        if not name:
            return
        profile = Profile.from_scan(name=name.strip(), scan=self.scan)
        self.store.save_profile(profile)
        self._refresh_profiles()
        self.profile_var.set(profile.name)
        messagebox.showinfo("已保存", f"配置组已保存：{profile.name}")

    def preview_apply_profile(self) -> None:
        if not self.scan or not self.planner:
            messagebox.showinfo("未扫描", "请先扫描游戏目录。")
            return
        name = self.profile_var.get()
        profile = self.store.data.profiles.get(name)
        if not profile:
            messagebox.showinfo("未选择", "请选择一个配置组。")
            return
        if Path(profile.mods_path) != self.scan.mods_path:
            ok = messagebox.askyesno("路径不同", "该配置组来自另一个 Mods 目录，是否仍然预览应用？")
            if not ok:
                return
        self._preview_plan(self.planner.apply_profile(profile), snapshot_reason=f"应用配置组前：{profile.name}")


class PlanDialog(tk.Toplevel):
    def __init__(self, parent: tk.Tk, title: str, body: str, blocked: bool):
        super().__init__(parent)
        self.title(title)
        self.geometry("620x520")
        self.transient(parent)
        self.grab_set()
        self.confirmed = False
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

        text = tk.Text(self, wrap="word")
        text.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
        text.insert("1.0", body)
        text.configure(state="disabled")

        buttons = ttk.Frame(self, padding=(10, 0, 10, 10))
        buttons.grid(row=1, column=0, sticky="ew")
        buttons.columnconfigure(0, weight=1)
        ttk.Button(buttons, text="取消", command=self.destroy).grid(row=0, column=1, padx=(0, 8))
        confirm = ttk.Button(buttons, text="确认应用", command=self._confirm)
        confirm.grid(row=0, column=2)
        if blocked:
            confirm.configure(state="disabled")

    def _confirm(self) -> None:
        self.confirmed = True
        self.destroy()


def _ellipsize(text: str, limit: int) -> str:
    squashed = " ".join(text.split())
    return textwrap.shorten(squashed, width=limit, placeholder="...")


def run_app(initial_game_path: Path | None = None, initial_mods_path: Path | None = None) -> None:
    app = ValleyModsManagerApp(initial_game_path=initial_game_path, initial_mods_path=initial_mods_path)
    app.mainloop()


def _legacy_game_path(mods_path: Path | None) -> Path | None:
    if mods_path is None:
        return None
    return mods_path.parent if mods_path.name.lower() == "mods" else mods_path
