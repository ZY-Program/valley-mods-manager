import { ChevronDown } from 'lucide-react';
import { buildPackageExpansion, componentType, type PackageChipItem } from '../packageExpansion';
import type { ModNode, PackageSummary } from '../types';

export function PackageRow({
  item,
  nodeMap,
  selected,
  selectedComponentUid,
  rowRef,
  onSelectPackage,
  onSelectComponent
}: {
  item: PackageSummary;
  nodeMap: Map<string, ModNode>;
  selected: boolean;
  selectedComponentUid: string | null;
  rowRef?: (element: HTMLDivElement | null) => void;
  onSelectPackage: () => void;
  onSelectComponent: (uid: string) => void;
}) {
  const componentCount = item.node_uids.length;
  const details = buildPackageExpansion(item, nodeMap);
  const hasDownstream = details.downstream.length > 0;
  const detailGroups = [
    { label: '上游', values: details.upstream },
    { label: '下游', values: details.downstream.map((d) => ({ label: d.label, required: d.required, disabled: false, notInstalled: false })) }
  ].filter((group) => group.values.length > 0);

  const statusClass = !item.enabled ? 'disabled' : item.risk_count > 0 ? 'risk' : !hasDownstream ? 'leaf' : '';
  const canSelectComponents = componentCount > 1;

  return (
    <div ref={rowRef} className={`package-item ${selected ? 'selected' : ''}`}>
      <button className={`package-row ${selected ? 'selected' : ''} ${item.risk_count ? 'risk' : ''} ${!item.enabled ? 'disabled' : ''}`} onClick={onSelectPackage}>
        <span className={`package-status-mark ${statusClass}`} aria-hidden="true" />
        <span className="package-name">{item.label}</span>
        <span className={`package-count ${item.risk_count ? 'risk' : ''}`} title={`${componentCount} 个组件`}>{componentCount}</span>
        <ChevronDown className="package-chevron" size={14} aria-hidden="true" />
      </button>
      {selected ? (
        <div className="package-expand">
          {detailGroups.map((group) => (
            <PackageDetailLine
              key={group.label}
              label={group.label}
              values={group.values}
            />
          ))}
          <div className="component-list">
            <span className="package-detail-label">包内组件</span>
            {details.componentNodes.length ? (
              details.componentNodes.map((node) => (
                <button
                  key={node.unique_id}
                  className={`component-row ${selectedComponentUid === node.unique_id ? 'selected' : ''} ${!node.enabled ? 'disabled' : ''} ${!canSelectComponents ? 'static' : ''}`}
                  type="button"
                  disabled={!canSelectComponents}
                  onClick={() => {
                    if (canSelectComponents) onSelectComponent(node.unique_id);
                  }}
                >
                  <span className="component-name">{node.name}</span>
                  <span className="component-meta">{componentType(node)}</span>
                </button>
              ))
            ) : (
              <span className="component-empty">无</span>
            )}
          </div>
        </div>
      ) : null}
    </div>
  );
}

function PackageDetailLine({
  label,
  values
}: {
  label: string;
  values: PackageChipItem[];
}) {
  return (
    <div className="package-detail-line">
      <span className="package-detail-label">{label}</span>
      <div className="package-chip-row">
        {values.map((value) => {
          const chipClass = [
            'package-chip',
            value.required ? 'dep-required' : 'dep-optional',
            value.notInstalled ? 'dep-not-installed' : '',
            value.disabled ? 'dep-disabled' : ''
          ].filter(Boolean).join(' ');
          return (
            <span key={value.label} className={chipClass}>
              {value.label}
            </span>
          );
        })}
      </div>
    </div>
  );
}
