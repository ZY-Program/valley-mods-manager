import { ArrowLeft, Power, PowerOff } from 'lucide-react';
import { useEffect, useState } from 'react';
import { VIRTUAL_SMAPI_UID } from '../graphPresentation';
import { componentType, nodeLabel } from '../packageExpansion';
import type { AppState, ModNode, PackageSummary } from '../types';
import { InfoRows, IssueList, StatusBadge } from './CommonUi';

export function DetailsPanel({
  state,
  selectedPackageKey,
  selectedPackage,
  packages,
  nodeMap,
  onDisable,
  onEnable
}: {
  state: AppState | null;
  selectedPackageKey: string | null;
  selectedPackage: PackageSummary | null;
  packages: PackageSummary[];
  nodeMap: Map<string, ModNode>;
  onDisable: () => void;
  onEnable: () => void;
}) {
  const [drillDownUid, setDrillDownUid] = useState<string | null>(null);
  const isVirtual = selectedPackageKey === VIRTUAL_SMAPI_UID;

  useEffect(() => {
    setDrillDownUid(null);
  }, [selectedPackage?.top_key]);

  if (isVirtual) {
    const route = state?.layout?.package_route;
    return (
      <section className="details-section">
        <h2>SMAPI</h2>
        <p className="muted">路线入口</p>
        <InfoRows rows={[['连接主干', String(route?.trunk_roots.length ?? 0)], ['游戏目录', state?.game_path || '未设置']]} />
      </section>
    );
  }

  if (selectedPackage) {
    if (drillDownUid) {
      const node = nodeMap.get(drillDownUid);
      if (node) {
        return <ComponentDetail node={node} selectedPackage={selectedPackage} onBack={() => setDrillDownUid(null)} />;
      }
    }

    return <PackageOverview selectedPackage={selectedPackage} packages={packages} nodeMap={nodeMap} onDisable={onDisable} onEnable={onEnable} onSelectComponent={setDrillDownUid} />;
  }

  return (
    <section className="details-section">
      <h2>概览</h2>
      <InfoRows
        rows={[
          ['组件', String(state?.summary.manifest_count ?? 0)],
          ['顶层模组组', String(state?.summary.top_dir_count ?? 0)],
          ['SMAPI', state?.summary.smapi && state.summary.smapi.installed ? '已检测到' : '未检测到'],
          ['Vortex', state?.summary.vortex ? '已检测到' : '未检测到']
        ]}
      />
      {state?.parse_errors.length ? <IssueList title="解析错误" values={state.parse_errors.map((item) => `${item.path}: ${item.message}`)} /> : null}
    </section>
  );
}

function PackageOverview({
  selectedPackage,
  packages,
  nodeMap,
  onDisable,
  onEnable,
  onSelectComponent
}: {
  selectedPackage: PackageSummary;
  packages: PackageSummary[];
  nodeMap: Map<string, ModNode>;
  onDisable: () => void;
  onEnable: () => void;
  onSelectComponent: (uid: string) => void;
}) {
  const pkgMap = new Map(packages.map((p) => [p.top_key, p]));
  const componentNames = selectedPackage.node_uids.map((uid) => ({
    uid,
    label: nodeLabel(uid, nodeMap)
  }));
  const upstreamPkgNames = selectedPackage.inter_upstream_keys
    .map((key) => pkgMap.get(key)?.label ?? key)
    .sort((a, b) => a.localeCompare(b, 'zh-Hans-CN', { sensitivity: 'base' }));
  const downstreamPkgNames = selectedPackage.inter_downstream_keys
    .map((key) => pkgMap.get(key)?.label ?? key)
    .sort((a, b) => a.localeCompare(b, 'zh-Hans-CN', { sensitivity: 'base' }));
  const issueRefs = [
    ...selectedPackage.required_issue_refs.map((ref) => `必需：${ref}`),
    ...selectedPackage.optional_issue_refs.map((ref) => `可选：${ref}`)
  ];

  return (
    <section className="details-section">
      <div className="details-heading">
        <h2>{selectedPackage.label}</h2>
        <StatusBadge enabled={selectedPackage.enabled} />
      </div>
      <InfoRows
        rows={[
          ['顶层目录', selectedPackage.top_key],
          ['组件数量', String(selectedPackage.node_uids.length)],
          ['类型', selectedPackage.type_badges.join(' / ') || '未知'],
          ['路线', selectedPackage.route_badge]
        ]}
      />
      <div className="action-row">
        <button className="action-button danger" onClick={onDisable}>
          <PowerOff size={16} />
          <span>预览关闭</span>
        </button>
        <button className="action-button" onClick={onEnable}>
          <Power size={16} />
          <span>预览启用</span>
        </button>
      </div>
      {componentNames.length > 1 ? (
        <div className="issue-list">
          <h3>包内组件</h3>
          {componentNames.map((item) => (
            <button key={item.uid} className="component-drilldown" onClick={() => onSelectComponent(item.uid)}>
              {item.label}
            </button>
          ))}
        </div>
      ) : (
        <IssueList title="包内组件" values={componentNames.map((item) => item.label)} empty="无" />
      )}
      <IssueList title="上游依赖包" values={upstreamPkgNames} empty="无" />
      <IssueList title="下游依赖包" values={downstreamPkgNames} empty="无" />
      {issueRefs.length ? <IssueList title="风险" values={issueRefs} danger /> : null}
    </section>
  );
}

function ComponentDetail({
  node,
  selectedPackage,
  onBack
}: {
  node: ModNode;
  selectedPackage: PackageSummary;
  onBack: () => void;
}) {
  const risks = [...node.missing_required, ...node.disabled_required];
  return (
    <section className="details-section">
      <button className="back-button" onClick={onBack}>
        <ArrowLeft size={14} />
        <span>返回 {selectedPackage.label}</span>
      </button>
      <div className="details-heading">
        <h2>{node.name}</h2>
        <StatusBadge enabled={node.enabled} />
      </div>
      <InfoRows
        rows={[
          ['UniqueID', node.unique_id],
          ['版本', node.version || '未知'],
          ['顶层目录', node.top_dir_actual],
          ['类型', componentType(node)],
          ['路线', selectedPackage.route_badge]
        ]}
      />
      <IssueList title="依赖" values={node.dependencies.map((dep) => `${dep.required ? '必需' : '可选'}：${dep.unique_id}`)} empty="无" />
      <IssueList title="依赖它的组件" values={node.dependents} empty="无" />
      {risks.length ? <IssueList title="风险" values={risks} danger /> : null}
    </section>
  );
}
