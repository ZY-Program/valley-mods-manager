import { Power, PowerOff } from 'lucide-react';
import { VIRTUAL_SMAPI_UID } from '../graphPresentation';
import { componentType, nodeLabel } from '../packageExpansion';
import type { AppState, ModNode, PackageSummary } from '../types';
import { InfoRows, IssueList, StatusBadge } from './CommonUi';

export function DetailsPanel({
  state,
  node,
  selectedUid,
  selectedPackage,
  nodeMap,
  onDisable,
  onEnable
}: {
  state: AppState | null;
  node: ModNode | null;
  selectedUid: string | null;
  selectedPackage: PackageSummary | null;
  nodeMap: Map<string, ModNode>;
  onDisable: () => void;
  onEnable: () => void;
}) {
  if (selectedUid === VIRTUAL_SMAPI_UID) {
    return (
      <section className="details-section">
        <h2>SMAPI</h2>
        <p className="muted">路线入口</p>
        <InfoRows rows={[['连接主干', String(state?.layout?.route?.trunk_roots.length ?? 0)], ['游戏目录', state?.game_path || '未设置']]} />
      </section>
    );
  }

  if (!node && selectedPackage) {
    const componentNames = selectedPackage.node_uids.map((uid) => nodeLabel(uid, nodeMap));
    const upstream = selectedPackage.upstream_uids.map((uid) => nodeLabel(uid, nodeMap));
    const downstream = selectedPackage.downstream_uids.map((uid) => nodeLabel(uid, nodeMap));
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
        <IssueList title="包内组件" values={componentNames} empty="无" />
        <IssueList title="上游依赖" values={upstream} empty="无" />
        <IssueList title="下游依赖" values={downstream} empty="无" />
        {issueRefs.length ? <IssueList title="风险" values={issueRefs} danger /> : null}
      </section>
    );
  }

  if (!node) {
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

  const risks = [...node.missing_required, ...node.disabled_required];
  return (
    <section className="details-section">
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
          ['路线', selectedPackage?.route_badge ?? '-']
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
      <IssueList title="依赖" values={node.dependencies.map((dep) => `${dep.required ? '必需' : '可选'}：${dep.unique_id}`)} empty="无" />
      <IssueList title="依赖它的组件" values={node.dependents} empty="无" />
      {risks.length ? <IssueList title="风险" values={risks} danger /> : null}
    </section>
  );
}
