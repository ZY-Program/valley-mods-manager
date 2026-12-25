from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from valley_mods_manager.actions import ActionPlanner, apply_action_plan
from valley_mods_manager.graph_layout import (
    PKG_ROUTE_X_GAP,
    VIRTUAL_SMAPI_UID,
    ViewTransform,
    build_focus_graph_layout,
    build_graph_layout,
    build_package_route_graph_layout,
    build_route_graph_layout,
    dependency_tree_children,
    dependency_tree_roots,
    focus_graph_info,
    matching_nodes,
    related_nodes,
    route_highlight_info,
)
from valley_mods_manager.jsonc import loads_jsonc
from valley_mods_manager.package_summary import build_package_summaries
from valley_mods_manager.scanner import SMAPI_NODE_UID, scan_game, scan_mods
from valley_mods_manager.state import ModScheme, StateStore
from valley_mods_manager.web_api import WebApi


class JsoncTests(unittest.TestCase):
    def test_jsonc_comments_and_trailing_commas(self) -> None:
        data = loads_jsonc(
            """
            {
              // line comment
              "Name": "Example",
              "Dependencies": [
                { "UniqueID": "A.Core", },
              ],
            }
            """
        )
        self.assertEqual(data["Name"], "Example")
        self.assertEqual(data["Dependencies"][0]["UniqueID"], "A.Core")


class ScannerAndActionsTests(unittest.TestCase):
    def test_scan_dependencies_layers_and_disabled_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_manifest(root / "ContentPatcher", "Pathoschild.ContentPatcher", "Content Patcher")
            _write_manifest(root / "SpaceCore", "spacechase0.SpaceCore", "SpaceCore")
            _write_manifest(root / "ProducerFrameworkMod", "Digus.ProducerFrameworkMod", "Producer Framework Mod")
            _write_manifest(
                root / "Ridgeside Village" / "RidgesideVillage",
                "Rafseazz.RidgesideVillage",
                "Ridgeside Village [SMAPI component]",
                dependencies=[{"UniqueID": "Pathoschild.ContentPatcher"}, {"UniqueID": "spacechase0.SpaceCore"}],
                dll=True,
            )
            _write_manifest(
                root / "Ridgeside Village" / "[CP] Ridgeside Village",
                "Rafseazz.RSVCP",
                "Ridgeside Village [Content Patcher component]",
                content_pack_for="Pathoschild.ContentPatcher",
                dependencies=[{"UniqueID": "spacechase0.SpaceCore"}],
            )
            _write_manifest(
                root / ".DisabledMod",
                "Example.Disabled",
                "Disabled Mod",
                dependencies=[{"UniqueID": "Pathoschild.ContentPatcher"}],
            )
            _write_manifest(
                root / "ProducerPack",
                "Example.ProducerPack",
                "Producer Pack",
                dependencies=[{"UniqueID": "DIGUS.ProducerFrameworkMod"}],
            )

            result = scan_mods(root)

            self.assertEqual(len(result.nodes), 7)
            self.assertTrue(result.top_dirs["SpaceCore"].enabled)
            self.assertFalse(result.top_dirs["DisabledMod"].enabled)
            self.assertGreater(result.nodes["Rafseazz.RidgesideVillage"].layer, result.nodes["spacechase0.SpaceCore"].layer)
            self.assertIn("Rafseazz.RidgesideVillage", result.nodes["spacechase0.SpaceCore"].dependents)
            self.assertFalse(result.nodes["Example.ProducerPack"].missing_required)

    def test_scan_game_uses_game_root_mods_folder_and_detects_smapi(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            game_root = Path(tmp)
            mods_root = game_root / "Mods"
            (game_root / "StardewModdingAPI.exe").write_bytes(b"")
            _write_manifest(mods_root / "ContentPatcher", "Pathoschild.ContentPatcher", "Content Patcher")

            result = scan_game(game_root)

            self.assertEqual(result.game_path, game_root)
            self.assertEqual(result.mods_path, mods_root)
            self.assertTrue(result.smapi.installed if result.smapi else False)
            self.assertIn("Pathoschild.ContentPatcher", result.nodes)
            self.assertNotIn(SMAPI_NODE_UID, result.nodes)
            self.assertNotIn(SMAPI_NODE_UID, result.top_dirs)

    def test_scan_game_does_not_add_smapi_loader_dependency_for_dll_mods(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            game_root = Path(tmp)
            mods_root = game_root / "Mods"
            (game_root / "StardewModdingAPI.exe").write_bytes(b"")
            _write_manifest(mods_root / "DllMod", "Example.DllMod", "DLL Mod", dll=True)
            _write_manifest(mods_root / "ContentPack", "Example.ContentPack", "Content Pack")

            result = scan_game(game_root)
            dll_node = result.nodes["Example.DllMod"]
            content_node = result.nodes["Example.ContentPack"]

            self.assertNotIn(SMAPI_NODE_UID, [dep.unique_id for dep in dll_node.dependencies])
            self.assertNotIn(SMAPI_NODE_UID, [dep.unique_id for dep in content_node.dependencies])
            self.assertEqual(dll_node.layer, 0)

    def test_scan_game_omits_smapi_node_when_no_root_trace_exists(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            game_root = Path(tmp)
            mods_root = game_root / "Mods"
            _write_manifest(mods_root / "ContentPatcher", "Pathoschild.ContentPatcher", "Content Patcher")

            result = scan_game(game_root)

            self.assertFalse(result.smapi.installed if result.smapi else True)
            self.assertNotIn(SMAPI_NODE_UID, result.nodes)

    def test_top_dir_enabled_state_ignores_disabled_nested_components(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_manifest(root / "Bundle" / "EnabledPart", "Example.BundleEnabled", "Bundle Enabled")
            _write_manifest(root / "Bundle" / ".DisabledPart", "Example.BundleDisabled", "Bundle Disabled")

            result = scan_mods(root)
            layout = build_route_graph_layout(result)
            pkg_layout = build_package_route_graph_layout(result)
            summaries = build_package_summaries(result, layout.route, pkg_route=pkg_layout.package_route)
            bundle = next(summary for summary in summaries if summary.top_key == "Bundle")
            scheme = ModScheme.from_scan("nested", result)
            enable_plan = ActionPlanner(result).enable_top("Bundle")

            self.assertTrue(result.top_dirs["Bundle"].enabled)
            self.assertFalse(result.nodes["Example.BundleDisabled"].enabled)
            self.assertTrue(bundle.enabled)
            self.assertIn("含禁用组件", bundle.type_badges)
            self.assertNotIn("禁用", bundle.type_badges)
            self.assertIn("Bundle", scheme.enabled_top_dirs)
            self.assertNotIn("Bundle", scheme.disabled_top_dirs)
            self.assertFalse(any(op.top_dir_key == "Bundle" for op in enable_plan.operations))

    @patch("valley_mods_manager.actions.is_game_running", return_value=False)
    def test_legacy_deployment_file_is_ignored(self, _running: object) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            legacy_deployment_name = "vortex.deployment.json"
            legacy_summary_key = legacy_deployment_name.split(".")[0]
            legacy_warning_label = legacy_summary_key.capitalize()
            _write_manifest(root / "Core", "Example.Core", "Core")
            (root / legacy_deployment_name).write_text(
                '{"deploymentMethod":"hardlink_activator","files":["Core/manifest.json"]}',
                encoding="utf-8",
            )

            result = scan_mods(root)
            plan = ActionPlanner(result).disable_top("Core")
            warning_text = "\n".join(plan.warnings)

            self.assertFalse(hasattr(result, legacy_summary_key))
            self.assertFalse(plan.blocked)
            self.assertNotIn(legacy_warning_label, warning_text)
            self.assertNotIn("hardlink", warning_text)

    @patch("valley_mods_manager.actions.is_game_running", return_value=False)
    def test_disable_upstream_does_not_cascade_to_dependents_but_warns(self, _running: object) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_manifest(root / "ContentPatcher", "Pathoschild.ContentPatcher", "Content Patcher")
            _write_manifest(root / "SpaceCore", "spacechase0.SpaceCore", "SpaceCore")
            _write_manifest(
                root / "Ridgeside Village" / "RidgesideVillage",
                "Rafseazz.RidgesideVillage",
                "Ridgeside Village [SMAPI component]",
                dependencies=[{"UniqueID": "spacechase0.SpaceCore"}],
            )
            _write_manifest(
                root / "MEEP",
                "Shockah.Stardew.MappingExtensionsAndExtraProperties",
                "Mapping Extensions and Extra Properties",
                dependencies=[{"UniqueID": "spacechase0.SpaceCore", "IsRequired": False}],
            )

            result = scan_mods(root)
            plan = ActionPlanner(result).disable_top("SpaceCore")

            self.assertFalse(plan.blocked)
            self.assertEqual(plan.affected_top_dirs, {"SpaceCore"})
            self.assertNotIn("Ridgeside Village", plan.affected_top_dirs)
            self.assertNotIn("MEEP", plan.affected_top_dirs)
            self.assertIn("Mapping Extensions and Extra Properties", plan.optional_impacted)
            self.assertTrue(any("Ridgeside Village" in warning for warning in plan.warnings))

            apply_action_plan(plan)
            self.assertFalse((root / "SpaceCore").exists())
            self.assertTrue((root / ".SpaceCore").exists())
            self.assertTrue((root / "Ridgeside Village").exists())
            self.assertTrue((root / "MEEP").exists())

    @patch("valley_mods_manager.actions.is_game_running", return_value=False)
    def test_disable_downstream_reclaims_unused_required_and_optional_upstream(self, _running: object) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_manifest(root / "Core", "Example.Core", "Core")
            _write_manifest(root / "OptionalCore", "Example.OptionalCore", "Optional Core")
            _write_manifest(root / "Middle", "Example.Middle", "Middle", dependencies=[{"UniqueID": "Example.Core"}])
            _write_manifest(
                root / "Leaf",
                "Example.Leaf",
                "Leaf",
                dependencies=[
                    {"UniqueID": "Example.Middle"},
                    {"UniqueID": "Example.OptionalCore", "IsRequired": False},
                ],
            )

            result = scan_mods(root)
            plan = ActionPlanner(result).disable_top("Leaf")

            self.assertFalse(plan.blocked)
            self.assertEqual(plan.affected_top_dirs, {"Leaf", "Middle", "Core", "OptionalCore"})
            self.assertEqual(plan.cascade_top_dirs, {"Middle", "Core", "OptionalCore"})

            apply_action_plan(plan)
            for folder in ("Leaf", "Middle", "Core", "OptionalCore"):
                self.assertFalse((root / folder).exists())
                self.assertTrue((root / f".{folder}").exists())

    @patch("valley_mods_manager.actions.is_game_running", return_value=False)
    def test_disable_downstream_keeps_upstream_used_by_other_enabled_dependents(self, _running: object) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_manifest(root / "Core", "Example.Core", "Core")
            _write_manifest(root / "Leaf", "Example.Leaf", "Leaf", dependencies=[{"UniqueID": "Example.Core"}])
            _write_manifest(
                root / "Other",
                "Example.Other",
                "Other",
                dependencies=[{"UniqueID": "Example.Core", "IsRequired": False}],
            )

            result = scan_mods(root)
            plan = ActionPlanner(result).disable_top("Leaf")

            self.assertFalse(plan.blocked)
            self.assertEqual(plan.affected_top_dirs, {"Leaf"})
            self.assertNotIn("Core", plan.cascade_top_dirs)

            apply_action_plan(plan)
            self.assertTrue((root / "Core").exists())
            self.assertTrue((root / ".Leaf").exists())
            self.assertTrue((root / "Other").exists())

    @patch("valley_mods_manager.actions.is_game_running", return_value=False)
    def test_scheme_plan_enables_and_disables_expected_top_dirs(self, _running: object) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_manifest(root / "A", "A.Core", "A")
            _write_manifest(root / ".B", "B.Mod", "B")

            result = scan_mods(root)
            scheme = ModScheme(
                name="test",
                mods_path=str(root),
                enabled_top_dirs=["B"],
                disabled_top_dirs=["A"],
                created_at="now",
            )
            plan = ActionPlanner(result).apply_scheme(scheme)
            pairs = {(op.source.name, op.destination.name) for op in plan.operations}

            self.assertEqual(pairs, {("A", ".A"), (".B", "B")})

    def test_state_store_migrates_legacy_profiles_to_schemes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "state.json"
            state_path.write_text(
                json.dumps(
                    {
                        "profiles": {
                            "baseline": {
                                "name": "baseline",
                                "mods_path": "Mods",
                                "enabled_top_dirs": ["A"],
                                "disabled_top_dirs": ["B"],
                                "created_at": "now",
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )

            store = StateStore(state_path)
            self.assertIn("baseline", store.data.schemes)
            self.assertEqual(store.data.schemes["baseline"].enabled_top_dirs, ["A"])

            store.save()
            saved = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertIn("schemes", saved)
            self.assertNotIn("profiles", saved)


class GraphLayoutTests(unittest.TestCase):
    def test_layout_covers_all_nodes_and_hit_test_respects_transform(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_manifest(root / "Core", "Example.Core", "Core")
            _write_manifest(root / "Child", "Example.Child", "Child", dependencies=[{"UniqueID": "Example.Core"}])

            result = scan_mods(root)
            layout = build_graph_layout(result)
            self.assertEqual(set(layout.rects), set(result.nodes))

            rect = layout.rects["Example.Child"]
            transform = ViewTransform(scale=1.5, offset_x=40, offset_y=30)
            sx, sy = transform.world_to_screen(rect.x + 10, rect.y + 10)
            self.assertEqual(layout.hit_test(sx, sy, transform), "Example.Child")

    def test_search_filter_does_not_mutate_dependencies(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_manifest(root / "Core", "Example.Core", "Core")
            _write_manifest(root / "Child", "Example.Child", "Child", dependencies=[{"UniqueID": "Example.Core"}])

            result = scan_mods(root)
            before = [(node.unique_id, [dep.unique_id for dep in node.dependencies]) for node in result.nodes.values()]
            visible = matching_nodes(result, search="child", status_filter="全部")
            build_graph_layout(result, visible)
            after = [(node.unique_id, [dep.unique_id for dep in node.dependencies]) for node in result.nodes.values()]

            self.assertEqual(before, after)
            self.assertEqual(visible, {"Example.Child"})

    def test_route_layout_keeps_all_nodes_when_match_filter_is_small(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_manifest(root / "Core", "Example.Core", "Core")
            _write_manifest(root / "Child", "Example.Child", "Child", dependencies=[{"UniqueID": "Example.Core"}])
            _write_manifest(root / "Standalone", "Example.Standalone", "Standalone")

            result = scan_mods(root)
            layout = build_route_graph_layout(result, match_uids={"Example.Child"})

            self.assertEqual(layout.mode, "route")
            self.assertEqual(set(layout.rects), set(result.nodes))
            self.assertEqual(layout.route.match_uids if layout.route else frozenset(), frozenset({"Example.Child"}))
            self.assertIn("Example.Standalone", layout.route.orphan_uids if layout.route else frozenset())
            self.assertGreater(layout.rects["Example.Standalone"].center_x, layout.rects["Example.Child"].center_x)

    def test_route_layout_adds_detected_smapi_as_virtual_route_start(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            game_root = Path(tmp)
            mods_root = game_root / "Mods"
            (game_root / "StardewModdingAPI.exe").write_bytes(b"")
            _write_manifest(mods_root / "ContentPatcher", "Pathoschild.ContentPatcher", "Content Patcher", dll=True)
            _write_manifest(mods_root / "Child", "Example.Child", "Child", dependencies=[{"UniqueID": "Pathoschild.ContentPatcher"}])

            result = scan_game(game_root)
            layout = build_route_graph_layout(result)

            self.assertNotIn(SMAPI_NODE_UID, result.nodes)
            self.assertIn(VIRTUAL_SMAPI_UID, layout.rects)
            self.assertEqual(layout.route.virtual_uids if layout.route else frozenset(), frozenset({VIRTUAL_SMAPI_UID}))
            self.assertTrue(any(edge.source_uid == VIRTUAL_SMAPI_UID and edge.target_uid == "Pathoschild.ContentPatcher" for edge in layout.route.edges))
            self.assertLess(layout.rects[VIRTUAL_SMAPI_UID].center_x, layout.rects["Pathoschild.ContentPatcher"].center_x)

            rect = layout.rects[VIRTUAL_SMAPI_UID]
            transform = ViewTransform(scale=1.0, offset_x=0.0, offset_y=0.0)
            self.assertEqual(layout.hit_test(rect.center_x, rect.center_y, transform), VIRTUAL_SMAPI_UID)

    def test_route_trunk_roots_sort_by_required_downstream_impact(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_manifest(root / "CoreA", "Example.CoreA", "Core A")
            _write_manifest(root / "AChild", "Example.AChild", "A Child", dependencies=[{"UniqueID": "Example.CoreA"}])
            _write_manifest(root / "AGrandchild", "Example.AGrandchild", "A Grandchild", dependencies=[{"UniqueID": "Example.AChild"}])
            _write_manifest(root / "CoreB", "Example.CoreB", "Core B")
            _write_manifest(root / "BChild", "Example.BChild", "B Child", dependencies=[{"UniqueID": "Example.CoreB"}])

            result = scan_mods(root)
            layout = build_route_graph_layout(result)

            self.assertEqual(layout.route.trunk_roots[0] if layout.route else None, "Example.CoreA")

    def test_route_optional_edges_can_stay_same_layer_when_disabled_internally(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_manifest(root / "Core", "Example.Core", "Core")
            _write_manifest(
                root / "OptionalOnly",
                "Example.OptionalOnly",
                "Optional Only",
                dependencies=[{"UniqueID": "Example.Core", "IsRequired": False}],
            )

            result = scan_mods(root)
            layout = build_route_graph_layout(result, layer_optional_dependencies=False)
            optional_edge = next(edge for edge in layout.route.edges if edge.target_uid == "Example.OptionalOnly")

            self.assertEqual(optional_edge.kind, "optional")
            self.assertEqual(layout.rects["Example.Core"].center_x, layout.rects["Example.OptionalOnly"].center_x)

    def test_route_optional_edges_advance_layer_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_manifest(root / "Core", "Example.Core", "Core")
            _write_manifest(
                root / "OptionalOnly",
                "Example.OptionalOnly",
                "Optional Only",
                dependencies=[{"UniqueID": "Example.Core", "IsRequired": False}],
            )

            result = scan_mods(root)
            layout = build_route_graph_layout(result)

            self.assertGreater(layout.rects["Example.OptionalOnly"].center_x, layout.rects["Example.Core"].center_x)

    def test_route_layout_keeps_station_rects_non_overlapping(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_manifest(root / "Core", "Example.Core", "Core")
            for idx in range(12):
                _write_manifest(
                    root / f"Child{idx}",
                    f"Example.Child{idx}",
                    f"Child {idx}",
                    dependencies=[{"UniqueID": "Example.Core"}],
                )

            result = scan_mods(root)
            layout = build_route_graph_layout(result)
            rects = list(layout.rects.values())
            for index, left in enumerate(rects):
                for right in rects[index + 1:]:
                    self.assertFalse(_rects_overlap(left, right), (left, right))

    def test_route_highlight_info_recurses_upstream_and_downstream(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_manifest(root / "Core", "Example.Core", "Core")
            _write_manifest(root / "Mid", "Example.Mid", "Mid", dependencies=[{"UniqueID": "Example.Core"}])
            _write_manifest(root / "Selected", "Example.Selected", "Selected", dependencies=[{"UniqueID": "Example.Mid"}])
            _write_manifest(root / "DownA", "Example.DownA", "Down A", dependencies=[{"UniqueID": "Example.Selected"}])
            _write_manifest(root / "DownB", "Example.DownB", "Down B", dependencies=[{"UniqueID": "Example.DownA"}])

            result = scan_mods(root)
            info = route_highlight_info(result, "Example.Selected")

            self.assertEqual(info.upstream if info else frozenset(), frozenset({"Example.Core", "Example.Mid"}))
            self.assertEqual(info.downstream if info else frozenset(), frozenset({"Example.DownA", "Example.DownB"}))

    def test_spacecore_related_nodes_include_dependents(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_manifest(root / "SpaceCore", "spacechase0.SpaceCore", "SpaceCore")
            for idx in range(8):
                _write_manifest(
                    root / f"Dependent{idx}",
                    f"Example.Dependent{idx}",
                    f"Dependent {idx}",
                    dependencies=[{"UniqueID": "spacechase0.SpaceCore"}],
                )

            result = scan_mods(root)
            related = related_nodes(result, "spacechase0.SpaceCore")

            self.assertEqual(len(related - {"spacechase0.SpaceCore"}), 8)

    def test_dependency_tree_roots_and_children_follow_visible_dependencies(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_manifest(root / "Core", "Example.Core", "Core")
            _write_manifest(root / "OtherCore", "Example.OtherCore", "Other Core")
            _write_manifest(root / "Child", "Example.Child", "Child", dependencies=[{"UniqueID": "Example.Core"}])
            _write_manifest(root / "Grandchild", "Example.Grandchild", "Grandchild", dependencies=[{"UniqueID": "Example.Child"}])

            result = scan_mods(root)
            visible = set(result.nodes)

            self.assertEqual(dependency_tree_roots(result, visible), ["Example.Core", "Example.OtherCore"])
            self.assertEqual(dependency_tree_children(result, "Example.Core", visible), ["Example.Child"])
            self.assertEqual(dependency_tree_children(result, "Example.Child", visible), ["Example.Grandchild"])

            filtered = {"Example.Child", "Example.Grandchild"}
            self.assertEqual(dependency_tree_roots(result, filtered), ["Example.Child"])

    def test_focus_graph_info_recurses_and_handles_cycles(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_manifest(root / "Core", "Example.Core", "Core")
            _write_manifest(root / "Mid", "Example.Mid", "Mid", dependencies=[{"UniqueID": "Example.Core"}])
            _write_manifest(
                root / "Selected",
                "Example.Selected",
                "Selected",
                dependencies=[{"UniqueID": "Example.Mid"}, {"UniqueID": "Example.Cycle", "IsRequired": False}],
            )
            _write_manifest(root / "Cycle", "Example.Cycle", "Cycle", dependencies=[{"UniqueID": "Example.Selected"}])
            _write_manifest(root / "DownA", "Example.DownA", "Down A", dependencies=[{"UniqueID": "Example.Selected"}])
            _write_manifest(root / "DownB", "Example.DownB", "Down B", dependencies=[{"UniqueID": "Example.DownA"}])
            _write_manifest(root / "Unrelated", "Example.Unrelated", "Unrelated")

            result = scan_mods(root)
            info = focus_graph_info(result, "Example.Selected")

            self.assertEqual(info.direct_upstream, frozenset({"Example.Mid", "Example.Cycle"}))
            self.assertEqual(info.direct_downstream, frozenset({"Example.Cycle", "Example.DownA"}))
            self.assertEqual(info.upstream, frozenset({"Example.Core", "Example.Mid", "Example.Cycle"}))
            self.assertEqual(info.downstream, frozenset({"Example.Cycle", "Example.DownA", "Example.DownB"}))
            self.assertEqual(info.visible_uids, frozenset({"Example.Core", "Example.Mid", "Example.Cycle", "Example.Selected", "Example.DownA", "Example.DownB"}))
            self.assertEqual(info.hidden_count, 1)

    def test_focus_graph_layout_uses_three_columns_and_respects_visible_filter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_manifest(root / "Core", "Example.Core", "Core")
            _write_manifest(root / "Mid", "Example.Mid", "Mid", dependencies=[{"UniqueID": "Example.Core"}])
            _write_manifest(root / "Selected", "Example.Selected", "Selected", dependencies=[{"UniqueID": "Example.Mid"}])
            _write_manifest(root / "DownA", "Example.DownA", "Down A", dependencies=[{"UniqueID": "Example.Selected"}])
            _write_manifest(root / "DownB", "Example.DownB", "Down B", dependencies=[{"UniqueID": "Example.DownA"}])
            _write_manifest(root / "Unrelated", "Example.Unrelated", "Unrelated")

            result = scan_mods(root)
            visible = {"Example.Selected", "Example.Mid", "Example.DownA", "Example.DownB", "Example.Unrelated"}
            layout = build_focus_graph_layout(result, "Example.Selected", visible)

            self.assertEqual(layout.mode, "focus")
            self.assertEqual(set(layout.rects), {"Example.Selected", "Example.Mid", "Example.DownA", "Example.DownB"})
            self.assertEqual(layout.focus.hidden_count if layout.focus else None, 1)
            self.assertLess(layout.rects["Example.Mid"].x, layout.rects["Example.Selected"].x)
            self.assertGreater(layout.rects["Example.DownA"].x, layout.rects["Example.Selected"].x)
            self.assertGreater(layout.rects["Example.DownB"].y, layout.rects["Example.DownA"].y)


class PackageSummaryTests(unittest.TestCase):
    def test_package_summary_aggregates_mixed_type_risk_and_representative(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_manifest(root / "Core", "Example.Core", "Core", dll=True)
            _write_manifest(
                root / "Bundle" / "DllPart",
                "Example.BundleDll",
                "Bundle DLL",
                dependencies=[{"UniqueID": "Missing.Required"}],
                dll=True,
            )
            _write_manifest(
                root / "Bundle" / "ContentPart",
                "Example.BundleContent",
                "Bundle Content",
                content_pack_for="Example.Core",
            )

            result = scan_mods(root)
            layout = build_route_graph_layout(result)
            pkg_layout = build_package_route_graph_layout(result)
            summaries = build_package_summaries(result, layout.route, pkg_route=pkg_layout.package_route)
            bundle = next(summary for summary in summaries if summary.top_key == "Bundle")

            self.assertEqual(set(bundle.node_uids), {"Example.BundleDll", "Example.BundleContent"})
            self.assertIn("混合包", bundle.type_badges)
            self.assertIn("风险", bundle.type_badges)
            self.assertEqual(bundle.route_badge, "风险节点")
            self.assertEqual(bundle.representative_uid, "Example.BundleDll")
            self.assertEqual(bundle.required_issue_refs, ("Missing.Required",))
            self.assertEqual(bundle.upstream_uids, frozenset({"Example.Core"}))

    def test_package_summary_keeps_all_package_components_when_search_matches_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_manifest(root / "Core", "Example.Core", "Core", dll=True)
            _write_manifest(root / "Bundle" / "DllPart", "Example.BundleDll", "Bundle DLL", dll=True)
            _write_manifest(
                root / "Bundle" / "ContentPart",
                "Example.BundleContent",
                "Bundle Content",
                content_pack_for="Example.Core",
            )

            result = scan_mods(root)
            layout = build_route_graph_layout(result)
            matches = matching_nodes(result, search="content", status_filter="全部")
            pkg_layout = build_package_route_graph_layout(result, match_uids=matches)
            summaries = build_package_summaries(result, layout.route, matches, pkg_route=pkg_layout.package_route)
            bundle = next(summary for summary in summaries if summary.top_key == "Bundle")

            self.assertEqual(bundle.matched_uids, frozenset({"Example.BundleContent"}))
            self.assertEqual(set(bundle.node_uids), {"Example.BundleDll", "Example.BundleContent"})

    def test_package_representative_prefers_trunk_before_dll(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_manifest(root / "Bundle" / "CorePart", "Example.BundleCore", "Bundle Core")
            _write_manifest(root / "Bundle" / "DllPart", "Example.BundleDll", "Bundle DLL", dll=True)
            _write_manifest(root / "Child", "Example.Child", "Child", dependencies=[{"UniqueID": "Example.BundleCore"}])

            result = scan_mods(root)
            layout = build_route_graph_layout(result)
            pkg_layout = build_package_route_graph_layout(result)
            summaries = build_package_summaries(result, layout.route, pkg_route=pkg_layout.package_route)
            bundle = next(summary for summary in summaries if summary.top_key == "Bundle")

            self.assertEqual(bundle.representative_uid, "Example.BundleCore")
            self.assertEqual(bundle.route_badge, "主干")
            self.assertEqual(pkg_layout.package_route.roles.get("Bundle"), "trunk")

    def test_package_route_badge_uses_pkg_route_roles_when_available(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_manifest(root / "Core", "Example.Core", "Core")
            _write_manifest(root / "Child", "Example.Child", "Child", dependencies=[{"UniqueID": "Example.Core"}])
            _write_manifest(root / "Standalone", "Example.Standalone", "Standalone")

            result = scan_mods(root)
            layout = build_route_graph_layout(result)
            pkg_layout = build_package_route_graph_layout(result)
            summaries = build_package_summaries(result, layout.route, pkg_route=pkg_layout.package_route)

            core_summary = next(s for s in summaries if s.top_key == "Core")
            child_summary = next(s for s in summaries if s.top_key == "Child")
            standalone_summary = next(s for s in summaries if s.top_key == "Standalone")

            self.assertEqual(pkg_layout.package_route.roles.get("Core"), "trunk")
            self.assertEqual(pkg_layout.package_route.roles.get("Standalone"), "orphan")
            self.assertEqual(standalone_summary.route_badge, "独立")
            self.assertNotEqual(core_summary.route_badge, "风险节点")
            child_rect = pkg_layout.rects["Child"]
            standalone_rect = pkg_layout.rects["Standalone"]
            self.assertAlmostEqual(standalone_rect.center_x - child_rect.center_x, PKG_ROUTE_X_GAP)
            self.assertEqual(standalone_rect.center_y, child_rect.center_y)
            self.assertFalse(_rects_overlap(child_rect, standalone_rect))


class WebApiTests(unittest.TestCase):
    def test_initial_state_scans_and_returns_serializable_view_model(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            game_root = Path(tmp) / "Game"
            mods_root = game_root / "Mods"
            state_path = Path(tmp) / "state.json"
            (game_root / "StardewModdingAPI.exe").parent.mkdir(parents=True, exist_ok=True)
            (game_root / "StardewModdingAPI.exe").write_bytes(b"")
            _write_manifest(mods_root / "Core", "Example.Core", "Core", dll=True)
            _write_manifest(mods_root / "Child", "Example.Child", "Child", dependencies=[{"UniqueID": "Example.Core"}])

            api = WebApi(initial_game_path=game_root, store=StateStore(state_path))
            response = api.load_app()

            self.assertTrue(response["ok"])
            state = response["state"]
            self.assertEqual(state["game_path"], str(game_root))
            self.assertEqual(state["summary"]["manifest_count"], 2)
            self.assertNotIn(("vort" + "ex.deployment.json").split(".")[0], state["summary"])
            self.assertEqual(len(state["nodes"]), 2)
            self.assertTrue(state["layout"]["package_route"]["edges"])
            self.assertTrue(any(package["top_key"] == "Core" for package in state["packages"]))
            self.assertTrue(any(package["top_key"] == "Core" for package in state["graph_packages"]))
            for old_method in (
                "get_initial_state",
                "scan_game_path",
                "set_filter",
                "plan_disable_top",
                "plan_enable_top",
                "plan_apply_profile",
                "get_profiles",
                "save_profile",
            ):
                self.assertFalse(hasattr(api, old_method), old_method)

    def test_cli_summary_omits_legacy_manager_field(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo_root = Path(__file__).resolve().parents[1]
            game_root = Path(tmp) / "Game"
            mods_root = game_root / "Mods"
            legacy_deployment_name = "vortex.deployment.json"
            _write_manifest(mods_root / "Core", "Example.Core", "Core")
            (mods_root / legacy_deployment_name).write_text(
                '{"deploymentMethod":"hardlink_activator","files":["Core/manifest.json"]}',
                encoding="utf-8",
            )

            completed = subprocess.run(
                [
                    sys.executable,
                    str(repo_root / "main.py"),
                    "--summary",
                    "--game-path",
                    str(game_root),
                ],
                check=True,
                capture_output=True,
                cwd=repo_root,
                text=True,
            )
            payload = json.loads(completed.stdout)

            self.assertEqual(payload["mods_path"], str(mods_root))
            self.assertNotIn(legacy_deployment_name.split(".")[0], payload)

    def test_filtered_view_model_keeps_full_graph_packages(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            game_root = Path(tmp) / "Game"
            mods_root = game_root / "Mods"
            state_path = Path(tmp) / "state.json"
            _write_manifest(mods_root / "Core", "Example.Core", "Core")
            _write_manifest(mods_root / "Child", "Example.Child", "Child", dependencies=[{"UniqueID": "Example.Core"}])
            _write_manifest(mods_root / "Standalone", "Example.Standalone", "Standalone")

            api = WebApi(initial_game_path=game_root, store=StateStore(state_path))
            self.assertTrue(api.load_app()["ok"])
            response = api.set_view_options({"search": "child", "status_filter": "全部"})

            self.assertTrue(response["ok"])
            state = response["state"]
            self.assertEqual([package["top_key"] for package in state["packages"]], ["Child"])
            self.assertEqual(
                {package["top_key"] for package in state["graph_packages"]},
                {"Core", "Child", "Standalone"},
            )
            child_graph = next(package for package in state["graph_packages"] if package["top_key"] == "Child")
            core_graph = next(package for package in state["graph_packages"] if package["top_key"] == "Core")
            self.assertEqual(child_graph["matched_uids"], ["Example.Child"])
            self.assertEqual(core_graph["matched_uids"], [])

    @patch("valley_mods_manager.actions.is_game_running", return_value=False)
    def test_plan_id_is_required_and_valid_plan_applies_once(self, _running: object) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            game_root = Path(tmp) / "Game"
            mods_root = game_root / "Mods"
            state_path = Path(tmp) / "state.json"
            _write_manifest(mods_root / "Core", "Example.Core", "Core")
            _write_manifest(mods_root / "Child", "Example.Child", "Child", dependencies=[{"UniqueID": "Example.Core"}])

            api = WebApi(initial_game_path=game_root, store=StateStore(state_path))
            self.assertTrue(api.load_app()["ok"])

            invalid = api.apply_plan({"plan_id": "missing"})
            self.assertFalse(invalid["ok"])
            self.assertIn("不存在", invalid["error"])

            plan_response = api.preview_action({"kind": "disable_top", "target": "Child"})
            plan = plan_response["plan"]
            self.assertFalse(plan["blocked"])
            self.assertTrue(plan["id"])

            applied = api.apply_plan({"plan_id": plan["id"]})
            self.assertTrue(applied["ok"])
            self.assertFalse((mods_root / "Core").exists())
            self.assertTrue((mods_root / ".Core").exists())
            self.assertTrue((mods_root / ".Child").exists())

            replay = api.apply_plan({"plan_id": plan["id"]})
            self.assertFalse(replay["ok"])

    @patch("valley_mods_manager.actions.is_game_running", return_value=False)
    def test_save_scheme_and_plan_scheme_application(self, _running: object) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            game_root = Path(tmp) / "Game"
            mods_root = game_root / "Mods"
            state_path = Path(tmp) / "state.json"
            _write_manifest(mods_root / "A", "A.Core", "A")
            _write_manifest(mods_root / ".B", "B.Mod", "B")

            api = WebApi(initial_game_path=game_root, store=StateStore(state_path))
            self.assertTrue(api.load_app()["ok"])
            saved = api.save_scheme({"name": "baseline"})

            self.assertTrue(saved["ok"])
            self.assertEqual(saved["state"]["schemes"][0]["name"], "baseline")

            _write_manifest(mods_root / "B", "B.Mod", "B")
            if (mods_root / ".B").exists():
                (mods_root / ".B" / "manifest.json").unlink()
                (mods_root / ".B").rmdir()
            api.scan_game({"game_path": str(game_root)})
            plan_response = api.preview_action({"kind": "apply_scheme", "target": "baseline"})

            self.assertTrue(plan_response["ok"])
            self.assertEqual(plan_response["plan"]["title"], "应用模组方案：baseline")
            self.assertTrue(any(operation["top_dir_key"] == "B" for operation in plan_response["plan"]["operations"]))


def _write_manifest(
    folder: Path,
    unique_id: str,
    name: str,
    dependencies: list[dict[str, object]] | None = None,
    content_pack_for: str | None = None,
    dll: bool = False,
) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    dep_text = ""
    if dependencies is not None:
        entries = []
        for dep in dependencies:
            required = dep.get("IsRequired")
            required_text = "" if required is None else f', "IsRequired": {str(required).lower()}'
            entries.append(f'{{ "UniqueID": "{dep["UniqueID"]}"{required_text}, }}')
        dep_text = '"Dependencies": [' + ", ".join(entries) + "],"
    content_pack_text = ""
    if content_pack_for:
        content_pack_text = f'"ContentPackFor": {{ "UniqueID": "{content_pack_for}", }},'
    entry_dll = '"EntryDll": "Mod.dll",' if dll else ""
    (folder / "manifest.json").write_text(
        f"""
        {{
          "Name": "{name}",
          "Author": "Test",
          "Version": "1.0.0",
          "UniqueID": "{unique_id}",
          {entry_dll}
          {content_pack_text}
          {dep_text}
        }}
        """,
        encoding="utf-8",
    )
    if dll:
        (folder / "Mod.dll").write_bytes(b"")


def _rects_overlap(left: object, right: object) -> bool:
    return (
        getattr(left, "x") < getattr(right, "right")
        and getattr(left, "right") > getattr(right, "x")
        and getattr(left, "y") < getattr(right, "bottom")
        and getattr(left, "bottom") > getattr(right, "y")
    )


if __name__ == "__main__":
    unittest.main()
