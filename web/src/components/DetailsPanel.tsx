import { ArrowLeft } from 'lucide-react';
import { VIRTUAL_SMAPI_UID } from '../graphPresentation';
import { buildPackageExpansion, componentType, dependentRequirement, nodeLabel } from '../packageExpansion';
import type { AppState, ModNode, PackageSummary } from '../types';
import { InfoRows, IssueList, StatusBadge } from './CommonUi';

export function DetailsPanel({
  state,
  selectedPackageKey,
  selectedPackage,
  selectedComponentUid,
  selectedComponent,
  nodeMap,
  onSelectComponent,
  onClearComponent,
  onDisable,
  onEnable
}: {
  state: AppState | null;
  selectedPackageKey: string | null;
  selectedPackage: PackageSummary | null;
  selectedComponentUid: string | null;
  selectedComponent: ModNode | null;
  nodeMap: Map<string, ModNode>;
  onSelectComponent: (uid: string) => void;
  onClearComponent: () => void;
  onDisable: () => void;
  onEnable: () => void;
}) {
  const isVirtual = selectedPackageKey === VIRTUAL_SMAPI_UID;

  if (isVirtual) {
    const route = state?.layout?.package_route;
    return (
      <section className="details-section overview-section">
        <h2>SMAPI</h2>
        <p className="muted">路线入口</p>
        <InfoRows rows={[['连接主干', String(route?.trunk_roots.length ?? 0)], ['游戏目录', state?.game_path || '未设置']]} />
      </section>
    );
  }

  if (selectedPackage && selectedComponentUid && selectedComponent) {
    return <ComponentDetail node={selectedComponent} selectedPackage={selectedPackage} nodeMap={nodeMap} onBack={onClearComponent} onDisable={onDisable} onEnable={onEnable} />;
  }

  if (selectedPackage) {
    return <PackageOverview selectedPackage={selectedPackage} nodeMap={nodeMap} onDisable={onDisable} onEnable={onEnable} onSelectComponent={onSelectComponent} />;
  }

  return (
    <section className="details-section overview-section">
      <h2>概览</h2>
      <InfoRows
        rows={[
          ['组件', String(state?.summary.manifest_count ?? 0)],
          ['顶层模组组', String(state?.summary.top_dir_count ?? 0)],
          ['SMAPI', state?.summary.smapi && state.summary.smapi.installed ? '已检测到' : '未检测到']
        ]}
      />
      {state?.parse_errors.length ? <IssueList title="解析错误" values={state.parse_errors.map((item) => `${item.path}: ${item.message}`)} /> : null}
    </section>
  );
}

function PackageOverview({
  selectedPackage,
  nodeMap,
  onDisable,
  onEnable,
  onSelectComponent
}: {
  selectedPackage: PackageSummary;
  nodeMap: Map<string, ModNode>;
  onDisable: () => void;
  onEnable: () => void;
  onSelectComponent: (uid: string) => void;
}) {
  const componentNames = selectedPackage.node_uids.map((uid) => ({
    uid,
    label: nodeLabel(uid, nodeMap)
  }));
  const expansion = buildPackageExpansion(selectedPackage, nodeMap);
  const upstreamItems = expansion.upstream.map((item) => ({
    label: item.label,
    required: item.required,
    disabled: item.disabled,
    notInstalled: item.notInstalled
  }));
  const downstreamItems = expansion.downstream.map((item) => ({
    label: item.label,
    required: item.required,
    disabled: false,
    notInstalled: false
  }));

  return (
    <section className="details-section detail-content">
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
      <PreviewStateSwitch enabled={selectedPackage.enabled} onDisable={onDisable} onEnable={onEnable} />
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
      {upstreamItems.length ? <StyledIssueList title="上游" items={upstreamItems} /> : null}
      {downstreamItems.length ? <StyledIssueList title="下游" items={downstreamItems} /> : null}
    </section>
  );
}

function StyledIssueList({
  title,
  items
}: {
  title: string;
  items: { label: string; required: boolean; disabled: boolean; notInstalled: boolean }[];
}) {
  return (
    <div className="issue-list">
      <h3>{title}</h3>
      {items.map((item) => {
        const chipClass = [
          'issue-chip',
          item.required ? 'dep-required' : 'dep-optional',
          item.notInstalled ? 'dep-not-installed' : '',
          item.disabled ? 'dep-disabled' : ''
        ].filter(Boolean).join(' ');
        return (
          <span key={item.label} className={chipClass}>{item.label}</span>
        );
      })}
    </div>
  );
}

function ComponentDetail({
  node,
  selectedPackage,
  nodeMap,
  onBack,
  onDisable,
  onEnable
}: {
  node: ModNode;
  selectedPackage: PackageSummary;
  nodeMap: Map<string, ModNode>;
  onBack: () => void;
  onDisable: () => void;
  onEnable: () => void;
}) {
  const depItems = node.dependencies.map((dep) => {
    const depNode = nodeMap.get(dep.unique_id);
    const notInstalled = !depNode;
    const disabled = Boolean(depNode
      && (node.disabled_required.includes(dep.unique_id) || node.disabled_optional.includes(dep.unique_id)));
    return {
      label: dep.unique_id,
      required: dep.required,
      disabled,
      notInstalled
    };
  });
  const dependentItems = node.dependents.map((uid) => {
    const dependentNode = nodeMap.get(uid);
    return {
      label: uid,
      required: dependentNode ? dependentRequirement(dependentNode, node.unique_id) : true,
      disabled: false,
      notInstalled: false
    };
  });

  return (
    <section className="details-section detail-content">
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
      <PreviewStateSwitch enabled={node.enabled} onDisable={onDisable} onEnable={onEnable} />
      {depItems.length ? <StyledIssueList title="上游" items={depItems} /> : null}
      {dependentItems.length ? <StyledIssueList title="下游" items={dependentItems} /> : null}
    </section>
  );
}

function PreviewStateSwitch({ enabled, onDisable, onEnable }: { enabled: boolean; onDisable: () => void; onEnable: () => void }) {
  return (
    <dl className="detail-state-row" aria-label="启用状态预览">
      <div>
        <dt>启用状态</dt>
        <dd>
          <div className="preview-state-switch" role="group" aria-label="状态切换预览">
            <button
              type="button"
              className={`preview-state-option off ${enabled ? '' : 'is-active'}`}
              onClick={enabled ? onDisable : undefined}
              disabled={!enabled}
              aria-pressed={!enabled}
            >
              关闭
            </button>
            <button
              type="button"
              className={`preview-state-option on ${enabled ? 'is-active' : ''}`}
              onClick={enabled ? undefined : onEnable}
              disabled={enabled}
              aria-pressed={enabled}
            >
              启用
            </button>
          </div>
          <span className="preview-state-note">仅预览，不直接执行</span>
        </dd>
      </div>
    </dl>
  );
}
