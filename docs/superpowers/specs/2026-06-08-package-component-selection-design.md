# Package And Component Selection Design

## Context

The left sidebar currently renders one row per top-level mod folder through the `packages` view model. A package can contain multiple scanned components because each `manifest.json` becomes a component node. The dependency graph and the right detail panel are component-level views keyed by `selectedUid`.

This creates confusing behavior: clicking a package row selects that package's `representative_uid`, so the graph and details show one component even though the sidebar row represents the whole folder.

## Goal

Keep the sidebar mapping as one row per top-level folder, but separate package selection from component selection.

Clicking a folder row should expand the folder and show package-level details without highlighting a dependency graph node. A graph node should only be highlighted after the user explicitly selects a component, either in the expanded sidebar row or in the graph.

## Selection Model

The frontend will track two selection values:

- `selectedPackageKey: string | null`
- `selectedUid: string | null`

The states mean:

- No package and no component: overview state.
- Package selected and no component: package-level selection.
- Package selected and component selected: component-level selection inside that package.
- Component selected from the graph: derive and set its package key from the component's `top_dir_key`.

## Sidebar Behavior

The sidebar continues to render one `PackageRow` per package.

Clicking the package row:

- Sets `selectedPackageKey` to `item.top_key`.
- Clears `selectedUid`.
- Expands that package row.
- Does not highlight any graph node.

The expanded package row shows all components from `item.node_uids`.

Clicking a component in the expanded row:

- Keeps `selectedPackageKey` set to the parent package.
- Sets `selectedUid` to that component's `unique_id`.
- Highlights that component in the graph.
- Shows component-level details on the right.

The sidebar selected styling distinguishes:

- Package selected.
- Component selected inside the expanded package.

## Graph Behavior

The graph only highlights nodes and dependency paths when `selectedUid` is set.

Clicking a graph node:

- Sets `selectedUid` to the clicked node UID.
- Looks up the node's `top_dir_key`.
- Sets `selectedPackageKey` to that `top_dir_key`.
- Expands the matching sidebar package row.
- Marks the matching component entry inside that package as selected.

Clicking graph background clears `selectedUid`. If a package is selected, the UI returns to package-level selection and the right panel shows package details.

## Right Panel Behavior

The right panel has three states:

- Overview: no package and no component selected.
- Package details: package selected, no component selected.
- Component details: component selected.

Package details show:

- Top-level folder label and enabled status.
- Component count.
- Package type badges.
- Route badge.
- Upstream dependency list from `package.upstream_uids`.
- Downstream dependent list from `package.downstream_uids`.
- Required and optional issue references.
- Preview disable and preview enable actions for the selected package.

Component details keep the current component fields:

- Name, UniqueID, version, top-level folder, type, route.
- Component dependencies.
- Components that depend on it.
- Risk references.
- Preview disable and preview enable actions for the component's top-level package.

## State Reconciliation

When scan results change because of filtering, rescanning, or applying an action plan:

- If `selectedUid` still exists in `state.nodes`, keep it and refresh `selectedPackageKey` from the node.
- If `selectedUid` no longer exists but `selectedPackageKey` still exists in `state.packages`, clear `selectedUid` and keep the package selected.
- If `selectedPackageKey` no longer exists, clear both selections.

Filtering may remove packages that have no matched components. For packages that remain visible, the expanded package row can continue to show all components from `package.node_uids`; matched-component styling is optional and out of scope for the initial change. A package row remains selected if the package remains present in the filtered `packages` list.

## Data Requirements

The existing backend view model already provides the data needed:

- `packages[].top_key`
- `packages[].label`
- `packages[].enabled`
- `packages[].node_uids`
- `packages[].type_badges`
- `packages[].route_badge`
- `packages[].upstream_uids`
- `packages[].downstream_uids`
- `packages[].required_issue_refs`
- `packages[].optional_issue_refs`
- `nodes[].top_dir_key`

No backend data model change is required for the initial implementation.

## Testing

Add or update frontend behavior checks if a test harness exists. If there is no frontend test harness, verify manually with the Vite mock API and a real scan:

- Clicking a multi-component package expands it and shows package details without graph highlight.
- Clicking a component inside the package highlights exactly that component.
- Clicking a graph node expands the matching package and selects the matching component entry.
- Clicking graph background clears component highlight but keeps package details when a package is selected.
- Filtering preserves or downgrades selection according to the reconciliation rules.

Run existing verification:

- `python -m unittest discover -s tests`
- `npm.cmd run typecheck`
