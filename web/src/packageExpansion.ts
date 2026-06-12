import type { ModNode, PackageSummary } from './types';

export type PackageChipItem = {
  label: string;
  required: boolean;
  disabled: boolean;
  notInstalled: boolean;
};

export function buildPackageExpansion(item: PackageSummary, nodeMap: Map<string, ModNode>) {
  const packageNodeUids = new Set(item.node_uids);
  const upstreamMap = new Map<string, PackageChipItem>();
  const downstreamMap = new Map<string, { label: string; required: boolean }>();
  const componentNodes = item.node_uids
    .map((uid) => nodeMap.get(uid))
    .filter((node): node is ModNode => Boolean(node));

  for (const node of componentNodes) {
    for (const dep of node.dependencies) {
      if (packageNodeUids.has(dep.unique_id)) continue;
      const depNode = nodeMap.get(dep.unique_id);
      if (depNode && depNode.top_dir_key === item.top_key) continue;

      const key = depNode?.top_dir_key ?? dep.unique_id;
      const notInstalled = !depNode;
      const disabled = Boolean(depNode
        && (node.disabled_required.includes(dep.unique_id)
          || node.disabled_optional.includes(dep.unique_id)));

      const existing = upstreamMap.get(key);
      if (existing) {
        if (dep.required) existing.required = true;
        if (disabled) existing.disabled = true;
        if (notInstalled) existing.notInstalled = true;
      } else {
        upstreamMap.set(key, {
          label: dep.unique_id,
          required: dep.required,
          disabled,
          notInstalled
        });
      }
    }

    for (const dependentUid of node.dependents) {
      if (packageNodeUids.has(dependentUid)) continue;
      const depNode = nodeMap.get(dependentUid);
      if (!depNode || depNode.top_dir_key === item.top_key) continue;

      const key = depNode.top_dir_key;
      const depData = depNode.dependencies.find((d) => d.unique_id === node.unique_id);
      const required = depData?.required ?? true;
      const existing = downstreamMap.get(key);
      if (existing) {
        if (required) existing.required = true;
      } else {
        downstreamMap.set(key, {
          label: depNode.unique_id,
          required
        });
      }
    }
  }

  return {
    upstream: sortChipItems([...upstreamMap.values()]),
    downstream: sortChipItemsWithRequired([...downstreamMap.values()]),
    componentNodes
  };
}

export function nodeLabel(uid: string, nodeMap: Map<string, ModNode>) {
  const node = nodeMap.get(uid);
  return node?.name || uid;
}

export function componentType(node: ModNode) {
  if (node.has_dll && node.is_content_pack) return '混合包';
  if (node.has_dll) return 'DLL';
  if (node.is_content_pack) return '内容包';
  return '普通内容';
}

export function dependentRequirement(dependent: ModNode, dependencyUid: string) {
  return dependent.dependencies.find((dep) => dep.unique_id === dependencyUid)?.required ?? true;
}

function sortChipItems(values: PackageChipItem[]) {
  return values.sort((left, right) => left.label.localeCompare(right.label, 'zh-Hans-CN', { sensitivity: 'base' }));
}

function sortChipItemsWithRequired(values: { label: string; required: boolean }[]) {
  return values.sort((left, right) => left.label.localeCompare(right.label, 'zh-Hans-CN', { sensitivity: 'base' }));
}
