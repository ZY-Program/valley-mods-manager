import type { AppState, ModNode, RouteEdge } from './types';

export const VIRTUAL_SMAPI_UID = '__virtual_smapi_route_start__';
export const EDGE_NODE_CLEARANCE = 28;

export function buildRelatedSet(selectedUid: string | null, nodeMap: Map<string, ModNode>, state: AppState | null) {
  const related = new Set<string>();
  const route = state?.layout?.route;
  if (!selectedUid) return related;
  related.add(selectedUid);
  if (route?.virtual_uids.includes(selectedUid)) {
    route.trunk_roots.forEach((uid) => related.add(uid));
    return related;
  }
  const node = nodeMap.get(selectedUid);
  if (!node) return related;
  const collectUpstream = (uid: string) => {
    const current = nodeMap.get(uid);
    if (!current) return;
    for (const dep of current.dependencies) {
      if (related.has(dep.unique_id)) continue;
      related.add(dep.unique_id);
      collectUpstream(dep.unique_id);
    }
  };
  const collectDownstream = (uid: string) => {
    const current = nodeMap.get(uid);
    if (!current) return;
    for (const dependent of current.dependents) {
      if (related.has(dependent)) continue;
      related.add(dependent);
      collectDownstream(dependent);
    }
  };
  collectUpstream(selectedUid);
  collectDownstream(selectedUid);
  if (route?.trunk_roots.some((uid) => related.has(uid))) {
    route.virtual_uids.forEach((uid) => related.add(uid));
  }
  return related;
}

export type GraphTone = 'green' | 'blue' | 'red' | 'gray';

export function edgeTone(edge: RouteEdge, nodeMap: Map<string, ModNode>): GraphTone {
  const sourceNode = nodeMap.get(edge.source_uid);
  const targetNode = nodeMap.get(edge.target_uid);
  if (sourceNode?.enabled === false || targetNode?.enabled === false) return 'gray';
  if (targetNode && isRequiredRiskNode(targetNode)) return 'red';
  if (targetNode && targetNode.dependents.length === 0) return 'blue';
  return 'green';
}

export function edgeColor(tone: GraphTone) {
  if (tone === 'blue') return '#4f9ee5';
  if (tone === 'red') return '#e2676d';
  if (tone === 'gray') return '#8995a2';
  return '#53bd89';
}

export function isRequiredRiskNode(node: ModNode) {
  return Boolean(node.missing_required.length || node.disabled_required.length);
}
