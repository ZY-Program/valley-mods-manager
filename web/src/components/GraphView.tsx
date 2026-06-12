import { useEffect, useRef, useState, type Dispatch, type MutableRefObject, type PointerEvent, type SetStateAction, type WheelEvent } from 'react';
import { MAX_GRAPH_ZOOM, MIN_GRAPH_ZOOM, centerPanForRect, fitGraphViewForRects } from '../graphViewport';
import { EDGE_NODE_CLEARANCE, edgeColor, edgeTone } from '../graphPresentation';
import type { AppState, GraphRect, PackageRouteEdge, PackageSummary } from '../types';

export function GraphView({
  state,
  packageMap,
  rectMap,
  selectedKey,
  selectionRequest,
  viewResetRequest,
  relatedKeys,
  zoom,
  pan,
  dragRef,
  setZoom,
  setPan,
  selectPackage,
  clearSelection
}: {
  state: AppState | null;
  packageMap: Map<string, PackageSummary>;
  rectMap: Map<string, GraphRect>;
  selectedKey: string | null;
  selectionRequest: number;
  viewResetRequest: number;
  relatedKeys: Set<string>;
  zoom: number;
  pan: { x: number; y: number };
  dragRef: MutableRefObject<{ x: number; y: number } | null>;
  setZoom: (zoom: number) => void;
  setPan: Dispatch<SetStateAction<{ x: number; y: number }>>;
  selectPackage: (key: string) => void;
  clearSelection: () => void;
}) {
  const svgRef = useRef<SVGSVGElement | null>(null);
  const latestZoom = useRef(zoom);
  const pointerRef = useRef<{ x: number; y: number; moved: boolean } | null>(null);
  const [smoothPan, setSmoothPan] = useState(false);
  const layout = state?.layout;
  const route = layout?.package_route;
  const matchSet = new Set(route?.match_keys ?? []);
  const matchActive = Boolean((state?.search ?? '').trim() || (state?.status_filter ?? '全部') !== '全部');
  const virtualKeys = new Set(route?.virtual_keys ?? []);

  useEffect(() => {
    latestZoom.current = zoom;
  }, [zoom]);

  useEffect(() => {
    if (!layout || !route) return;
    const svg = svgRef.current;
    if (!svg) return;
    const viewport = svg.getBoundingClientRect();
    if (viewport.width <= 0 || viewport.height <= 0) return;

    const nextView = fitGraphViewForRects(layout.rects, viewport);
    latestZoom.current = nextView.zoom;
    setSmoothPan(true);
    setZoom(nextView.zoom);
    setPan(nextView.pan);
  }, [layout?.width, layout?.height, layout?.rects.length, setPan, setZoom, viewResetRequest]);

  useEffect(() => {
    if (!selectedKey) return;
    const selectedRect = rectMap.get(selectedKey);
    const svg = svgRef.current;
    if (!selectedRect || !svg) return;

    const viewport = svg.getBoundingClientRect();
    if (viewport.width <= 0 || viewport.height <= 0) return;

    setSmoothPan(true);
    setPan(centerPanForRect(selectedRect, viewport, latestZoom.current));
  }, [selectedKey, selectionRequest, rectMap, setPan]);

  if (!layout || !route) {
    return <div className="graph-empty">尚未扫描游戏目录。</div>;
  }

  function onPointerMove(event: PointerEvent<SVGSVGElement>) {
    if (!dragRef.current) return;
    const dx = event.clientX - dragRef.current.x;
    const dy = event.clientY - dragRef.current.y;
    if (pointerRef.current && (Math.abs(event.clientX - pointerRef.current.x) > 4 || Math.abs(event.clientY - pointerRef.current.y) > 4)) {
      pointerRef.current.moved = true;
    }
    dragRef.current = { x: event.clientX, y: event.clientY };
    setPan((currentPan) => ({ x: currentPan.x + dx, y: currentPan.y + dy }));
  }

  function onWheel(event: WheelEvent<SVGSVGElement>) {
    event.preventDefault();
    setSmoothPan(false);
    const rect = event.currentTarget.getBoundingClientRect();
    const screenX = event.clientX - rect.left;
    const screenY = event.clientY - rect.top;
    const factor = event.deltaY < 0 ? 1.14 : 1 / 1.14;
    const nextZoom = Math.min(MAX_GRAPH_ZOOM, Math.max(MIN_GRAPH_ZOOM, zoom * factor));
    if (nextZoom === zoom) return;

    setZoom(nextZoom);
    setPan((currentPan) => {
      const worldX = (screenX - currentPan.x) / zoom;
      const worldY = (screenY - currentPan.y) / zoom;
      return {
        x: screenX - worldX * nextZoom,
        y: screenY - worldY * nextZoom
      };
    });
  }

  function packageOpacity(key: string) {
    if (key === selectedKey) return 1;
    const isVirtual = virtualKeys.has(key);
    const matched = isVirtual || !matchActive || matchSet.has(key);
    const related = !selectedKey || relatedKeys.has(key);
    return matched && related ? 1 : matched ? 0.46 : 0.18;
  }

  return (
    <div className="graph-stage">
      <svg
      ref={svgRef}
      className="graph-svg"
      role="img"
      onWheel={onWheel}
      onPointerDown={(event) => {
        if ((event.target as Element).closest('[data-node]')) return;
        setSmoothPan(false);
        dragRef.current = { x: event.clientX, y: event.clientY };
        pointerRef.current = { x: event.clientX, y: event.clientY, moved: false };
        (event.currentTarget as SVGSVGElement).setPointerCapture(event.pointerId);
      }}
      onPointerMove={onPointerMove}
      onPointerUp={() => {
        dragRef.current = null;
      }}
      onClick={(event) => {
        if ((event.target as Element).closest('[data-node]')) return;
        if (!pointerRef.current?.moved) {
          clearSelection();
        }
        pointerRef.current = null;
      }}
    >
      <defs>
        <marker id="arrow-blue" markerWidth="8" markerHeight="6" refX="8" refY="3" viewBox="0 0 8 6" markerUnits="userSpaceOnUse" orient="auto">
          <path d="M0,0 L8,3 L0,6 Z" fill="#4f9ee5" />
        </marker>
        <marker id="arrow-green" markerWidth="8" markerHeight="6" refX="8" refY="3" viewBox="0 0 8 6" markerUnits="userSpaceOnUse" orient="auto">
          <path d="M0,0 L8,3 L0,6 Z" fill="#53bd89" />
        </marker>
        <marker id="arrow-red" markerWidth="8" markerHeight="6" refX="8" refY="3" viewBox="0 0 8 6" markerUnits="userSpaceOnUse" orient="auto">
          <path d="M0,0 L8,3 L0,6 Z" fill="#e2676d" />
        </marker>
        <marker id="arrow-gray" markerWidth="8" markerHeight="6" refX="8" refY="3" viewBox="0 0 8 6" markerUnits="userSpaceOnUse" orient="auto">
          <path d="M0,0 L8,3 L0,6 Z" fill="#8995a2" />
        </marker>
      </defs>
      <g
        className={smoothPan ? 'graph-content smooth-pan' : 'graph-content'}
        style={{ transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})` }}
      >
        {route.edges.map((edge, index) => (
          <GraphEdge
            key={`${edge.source_key}-${edge.target_key}-${index}`}
            edge={edge}
            rectMap={rectMap}
            packageMap={packageMap}
            emphasized={Boolean(selectedKey) && relatedKeys.has(edge.source_key) && relatedKeys.has(edge.target_key)}
            dimmed={Boolean(selectedKey) && !(relatedKeys.has(edge.source_key) && relatedKeys.has(edge.target_key))}
          />
        ))}
        {layout.rects
          .slice()
          .sort((left, right) => left.x - right.x || left.y - right.y)
          .map((rect) => {
            const pkg = packageMap.get(rect.uid);
            const isVirtual = virtualKeys.has(rect.uid);
            if (!pkg && !isVirtual) return null;
            return (
              <PackageNode
                key={rect.uid}
                rect={rect}
                pkg={pkg}
                label={route.labels[rect.uid] ?? rect.uid}
                role={route.roles[rect.uid] ?? 'virtual'}
                selected={selectedKey === rect.uid}
                opacity={packageOpacity(rect.uid)}
                virtual={isVirtual}
                onSelect={() => selectPackage(rect.uid)}
              />
            );
          })}
      </g>
      </svg>
      <GraphLegend />
    </div>
  );
}

function GraphLegend() {
  return (
    <aside className="graph-legend" aria-label="依赖路线图图例">
      <strong>图例</strong>
      <div className="graph-legend-group" aria-label="节点颜色">
        <span className="graph-legend-item"><span className="legend-node" />启用节点</span>
        <span className="graph-legend-item"><span className="legend-node leaf" />无下游</span>
        <span className="graph-legend-item"><span className="legend-node risk" />风险</span>
        <span className="graph-legend-item"><span className="legend-node disabled" />禁用</span>
        <span className="graph-legend-item"><span className="legend-node selected" />当前选中</span>
      </div>
      <div className="graph-legend-group" aria-label="路径颜色">
        <span className="graph-legend-item"><span className="legend-edge" />普通依赖</span>
        <span className="graph-legend-item"><span className="legend-edge leaf" />指向无下游</span>
        <span className="graph-legend-item"><span className="legend-edge risk" />指向风险</span>
        <span className="graph-legend-item"><span className="legend-edge disabled" />连接禁用</span>
      </div>
      <div className="graph-legend-group" aria-label="路径种类">
        <span className="graph-legend-item"><span className="legend-edge" />实线必需</span>
        <span className="graph-legend-item"><span className="legend-edge optional" />虚线可选</span>
        <span className="graph-legend-item">箭头上游到下游</span>
      </div>
    </aside>
  );
}

function graphNodeLabel(label: string, limit = 24) {
  const normalized = label.replace(/\s+/g, ' ').trim();
  if (normalized.length <= limit) return normalized;
  return `${normalized.slice(0, Math.max(1, limit - 3))}...`;
}

function GraphEdge({
  edge,
  rectMap,
  packageMap,
  emphasized,
  dimmed
}: {
  edge: PackageRouteEdge;
  rectMap: Map<string, GraphRect>;
  packageMap: Map<string, PackageSummary>;
  emphasized: boolean;
  dimmed: boolean;
}) {
  const sourceRect = rectMap.get(edge.source_key);
  const targetRect = rectMap.get(edge.target_key);
  if (!sourceRect || !targetRect) return null;
  const direction = targetRect.center_x >= sourceRect.center_x ? 1 : -1;
  const startX = sourceRect.center_x + direction * EDGE_NODE_CLEARANCE;
  const startY = sourceRect.center_y;
  const endX = targetRect.center_x - direction * EDGE_NODE_CLEARANCE;
  const endY = targetRect.center_y;
  const tone = edgeTone(edge, packageMap);
  const color = edgeColor(tone);
  const marker = `url(#arrow-${tone})`;
  const opacity = dimmed ? 0.14 : emphasized ? 0.9 : 0.62;
  const strokeWidth = emphasized ? 2.6 : 1.45;
  const handle = Math.max(42, Math.abs(endX - startX) * 0.42);
  const path = `M ${startX} ${startY} C ${startX + direction * handle} ${startY}, ${endX - direction * handle} ${endY}, ${endX} ${endY}`;
  return (
    <path
      className="graph-edge"
      d={path}
      stroke={color}
      strokeWidth={strokeWidth}
      opacity={opacity}
      markerEnd={marker}
      strokeDasharray={edge.kind === 'optional' ? '6 6' : undefined}
    />
  );
}

function PackageNode({
  rect,
  pkg,
  label,
  role,
  selected,
  opacity,
  virtual,
  onSelect
}: {
  rect: GraphRect;
  pkg?: PackageSummary;
  label: string;
  role: string;
  selected: boolean;
  opacity: number;
  virtual: boolean;
  onSelect: () => void;
}) {
  const risk = Boolean(pkg && pkg.risk_count > 0);
  const disabled = pkg ? !pkg.enabled : false;
  const leaf = Boolean(pkg && pkg.inter_downstream_keys.length === 0);
  const componentCount = pkg?.node_uids.length ?? 0;
  const displayLabel = graphNodeLabel(label);
  const classes = ['graph-node', role, leaf ? 'leaf' : '', selected ? 'selected' : '', risk ? 'risk' : '', disabled ? 'disabled' : '', virtual ? 'virtual' : '']
    .filter(Boolean)
    .join(' ');
  return (
    <g className={classes} opacity={opacity} data-node="true" onClick={(event) => {
      event.stopPropagation();
      onSelect();
    }}>
      <title>{label}</title>
      {selected ? <circle className="selection-ring" cx={rect.center_x} cy={rect.center_y} r={24} /> : null}
      <circle className="node-dot" cx={rect.center_x} cy={rect.center_y} r={16} />
      <text x={rect.center_x + 26} y={rect.center_y + 5}>
        {displayLabel}
      </text>
      {risk ? (
        <text className="risk-mark" x={rect.center_x - 4} y={rect.center_y + 5}>!</text>
      ) : componentCount > 1 ? (
        <text className="node-count" x={rect.center_x} y={rect.center_y + 5} textAnchor="middle">{componentCount}</text>
      ) : null}
    </g>
  );
}
