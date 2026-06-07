from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import dearpygui.dearpygui as dpg

from valley_mods_manager.actions import ActionPlanner, apply_action_plan
from valley_mods_manager.dpg_app import DearPyGuiApp, build_package_summaries
from valley_mods_manager.graph_layout import (
    VIRTUAL_SMAPI_UID,
    ViewTransform,
    build_focus_graph_layout,
    build_graph_layout,
    build_route_graph_layout,
    dependency_tree_children,
    dependency_tree_roots,
    focus_graph_info,
    matching_nodes,
    related_nodes,
    route_highlight_info,
)
from valley_mods_manager.jsonc import loads_jsonc
from valley_mods_manager.scanner import SMAPI_NODE_UID, scan_game, scan_mods
from valley_mods_manager.state import Profile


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

    @patch("valley_mods_manager.actions.is_game_running", return_value=False)
    def test_disable_spacecore_cascades_to_required_dependents(self, _running: object) -> None:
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
            self.assertIn("Ridgeside Village", plan.affected_top_dirs)
            self.assertNotIn("MEEP", plan.affected_top_dirs)
            self.assertIn("Mapping Extensions and Extra Properties", plan.optional_impacted)

            apply_action_plan(plan)
            self.assertFalse((root / "SpaceCore").exists())
            self.assertTrue((root / ".SpaceCore").exists())
            self.assertTrue((root / ".Ridgeside Village").exists())
            self.assertTrue((root / "MEEP").exists())

    @patch("valley_mods_manager.actions.is_game_running", return_value=False)
    def test_profile_plan_enables_and_disables_expected_top_dirs(self, _running: object) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_manifest(root / "A", "A.Core", "A")
            _write_manifest(root / ".B", "B.Mod", "B")

            result = scan_mods(root)
            profile = Profile(
                name="test",
                mods_path=str(root),
                enabled_top_dirs=["B"],
                disabled_top_dirs=["A"],
                created_at="now",
            )
            plan = ActionPlanner(result).apply_profile(profile)
            pairs = {(op.source.name, op.destination.name) for op in plan.operations}

            self.assertEqual(pairs, {("A", ".A"), (".B", "B")})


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
            summaries = build_package_summaries(result, layout.route)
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
            summaries = build_package_summaries(result, layout.route, matches)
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
            summaries = build_package_summaries(result, layout.route)
            bundle = next(summary for summary in summaries if summary.top_key == "Bundle")

            self.assertEqual(bundle.representative_uid, "Example.BundleCore")
            self.assertEqual(bundle.route_badge, "主干")


class DearPyGuiSmokeTests(unittest.TestCase):
    def test_route_group_list_rebuilds_without_container_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_manifest(root / "Core", "Example.Core", "Core")
            _write_manifest(root / "Child", "Example.Child", "Child", dependencies=[{"UniqueID": "Example.Core"}])
            result = scan_mods(root)

            dpg.create_context()
            try:
                app = DearPyGuiApp(initial_mods_path=root)
                app._create_theme()
                app._build_ui()
                self.assertFalse(dpg.does_item_exist("optional_layer_toggle"))
                app.scan = result
                app.rebuild_module_list()
                self.assertEqual(app.layout.mode if app.layout else None, "route")
                app.select_node("Example.Child")
                self.assertEqual(app.selected_uid, "Example.Child")
                self.assertEqual(app.layout.mode if app.layout else None, "route")
            finally:
                dpg.destroy_context()

    def test_virtual_smapi_route_node_can_be_selected_and_centered(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            game_root = Path(tmp)
            mods_root = game_root / "Mods"
            (game_root / "StardewModdingAPI.exe").write_bytes(b"")
            _write_manifest(mods_root / "Core", "Example.Core", "Core")
            _write_manifest(mods_root / "Child", "Example.Child", "Child", dependencies=[{"UniqueID": "Example.Core"}])
            result = scan_game(game_root)

            dpg.create_context()
            try:
                app = DearPyGuiApp(initial_game_path=game_root)
                app._create_theme()
                app._build_ui()
                app.scan = result
                app.update_layout()
                app.select_node(VIRTUAL_SMAPI_UID)
                self.assertEqual(app.selected_uid, VIRTUAL_SMAPI_UID)
                self.assertIsNotNone(app._graph_animation)
                app.redraw_graph()
            finally:
                dpg.destroy_context()

    def test_real_trunk_root_selection_does_not_highlight_virtual_smapi(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            game_root = Path(tmp)
            mods_root = game_root / "Mods"
            (game_root / "StardewModdingAPI.exe").write_bytes(b"")
            _write_manifest(mods_root / "Core", "Example.Core", "Core")
            _write_manifest(mods_root / "Child", "Example.Child", "Child", dependencies=[{"UniqueID": "Example.Core"}])
            result = scan_game(game_root)

            dpg.create_context()
            try:
                app = DearPyGuiApp(initial_game_path=game_root)
                app._create_theme()
                app._build_ui()
                app.scan = result
                app.update_layout()
                app.select_node("Example.Core")
                related = app._related_for_current_layout(route_highlight_info(result, "Example.Core"))
                self.assertIn("Example.Core", related)
                self.assertNotIn(VIRTUAL_SMAPI_UID, related)
            finally:
                dpg.destroy_context()

    def test_real_downstream_selection_highlights_virtual_smapi_when_upstream_contains_route_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            game_root = Path(tmp)
            mods_root = game_root / "Mods"
            (game_root / "StardewModdingAPI.exe").write_bytes(b"")
            _write_manifest(mods_root / "Core", "Example.Core", "Core")
            _write_manifest(mods_root / "Child", "Example.Child", "Child", dependencies=[{"UniqueID": "Example.Core"}])
            result = scan_game(game_root)

            dpg.create_context()
            try:
                app = DearPyGuiApp(initial_game_path=game_root)
                app._create_theme()
                app._build_ui()
                app.scan = result
                app.update_layout()
                app.select_node("Example.Child")
                related = app._related_for_current_layout(route_highlight_info(result, "Example.Child"))
                self.assertIn("Example.Core", related)
                self.assertIn(VIRTUAL_SMAPI_UID, related)
            finally:
                dpg.destroy_context()

    def test_route_graph_redraws_without_drawlist_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_manifest(root / "Core", "Example.Core", "Core")
            _write_manifest(root / "Child", "Example.Child", "Child", dependencies=[{"UniqueID": "Example.Core"}])
            _write_manifest(root / "Grandchild", "Example.Grandchild", "Grandchild", dependencies=[{"UniqueID": "Example.Child"}])
            result = scan_mods(root)

            dpg.create_context()
            try:
                app = DearPyGuiApp(initial_mods_path=root)
                app._create_theme()
                app._build_ui()
                app.scan = result
                app.select_node("Example.Child")
                self.assertEqual(set(app.layout.rects) if app.layout else set(), set(result.nodes))
                self.assertIsNotNone(app._graph_animation)
                self.assertLessEqual(app._route_edge_thickness("main", highlighted=True), 4.1)
                self.assertLessEqual(app._route_edge_thickness("secondary", highlighted=False), 1.6)
                app.redraw_graph()
                app.clear_selection()
                app.redraw_graph()
            finally:
                dpg.destroy_context()

    def test_route_selection_reuses_existing_layout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_manifest(root / "Core", "Example.Core", "Core")
            _write_manifest(root / "Child", "Example.Child", "Child", dependencies=[{"UniqueID": "Example.Core"}])
            result = scan_mods(root)

            dpg.create_context()
            try:
                app = DearPyGuiApp(initial_mods_path=root)
                app._create_theme()
                app._build_ui()
                app.scan = result
                app.update_layout()
                layout = app.layout

                app.select_node("Example.Child")
                self.assertIs(app.layout, layout)

                app.clear_selection()
                self.assertIs(app.layout, layout)
            finally:
                dpg.destroy_context()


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
