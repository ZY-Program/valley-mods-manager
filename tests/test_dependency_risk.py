from __future__ import annotations

import json
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

from valley_mods_manager.graph_layout import build_route_graph_layout, matching_nodes
from valley_mods_manager.models import ModNode
from valley_mods_manager.state import StateStore
from valley_mods_manager.web_api import WebApi


def _manifest(game: Path, package: str, uid: str, *, requires=(), optional=(), dll=False) -> None:
    folder = game / "Mods" / package / uid
    folder.mkdir(parents=True)
    data = {
        "Name": uid, "UniqueID": uid, "Version": "1.0.0",
        "Dependencies": ([{"UniqueID": ref} for ref in requires]
                         + [{"UniqueID": ref, "IsRequired": False} for ref in optional]),
    }
    if dll:
        data["EntryDll"] = "Mod.dll"
        (folder / "Mod.dll").write_bytes(b"fixture")
    (folder / "manifest.json").write_text(json.dumps(data), encoding="utf-8")


def _tree(root: Path) -> dict:
    return {p.relative_to(root).as_posix(): p.read_bytes() if p.is_file() else None for p in root.rglob("*")}


def _saved_state(game: Path) -> dict:
    scheme = {
        "name": "existing", "game_path": str(game), "mods_path": str(game / "Mods"),
        "enabled_top_dirs": ["Normal"], "disabled_top_dirs": ["Bundle"],
        "created_at": "2025-01-01T00:00:00", "note": "保留方案",
    }
    return {
        "last_game_path": str(game.parent / "Old"),
        "last_mods_path": str(game.parent / "Old" / "Mods"),
        "schemes": {"existing": scheme},
        "snapshots": [dict(scheme, name="snapshot-1", note="保留快照", enabled_top_dirs=["Broken"])],
    }


# Independent expectations for all views, including packages not shown in the sidebar.
# Components in display order, representative, risk count, badges, route, required/optional issues.
PACKAGES = {
    "Broken": (["U"], "U", 1, ["普通内容", "风险"], "风险节点", ["V"], []),
    "Bundle": (["Alpha", "Zeta", "Gamma"], "Gamma", 2, ["DLL", "风险"], "风险节点", ["D", "X", "Y"], []),
    "Disabled": (["D"], "D", 0, ["普通内容", "禁用"], "主干", [], []),
    "DisabledOpt": (["P"], "P", 0, ["普通内容"], "可选", [], ["D"]),
    "MissingOpt": (["O"], "O", 0, ["普通内容"], "独立", [], ["W"]),
    "Normal": (["N"], "N", 0, ["普通内容"], "独立", [], []),
    "OffMissing": (["Q"], "Q", 1, ["普通内容", "风险", "禁用"], "风险节点", ["S"], []),
    "OffSource": (["T"], "T", 0, ["普通内容", "禁用"], "支线", [], []),
}
ALL = {key: sorted(row[0]) for key, row in PACKAGES.items()}
RISKS = {"Broken": ["U"], "Bundle": ["Gamma", "Zeta"], "OffMissing": ["Q"]}
PACKAGE_GROUPS = {
    "trunk": ["Disabled", "Bundle"], "branch": ["Broken", "OffMissing", "OffSource"],
    "optional": ["DisabledOpt"], "orphan": ["MissingOpt", "Normal"], "risk": list(RISKS),
}
NODE_GROUPS = {
    "trunk": ["D", "Gamma"], "branch": ["U", "Zeta", "Q", "T"],
    "optional": ["P"], "orphan": ["Alpha", "O", "N"], "risk": ["Gamma", "Zeta", "Q", "U"],
}


class DependencyRiskTests(unittest.TestCase):
    def test_risk_search_keeps_full_graph_details_and_saved_state(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        game = Path(temp.name) / "Game"
        _manifest(game, "Bundle", "Alpha", dll=True)
        _manifest(game, "Bundle", "Zeta", requires=["X", "Y"])
        _manifest(game, "Bundle", "Gamma", requires=["D"])
        _manifest(game, ".Disabled", "D")
        _manifest(game, "Broken", "U", requires=["V"])
        _manifest(game, "MissingOpt", "O", optional=["W"])
        _manifest(game, "DisabledOpt", "P", optional=["D"])
        _manifest(game, "Normal", "N")
        _manifest(game, ".OffMissing", "Q", requires=["S"])
        _manifest(game, ".OffSource", "T", requires=["D"])
        original = _tree(game.parent)
        path = game.parent / "state.json"
        saved = _saved_state(game)
        path.write_text(json.dumps(saved), encoding="utf-8")
        store = StateStore(path)
        self.assertEqual(asdict(store.data), saved)
        api = WebApi(initial_game_path=game, store=store)
        expected = dict(saved, last_game_path=str(game), last_mods_path=str(game / "Mods"))

        response = api.load_app()
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), expected)
        scanned = {**original, "state.json": path.read_bytes()}
        steps = [
            (None, "全部", "", ALL),
            ({"status_filter": "风险"}, "风险", "", RISKS),
            ({"search": "Gamma"}, "风险", "Gamma", {"Bundle": ["Gamma"]}),
            ({"search": "Alpha"}, "风险", "Alpha", {}),
            ({"search": "", "status_filter": "全部"}, "全部", "", ALL),
        ]
        for request, status, search, matches in steps:
            with self.subTest(request=request):
                if request:
                    with patch.object(store, "save", wraps=store.save) as save:
                        response = api.set_view_options(request)
                    save.assert_not_called()
                self.assertTrue(response["ok"], response.get("error"))
                self.assertEqual(asdict(store.data), expected)
                self.assertEqual(_tree(game.parent), scanned)
                state = response["state"]
                self.assertEqual(state["schemes"], [saved["schemes"]["existing"]])
                self.assertEqual((state["status_filter"], state["search"]), (status, search))
                self.assertEqual((state["game_path"], state["mods_path"]), (str(game), str(game / "Mods")))
                self.assertEqual(state["total_package_count"], 8)
                self.assertEqual(state["summary"], {
                    "manifest_count": 10, "top_dir_count": 8, "parse_error_count": 0,
                    "missing_required_count": 4, "missing_optional_count": 1, "disabled_required_count": 1,
                    "smapi": {"game_path": str(game), "installed": False, "executable_path": None,
                              "config_path": None, "internal_path": None},
                })
                self._check_nodes(state["nodes"])
                self._check_packages(state, matches)
                self._check_graphs(api.service.scan, state["layout"], status, search, matches)

    def _check_nodes(self, nodes: list) -> None:
        self.assertCountEqual([n["unique_id"] for n in nodes], [uid for ids in ALL.values() for uid in ids])
        required = {"Zeta": ["X", "Y"], "Gamma": ["D"], "U": ["V"], "Q": ["S"], "T": ["D"]}
        optional = {"P": ["D"], "O": ["W"]}
        missing = {"Zeta": ["X", "Y"], "U": ["V"], "Q": ["S"]}
        for node in nodes:
            uid = node["unique_id"]
            self.assertNotIn("has_dependency_risk", node)
            self.assertEqual(node["layer"], 1 if uid in {"Gamma", "T", "P"} else 0, uid)
            self.assertEqual(node["enabled"], uid not in {"D", "T", "Q"}, uid)
            self.assertEqual(node["has_dll"], uid == "Alpha", uid)
            self.assertEqual(node["dependents"], ["Gamma", "P", "T"] if uid == "D" else [], uid)
            self.assertEqual(node["dependencies"], [
                {"unique_id": ref, "required": uid in required, "source": "dependency", "minimum_version": None}
                for ref in required.get(uid, optional.get(uid, []))
            ], uid)
            self.assertEqual(node["missing_required"], missing.get(uid, []), uid)
            self.assertEqual(node["disabled_required"], ["D"] if uid == "Gamma" else [], uid)
            self.assertEqual(node["missing_optional"], ["W"] if uid == "O" else [], uid)
            self.assertEqual(node["disabled_optional"], ["D"] if uid == "P" else [], uid)

    def _check_packages(self, state: dict, matches: dict) -> None:
        for field, keys in (("packages", matches), ("graph_packages", ALL)):
            self.assertEqual([p["top_key"] for p in state[field]], list(keys), field)
            for p in state[field]:
                key = p["top_key"]
                self.assertEqual(p["matched_uids"], matches.get(key, []), key)
                self.assertEqual((
                    p["node_uids"], p["representative_uid"], p["risk_count"], p["type_badges"],
                    p["route_badge"], p["required_issue_refs"], p["optional_issue_refs"],
                ), PACKAGES[key], key)
                linked = key in {"Bundle", "DisabledOpt", "OffSource"}
                self.assertEqual(p["layer"], 1 if linked else 0, key)
                self.assertEqual(p["enabled"], key not in {"Disabled", "OffMissing", "OffSource"}, key)
                self.assertEqual(p["upstream_uids"], ["D"] if linked else [], key)
                self.assertEqual(p["downstream_uids"], ["Gamma", "P", "T"] if key == "Disabled" else [], key)
                self.assertEqual(p["inter_upstream_keys"], ["Disabled"] if linked else [], key)
                targets = ["Bundle", "DisabledOpt", "OffSource"] if key == "Disabled" else []
                self.assertEqual(p["inter_downstream_keys"], targets, key)

    def _check_graphs(self, scan, layout: dict, status: str, search: str, matches: dict) -> None:
        route = layout["package_route"]
        self.assertCountEqual([r["uid"] for r in layout["rects"]], list(ALL))
        self.assertEqual(route["match_keys"], list(matches))
        for group, keys in PACKAGE_GROUPS.items():
            self.assertCountEqual(route[group + "_keys"], keys, group)
            self.assertCountEqual(route["groups"][group], keys, group)
            if group != "risk":  # Risk is an extra group, never a primary role.
                for key in keys:
                    self.assertEqual(route["roles"][key], group, key)

        # The WebApi DTO contains only the package graph.
        expected = {uid for ids in matches.values() for uid in ids}
        actual = matching_nodes(scan, search, status)
        self.assertEqual(actual, expected)
        graph = build_route_graph_layout(scan, actual)
        self.assertEqual(graph.route.match_uids, expected)
        self.assertCountEqual(graph.rects, [uid for ids in ALL.values() for uid in ids])
        for group, uids in NODE_GROUPS.items():
            self.assertCountEqual(getattr(graph.route, group + "_uids"), uids, group)
            self.assertCountEqual(graph.route.groups[group], uids, group)
            if group != "risk":
                for uid in uids:
                    self.assertEqual(graph.route.roles[uid], group, uid)


class RiskPolicyTests(unittest.TestCase):
    def test_replacing_policy_flips_filter_graphs_and_representatives(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        game = Path(temp.name) / "Game"
        # No resolved edges: a change in risk must also change orphan membership.
        _manifest(game, "Former", "A", dll=True)
        _manifest(game, "Former", "R", requires=["M"])
        _manifest(game, "Next", "B", dll=True)
        _manifest(game, "Next", "H")
        self.api = WebApi(initial_game_path=game, store=StateStore(game.parent / "state.json"))
        response = self.api.load_app()
        self.assertTrue(response["ok"], response.get("error"))

        self._check_policy("Former", "R", {"Former": "R", "Next": "B"})
        with patch.object(ModNode, "has_dependency_risk", property(lambda node: node.unique_id == "H")):
            self._check_policy("Next", "H", {"Former": "A", "Next": "H"})

        # A read-only derived value must follow changes on the same node without rescanning.
        self.assertIsInstance(ModNode.has_dependency_risk, property)
        self.assertIsNone(ModNode.has_dependency_risk.fset)
        node = self.api.service.scan.nodes["R"]
        self.assertNotIn("has_dependency_risk", asdict(node))
        self.assertIs(node.has_dependency_risk, True)
        node.missing_required.clear()
        self.assertIs(node.has_dependency_risk, False)
        node.missing_required.append("M")
        self.assertIs(node.has_dependency_risk, True)

    def _check_policy(self, risk_key: str, risk_uid: str, representatives: dict) -> None:
        response = self.api.set_view_options({"status_filter": "风险"})
        self.assertTrue(response["ok"], response.get("error"))
        state = response["state"]
        self.assertEqual([p["top_key"] for p in state["packages"]], [risk_key])
        members = {"Former": ["A", "R"], "Next": ["B", "H"]}
        self.assertCountEqual([p["top_key"] for p in state["graph_packages"]], list(members))
        for p in state["graph_packages"] + state["packages"]:
            key = p["top_key"]
            risky = key == risk_key
            self.assertEqual(p["node_uids"], members[key], key)
            self.assertEqual(p["matched_uids"], [risk_uid] if risky else [], key)
            self.assertEqual(p["risk_count"], 1 if risky else 0, key)
            self.assertEqual(p["representative_uid"], representatives[key], key)
            self.assertEqual(p["type_badges"], ["DLL", "风险"] if risky else ["DLL"], key)
            self.assertEqual(p["route_badge"], "风险节点" if risky else "独立", key)
            self.assertEqual(p["required_issue_refs"], ["M"] if key == "Former" else [], key)
        self.assertEqual(state["summary"]["missing_required_count"], 1)

        packages = state["layout"]["package_route"]
        other_keys = set(members) - {risk_key}
        self.assertEqual(packages["match_keys"], [risk_key])
        self.assertEqual(packages["risk_keys"], [risk_key])
        self.assertEqual(packages["groups"]["risk"], [risk_key])
        self.assertCountEqual(packages["orphan_keys"], other_keys)
        self.assertCountEqual(packages["groups"]["orphan"], other_keys)

        scan = self.api.service.scan
        matches = matching_nodes(scan, status_filter="风险")
        self.assertEqual(matches, {risk_uid})
        route = build_route_graph_layout(scan, matches).route
        other_uids = {"A", "R", "B", "H"} - {risk_uid}
        self.assertEqual(route.risk_uids, {risk_uid})
        self.assertEqual(route.groups["risk"], (risk_uid,))
        self.assertEqual(route.orphan_uids, other_uids)
        self.assertCountEqual(route.groups["orphan"], other_uids)
