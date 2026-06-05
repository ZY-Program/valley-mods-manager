from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from valley_mods_manager.actions import ActionPlanner, apply_action_plan
from valley_mods_manager.graph_layout import ViewTransform, build_graph_layout, matching_nodes, related_nodes
from valley_mods_manager.jsonc import loads_jsonc
from valley_mods_manager.scanner import scan_mods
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


if __name__ == "__main__":
    unittest.main()
