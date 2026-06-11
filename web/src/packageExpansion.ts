import type { ModNode, PackageSummary } from './types';

export type PackageChipItem = {
  label: string;
};

export function buildPackageExpansion(item: PackageSummary, nodeMap: Map<string, ModNode>) {
  const packageNodeUids = new Set(item.node_uids);
  const requiredPackages = new Map<string, PackageChipItem>();
  const optionalPackages = new Map<string, PackageChipItem>();
  const affectedPackages = new Map<string, PackageChipItem>();
  const issueItems = new Map<string, PackageChipItem>();
  const componentNodes = item.node_uids
    .map((uid) => nodeMap.get(uid))
    .filter((node): node is ModNode => Boolean(node));

  for (const node of componentNodes) {
    for (const dep of node.dependencies) {
      if (packageNodeUids.has(dep.unique_id)) continue;
      const depNode = nodeMap.get(dep.unique_id);
      if (!depNode || depNode.top_dir_key === item.top_key) continue;

      const target = dep.required ? requiredPackages : optionalPackages;
      target.set(depNode.top_dir_key, {
        label: depNode.top_dir_actual || depNode.name || dep.unique_id
      });
    }

    for (const dependentUid of node.dependents) {
      if (packageNodeUids.has(dependentUid)) continue;
      const depNode = nodeMap.get(dependentUid);
      if (!depNode || depNode.top_dir_key === item.top_key) continue;
      affectedPackages.set(depNode.top_dir_key, {
        label: depNode.top_dir_actual || depNode.top_dir_key
      });
    }

    node.missing_required.forEach((ref) => issueItems.set(`missing-required-${ref}`, { label: `缺失必需：${ref}` }));
    node.disabled_required.forEach((ref) => issueItems.set(`disabled-required-${ref}`, { label: `禁用必需：${ref}` }));
    node.missing_optional.forEach((ref) => issueItems.set(`missing-optional-${ref}`, { label: `缺失可选：${ref}` }));
    node.disabled_optional.forEach((ref) => issueItems.set(`disabled-optional-${ref}`, { label: `禁用可选：${ref}` }));
  }

  return {
    requiredPackages: sortChipItems([...requiredPackages.values()]),
    optionalPackages: sortChipItems([...optionalPackages.values()]),
    affectedComponents: sortChipItems([...affectedPackages.values()]),
    issueItems: sortChipItems([...issueItems.values()]),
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

export function sortLabels(values: string[]) {
  return values.sort((left, right) => left.localeCompare(right, 'zh-Hans-CN', { sensitivity: 'base' }));
}

export function sortChipItems(values: PackageChipItem[]) {
  return values.sort((left, right) => left.label.localeCompare(right.label, 'zh-Hans-CN', { sensitivity: 'base' }));
}
