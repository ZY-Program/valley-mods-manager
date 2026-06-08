import { ChevronDown } from 'lucide-react';
import { useState } from 'react';
import { buildPackageExpansion, componentType, type PackageChipItem } from '../packageExpansion';
import type { ModNode, PackageSummary } from '../types';

export function PackageRow({
  item,
  nodeMap,
  selected,
  selectedUid,
  onSelectPackage,
  onSelectComponent
}: {
  item: PackageSummary;
  nodeMap: Map<string, ModNode>;
  selected: boolean;
  selectedUid: string | null;
  onSelectPackage: () => void;
  onSelectComponent: (uid: string) => void;
}) {
  const statusLabel = item.enabled ? '启用' : '禁用';
  const routeBadgeClass = badgeClass(item.route_badge);
  const componentCount = item.node_uids.length;
  const details = buildPackageExpansion(item, nodeMap);
  const detailGroups = [
    { label: '必需依赖包', values: details.requiredPackages },
    { label: '可选依赖包', values: details.optionalPackages },
    { label: '受影响组件', values: details.affectedComponents },
    { label: '问题项', values: details.issueItems, danger: true }
  ].filter((group) => group.values.length > 0);

  return (
    <div className={`package-item ${selected ? 'selected' : ''}`}>
      <button className={`package-row ${selected ? 'selected' : ''} ${item.risk_count ? 'risk' : ''} ${!item.enabled ? 'disabled' : ''}`} onClick={onSelectPackage}>
        <span className="package-status-mark" aria-hidden="true" />
        <div className="package-main">
          <span className="package-name">{item.label}</span>
          <div className="package-meta-row">
            <div className="badge-row">
              <span className={`badge ${routeBadgeClass}`}>{item.route_badge}</span>
            </div>
            <span className={`package-state ${item.enabled ? 'enabled' : 'disabled'}`}>{statusLabel}</span>
            <span className={`package-count ${item.risk_count ? 'risk' : ''}`} title={`${componentCount} 个组件`}>{componentCount}</span>
            <ChevronDown className="package-chevron" size={14} aria-hidden="true" />
          </div>
        </div>
      </button>
      {selected ? (
        <div className="package-expand">
          {detailGroups.map((group) => (
            <PackageDetailLine
              key={group.label}
              label={group.label}
              values={group.values}
              selectedUid={selectedUid}
              danger={Boolean(group.danger)}
              onSelectComponent={onSelectComponent}
            />
          ))}
          <div className="component-list">
            <span className="package-detail-label">包内组件</span>
            {details.componentNodes.length ? (
              details.componentNodes.map((node) => (
                <button
                  key={node.unique_id}
                  className={`component-row ${selectedUid === node.unique_id ? 'selected' : ''} ${!node.enabled ? 'disabled' : ''}`}
                  onClick={(event) => {
                    event.stopPropagation();
                    onSelectComponent(node.unique_id);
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
  values,
  selectedUid,
  danger = false,
  onSelectComponent
}: {
  label: string;
  values: PackageChipItem[];
  selectedUid: string | null;
  danger?: boolean;
  onSelectComponent: (uid: string) => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const canExpand = values.length > 4;
  const visibleValues = expanded || !canExpand ? values : values.slice(0, 4);
  const hiddenCount = values.length - visibleValues.length;
  return (
    <div className={`package-detail-line ${danger ? 'danger' : ''}`}>
      <span className="package-detail-label">{label}</span>
      <div className="package-chip-row">
        {visibleValues.length ? (
          visibleValues.map((value) => {
            const uid = value.uid;
            if (!uid) {
              return (
                <span key={value.label} className="package-chip">
                  {value.label}
                </span>
              );
            }

            return (
              <button
                key={`${uid}-${value.label}`}
                type="button"
                className={`package-chip package-chip-select ${selectedUid === uid ? 'selected' : ''}`}
                onClick={() => onSelectComponent(uid)}
              >
                {value.label}
              </button>
            );
          })
        ) : (
          <span className="package-chip empty">无</span>
        )}
        {!expanded && hiddenCount > 0 ? (
          <button type="button" className="package-chip package-chip-button more" onClick={() => setExpanded(true)}>
            +{hiddenCount}
          </button>
        ) : null}
        {expanded && canExpand ? (
          <button type="button" className="package-chip package-chip-button" onClick={() => setExpanded(false)}>
            收起
          </button>
        ) : null}
      </div>
    </div>
  );
}

function badgeClass(badge: string) {
  if (badge.includes('风险')) return 'red';
  if (badge.includes('禁用')) return 'gray';
  if (badge.includes('DLL') || badge.includes('主干')) return 'blue';
  if (badge.includes('内容')) return 'green';
  return 'amber';
}
