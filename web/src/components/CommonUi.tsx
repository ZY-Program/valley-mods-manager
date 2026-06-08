import { Play, X } from 'lucide-react';
import type { ReactNode } from 'react';
import type { ActionPlan } from '../types';

export function PlanDialog({ plan, onClose, onApply, busy }: { plan: ActionPlan; onClose: () => void; onApply: () => void; busy: boolean }) {
  return (
    <div className="modal-backdrop">
      <section className="modal">
        <div className="modal-title">
          <h2>{plan.title}</h2>
          <IconButton title="关闭" onClick={onClose}>
            <X size={18} />
          </IconButton>
        </div>
        <pre>{plan.summary_lines.join('\n')}</pre>
        <div className="modal-actions">
          <button className="plain-button" onClick={onClose}>
            取消
          </button>
          <button className="action-button" disabled={plan.blocked || busy} onClick={onApply}>
            <Play size={16} />
            <span>应用</span>
          </button>
        </div>
      </section>
    </div>
  );
}

export function IconButton({ children, title, onClick, disabled = false }: { children: ReactNode; title: string; onClick: () => void; disabled?: boolean }) {
  return (
    <button className="icon-button" title={title} aria-label={title} onClick={onClick} disabled={disabled}>
      {children}
    </button>
  );
}

export function StatusBadge({ enabled }: { enabled: boolean }) {
  return <span className={`status-badge ${enabled ? 'enabled' : 'disabled'}`}>{enabled ? '启用' : '禁用'}</span>;
}

export function InfoRows({ rows }: { rows: [string, string][] }) {
  return (
    <dl className="info-rows">
      {rows.map(([label, value]) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function IssueList({ title, values, empty = '', danger = false }: { title: string; values: string[]; empty?: string; danger?: boolean }) {
  return (
    <div className={`issue-list ${danger ? 'danger' : ''}`}>
      <h3>{title}</h3>
      {(values.length ? values : empty ? [empty] : []).map((value) => (
        <span key={value}>{value}</span>
      ))}
    </div>
  );
}

export function Toast({ kind, message, onClose }: { kind: 'notice' | 'error'; message: string; onClose: () => void }) {
  return (
    <button className={`toast ${kind}`} onClick={onClose}>
      {message}
    </button>
  );
}
