from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from .models import ScanResult
from .state import ModScheme


@dataclass(frozen=True)
class RenameOperation:
    source: Path
    destination: Path
    top_dir_key: str
    action: str


@dataclass
class ActionPlan:
    title: str
    operations: list[RenameOperation] = field(default_factory=list)
    affected_top_dirs: set[str] = field(default_factory=set)
    cascade_top_dirs: set[str] = field(default_factory=set)
    optional_impacted: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    blocked: bool = False

    def summary_lines(self) -> list[str]:
        lines = [self.title]
        if self.affected_top_dirs:
            lines.append("影响的顶层模组：" + "，".join(sorted(self.affected_top_dirs)))
        if self.cascade_top_dirs:
            lines.append("级联影响：" + "，".join(sorted(self.cascade_top_dirs)))
        if self.optional_impacted:
            lines.append("可选依赖受影响：" + "，".join(sorted(self.optional_impacted)))
        if self.operations:
            lines.append("文件夹改名：")
            for op in self.operations:
                lines.append(f"  {op.source.name} -> {op.destination.name}")
        else:
            lines.append("没有需要执行的文件夹改名。")
        if self.warnings:
            lines.append("警告：")
            lines.extend(f"  {warning}" for warning in self.warnings)
        return lines


class ActionPlanner:
    def __init__(self, scan: ScanResult):
        self.scan = scan

    def disable_top(self, top_key: str) -> ActionPlan:
        plan = ActionPlan(title=f"关闭模组组：{top_key}")
        if top_key not in self.scan.top_dirs:
            plan.blocked = True
            plan.warnings.append(f"找不到模组组：{top_key}")
            return plan

        closure = self._unused_upstream_closure({top_key})
        plan.affected_top_dirs = set(closure)
        plan.cascade_top_dirs = set(closure) - {top_key}
        plan.optional_impacted = self._optional_dependents_for_tops(closure)
        plan.warnings.extend(self._required_dependents_for_tops(closure))
        plan.operations = self._rename_operations(closure, enable=False, plan=plan)
        self._add_safety_warnings(plan)
        return plan

    def enable_top(self, top_key: str) -> ActionPlan:
        plan = ActionPlan(title=f"启用模组组：{top_key}")
        if top_key not in self.scan.top_dirs:
            plan.blocked = True
            plan.warnings.append(f"找不到模组组：{top_key}")
            return plan

        closure = self._required_dependency_closure({top_key}, plan)
        plan.affected_top_dirs = set(closure)
        plan.cascade_top_dirs = set(closure) - {top_key}
        plan.operations = self._rename_operations(closure, enable=True, plan=plan)
        self._add_safety_warnings(plan)
        return plan

    def apply_scheme(self, scheme: ModScheme) -> ActionPlan:
        plan = ActionPlan(title=f"应用模组方案：{scheme.name}")
        desired_enabled = set(scheme.enabled_top_dirs)
        desired_disabled = set(scheme.disabled_top_dirs)
        known = set(self.scan.top_dirs)

        missing = (desired_enabled | desired_disabled) - known
        for top_key in sorted(missing):
            plan.warnings.append(f"模组方案中的模组组不存在：{top_key}")

        enable_ops = self._rename_operations(desired_enabled & known, enable=True, plan=plan)
        disable_ops = self._rename_operations((desired_disabled - desired_enabled) & known, enable=False, plan=plan)
        plan.operations = enable_ops + disable_ops
        plan.affected_top_dirs = (desired_enabled | desired_disabled) & known

        for node in self.scan.nodes.values():
            if node.top_dir_key not in desired_enabled:
                continue
            for dep in node.dependencies:
                target = self.scan.nodes.get(dep.unique_id)
                if dep.required and target and target.top_dir_key in desired_disabled:
                    plan.warnings.append(f"{node.name} 的必需依赖会被禁用：{target.name}")
                elif dep.required and not target:
                    plan.warnings.append(f"{node.name} 缺少必需依赖：{dep.unique_id}")

        self._add_safety_warnings(plan)
        return plan

    def _unused_upstream_closure(self, starting_tops: set[str]) -> set[str]:
        closure = set(starting_tops)
        changed = True
        while changed:
            changed = False
            for top_key in list(closure):
                for node in self.scan.nodes_for_top(top_key):
                    if not self._is_enabled_node(node):
                        continue
                    for dep in node.dependencies:
                        target = self.scan.nodes.get(dep.unique_id)
                        if not target:
                            continue
                        candidate_top = target.top_dir_key
                        if candidate_top in closure:
                            continue
                        state = self.scan.top_dirs.get(candidate_top)
                        if not state or not state.enabled:
                            continue
                        if self._can_reclaim_upstream(candidate_top, closure):
                            closure.add(candidate_top)
                            changed = True
        return closure

    def _can_reclaim_upstream(self, top_key: str, closing_tops: set[str]) -> bool:
        state = self.scan.top_dirs.get(top_key)
        if not state or not state.enabled:
            return False
        for uid in state.node_ids:
            node = self.scan.nodes.get(uid)
            if not node:
                continue
            for dependent_uid in node.dependents:
                dependent = self.scan.nodes.get(dependent_uid)
                if not dependent or not self._is_enabled_node(dependent):
                    continue
                if dependent.top_dir_key in closing_tops or dependent.top_dir_key == top_key:
                    continue
                return False
        return True

    def _required_dependency_closure(self, starting_tops: set[str], plan: ActionPlan) -> set[str]:
        closure = set(starting_tops)
        changed = True
        while changed:
            changed = False
            for top_key in list(closure):
                for node in self.scan.nodes_for_top(top_key):
                    for dep in node.dependencies:
                        if not dep.required:
                            continue
                        target = self.scan.nodes.get(dep.unique_id)
                        if not target:
                            plan.warnings.append(f"{node.name} 缺少必需依赖：{dep.unique_id}")
                            continue
                        if target.top_dir_key not in closure:
                            closure.add(target.top_dir_key)
                            changed = True
        return closure

    def _optional_dependents_for_tops(self, disabled_tops: set[str]) -> list[str]:
        disabled_uids = self._uids_for_tops(disabled_tops)
        impacted: list[str] = []
        for node in self.scan.nodes.values():
            if node.top_dir_key in disabled_tops:
                continue
            if not self._is_enabled_node(node):
                continue
            if any((not dep.required) and dep.unique_id in disabled_uids for dep in node.dependencies):
                impacted.append(node.name)
        return sorted(set(impacted), key=str.lower)

    def _required_dependents_for_tops(self, disabled_tops: set[str]) -> list[str]:
        disabled_uids = self._uids_for_tops(disabled_tops)
        impacted: list[str] = []
        for node in self.scan.nodes.values():
            if node.top_dir_key in disabled_tops:
                continue
            if not self._is_enabled_node(node):
                continue
            for dep in node.dependencies:
                if not dep.required or dep.unique_id not in disabled_uids:
                    continue
                target = self.scan.nodes.get(dep.unique_id)
                impacted.append(f"{node.name} 的必需依赖会被禁用：{target.name if target else dep.unique_id}")
        return sorted(set(impacted), key=str.lower)

    def _uids_for_tops(self, top_keys: set[str]) -> set[str]:
        uids: set[str] = set()
        for top_key in top_keys:
            state = self.scan.top_dirs.get(top_key)
            if state:
                uids.update(state.node_ids)
        return uids

    def _is_enabled_node(self, node) -> bool:
        top_state = self.scan.top_dirs.get(node.top_dir_key)
        return node.enabled and bool(top_state and top_state.enabled)

    def _rename_operations(self, top_keys: set[str], enable: bool, plan: ActionPlan) -> list[RenameOperation]:
        operations: list[RenameOperation] = []
        for top_key in sorted(top_keys, key=str.lower):
            state = self.scan.top_dirs.get(top_key)
            if not state:
                continue
            if enable:
                if state.enabled:
                    continue
                source = state.path
                destination = self.scan.mods_path / top_key
                action = "enable"
            else:
                if not state.enabled:
                    continue
                source = state.path
                destination = self.scan.mods_path / f".{top_key}"
                action = "disable"

            if source.resolve() == destination.resolve():
                continue
            if destination.exists():
                plan.blocked = True
                plan.warnings.append(f"目标文件夹已存在，无法改名：{destination}")
                continue
            operations.append(RenameOperation(source=source, destination=destination, top_dir_key=top_key, action=action))
        return operations

    def _add_safety_warnings(self, plan: ActionPlan) -> None:
        if not plan.operations:
            return
        if not os.access(self.scan.mods_path, os.W_OK):
            plan.warnings.append(f"当前用户可能没有写入权限：{self.scan.mods_path}")
        if is_game_running():
            plan.blocked = True
            plan.warnings.append("检测到 Stardew Valley 或 SMAPI 正在运行，不能应用变更。")


def apply_action_plan(plan: ActionPlan) -> None:
    if plan.blocked:
        raise RuntimeError("计划已阻止")
    if is_game_running():
        raise RuntimeError("检测到 Stardew Valley 或 SMAPI 正在运行，不能应用变更。")
    for operation in plan.operations:
        operation.source.rename(operation.destination)


def is_game_running() -> bool:
    if os.name != "nt" or not shutil.which("tasklist"):
        return False
    try:
        completed = subprocess.run(
            ["tasklist", "/FO", "CSV", "/NH"],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except Exception:  # noqa: BLE001 - failure should not block read-only UI.
        return False
    output = completed.stdout.lower()
    return "stardew valley.exe" in output or "stardewmoddingapi.exe" in output
