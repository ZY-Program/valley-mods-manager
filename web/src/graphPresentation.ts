import type { AppState, PackageRouteEdge, PackageSummary } from './types';

export const VIRTUAL_SMAPI_UID = '__virtual_smapi_route_start__';
export const EDGE_NODE_CLEARANCE = 28;

export function buildRelatedSet(
  selectedKey: string | null,
  packages: PackageSummary[],
  state: AppState | null
): Set<string> {
  const related = new Set<string>();
  const route = state?.layout?.package_route;
  if (!selectedKey) return related;
  related.add(selectedKey);

  if (route?.virtual_keys.includes(selectedKey)) {
    route.trunk_roots.forEach((key) => related.add(key));
    return related;
  }

  const pkgMap = new Map(packages.map((p) => [p.top_key, p]));

  const collectUpstream = (key: string) => {
    const pkg = pkgMap.get(key);
    if (!pkg) return;
    for (const upKey of pkg.inter_upstream_keys) {
      if (related.has(upKey)) continue;
      related.add(upKey);
      collectUpstream(upKey);
    }
  };
  const collectDownstream = (key: string) => {
    const pkg = pkgMap.get(key);
    if (!pkg) return;
    for (const downKey of pkg.inter_downstream_keys) {
      if (related.has(downKey)) continue;
      related.add(downKey);
      collectDownstream(downKey);
    }
  };
  collectUpstream(selectedKey);
  collectDownstream(selectedKey);

  if (route?.trunk_roots.some((key) => related.has(key))) {
    route.virtual_keys.forEach((key) => related.add(key));
  }
  return related;
}

export type GraphTone = 'green' | 'blue' | 'red' | 'gray';

export function edgeTone(edge: PackageRouteEdge, packageMap: Map<string, PackageSummary>): GraphTone {
  const sourcePkg = packageMap.get(edge.source_key);
  const targetPkg = packageMap.get(edge.target_key);
  if (sourcePkg?.enabled === false || targetPkg?.enabled === false) return 'gray';
  if (targetPkg && targetPkg.risk_count > 0) return 'red';
  if (targetPkg && targetPkg.inter_downstream_keys.length === 0) return 'blue';
  return 'green';
}

export function edgeColor(tone: GraphTone) {
  if (tone === 'blue') return '#4f9ee5';
  if (tone === 'red') return '#e2676d';
  if (tone === 'gray') return '#8995a2';
  return '#53bd89';
}
