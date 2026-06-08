import {
  AlertTriangle,
  ChevronDown,
  CheckCircle2,
  FolderOpen,
  Loader2,
  Play,
  Power,
  PowerOff,
  RefreshCcw,
  RotateCcw,
  Save,
  Search,
  X,
} from 'lucide-react';
import { useEffect, useMemo, useRef, useState, type CSSProperties } from 'react';
import { resolveApi } from './api';
import { centerPanForRect } from './graphViewport';
import type { ActionPlan, ApiResponse, AppState, GraphRect, ModNode, PackageSummary, RouteEdge, ValleyApi } from './types';

const VIRTUAL_SMAPI_UID = '__virtual_smapi_route_start__';
const EDGE_NODE_CLEARANCE = 28;
const DEFAULT_SIDEBAR_WIDTH = 350;
const MIN_SIDEBAR_WIDTH = 320;
const MAX_SIDEBAR_WIDTH = 560;
const GRAPH_PANEL_MIN_WIDTH = 420;
const DETAILS_PANEL_WIDTH = 340;
const SIDEBAR_RESIZER_WIDTH = 10;

type PackageChipItem = {
  label: string;
  uid?: string;
};

export default function App() {
  const apiRef = useRef<ValleyApi | null>(null);
  const filterTimer = useRef<number | null>(null);
  const dragRef = useRef<{ x: number; y: number } | null>(null);
  const sidebarResizeRef = useRef<{ pointerId: number; startX: number; startWidth: number } | null>(null);
  const [state, setState] = useState<AppState | null>(null);
  const [pathInput, setPathInput] = useState('');
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('全部');
  const [selection, setSelection] = useState<{ packageKey: string | null; uid: string | null }>({ packageKey: null, uid: null });
  const [selectedProfile, setSelectedProfile] = useState('');
  const [profileName, setProfileName] = useState('');
  const [plan, setPlan] = useState<ActionPlan | null>(null);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 24, y: 26 });
  const [selectionRequest, setSelectionRequest] = useState(0);
  const [sidebarWidth, setSidebarWidth] = useState(DEFAULT_SIDEBAR_WIDTH);
  const [sidebarResizing, setSidebarResizing] = useState(false);

  useEffect(() => {
    void run(async () => {
      apiRef.current = await resolveApi();
      const response = await apiRef.current.get_initial_state();
      applyResponse(response);
    });
  }, []);

  useEffect(() => {
    if (!state || !apiRef.current) return;
    if (filterTimer.current) {
      window.clearTimeout(filterTimer.current);
    }
    filterTimer.current = window.setTimeout(() => {
      void run(async () => {
        const response = await apiRef.current?.set_filter(search, statusFilter);
        if (response) applyResponse(response, false);
      }, false);
    }, 140);
  }, [search, statusFilter]);

  useEffect(() => {
    if (!state?.profiles.length) {
      setSelectedProfile('');
      return;
    }
    if (!state.profiles.some((profile) => profile.name === selectedProfile)) {
      setSelectedProfile(state.profiles[0].name);
    }
  }, [state?.profiles, selectedProfile]);

  useEffect(() => {
    const syncSidebarWidth = () => {
      setSidebarWidth((current) => clampSidebarWidth(current));
    };

    syncSidebarWidth();
    window.addEventListener('resize', syncSidebarWidth);
    return () => {
      window.removeEventListener('resize', syncSidebarWidth);
    };
  }, []);

  useEffect(() => {
    if (!sidebarResizing) return;

    const previousCursor = document.body.style.cursor;
    const previousUserSelect = document.body.style.userSelect;
    document.body.style.cursor = 'col-resize';
    document.body.style.userSelect = 'none';

    return () => {
      document.body.style.cursor = previousCursor;
      document.body.style.userSelect = previousUserSelect;
    };
  }, [sidebarResizing]);

  const nodeMap = useMemo(() => new Map((state?.nodes ?? []).map((node) => [node.unique_id, node])), [state]);
  const rectMap = useMemo(() => new Map((state?.layout?.rects ?? []).map((rect) => [rect.uid, rect])), [state]);
  const selectedUid = selection.uid;
  const selectedPackageKey = selection.packageKey;
  const selectedNode = selectedUid ? nodeMap.get(selectedUid) ?? null : null;
  const selectedPackage = selectedPackageKey
    ? state?.packages.find((item) => item.top_key === selectedPackageKey) ?? null
    : null;
  const relatedUids = useMemo(() => buildRelatedSet(selectedUid, nodeMap, state), [selectedUid, nodeMap, state]);
  const selectedActionTopKey = selectedNode?.top_dir_key ?? selectedPackage?.top_key ?? null;

  function selectPackage(topKey: string, firstUid: string | null = null) {
    setSelection({ packageKey: topKey, uid: firstUid });
    if (firstUid) {
      setSelectionRequest((request) => request + 1);
    }
  }

  function selectNode(uid: string) {
    if (uid === VIRTUAL_SMAPI_UID) {
      setSelection({ packageKey: null, uid });
      setSelectionRequest((request) => request + 1);
      return;
    }

    const node = nodeMap.get(uid);
    if (!node || !state?.packages.some((item) => item.top_key === node.top_dir_key)) {
      setSelection((current) => ({ packageKey: current.packageKey, uid: null }));
      return;
    }

    setSelection({ packageKey: node.top_dir_key, uid });
    setSelectionRequest((request) => request + 1);
  }

  function clearNodeSelection() {
    setSelection((current) => ({ ...current, uid: null }));
  }

  function clampSidebarWidth(width: number) {
    const viewportLimitedMax = window.innerWidth - DETAILS_PANEL_WIDTH - GRAPH_PANEL_MIN_WIDTH - SIDEBAR_RESIZER_WIDTH;
    const maxWidth = Math.max(MIN_SIDEBAR_WIDTH, Math.min(MAX_SIDEBAR_WIDTH, viewportLimitedMax));
    return Math.min(maxWidth, Math.max(MIN_SIDEBAR_WIDTH, width));
  }

  function startSidebarResize(event: React.PointerEvent<HTMLDivElement>) {
    event.preventDefault();
    sidebarResizeRef.current = {
      pointerId: event.pointerId,
      startX: event.clientX,
      startWidth: sidebarWidth
    };
    setSidebarResizing(true);
    event.currentTarget.setPointerCapture(event.pointerId);
  }

  function updateSidebarResize(event: React.PointerEvent<HTMLDivElement>) {
    const current = sidebarResizeRef.current;
    if (!current || current.pointerId !== event.pointerId) return;
    setSidebarWidth(clampSidebarWidth(current.startWidth + event.clientX - current.startX));
  }

  function stopSidebarResize(event?: React.PointerEvent<HTMLDivElement>) {
    if (event && sidebarResizeRef.current && sidebarResizeRef.current.pointerId !== event.pointerId) {
      return;
    }
    sidebarResizeRef.current = null;
    setSidebarResizing(false);
  }

  function resetSidebarWidth() {
    setSidebarWidth(clampSidebarWidth(DEFAULT_SIDEBAR_WIDTH));
  }

  async function run(task: () => Promise<void>, showBusy = true) {
    setError('');
    if (showBusy) setBusy(true);
    try {
      await task();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      if (showBusy) setBusy(false);
    }
  }

  function applyResponse(response: ApiResponse<{ state?: AppState }>, showMessage = true) {
    if (!response.ok) {
      setError(response.error || '操作失败。');
    }
    if (response.state) {
      const nextState = response.state;
      setState(nextState);
      setPathInput(nextState.game_path || pathInput);
      setSearch(nextState.search ?? '');
      setStatusFilter(nextState.status_filter || '全部');

      const visiblePackageKeys = new Set(nextState.packages.map((item) => item.top_key));
      const matchedUids = new Set(nextState.layout?.route?.match_uids ?? nextState.nodes.map((node) => node.unique_id));

      setSelection((current) => {
        if (current.uid === VIRTUAL_SMAPI_UID) {
          return { packageKey: null, uid: current.uid };
        }
        if (current.uid) {
          const nextNode = nextState.nodes.find((node) => node.unique_id === current.uid);
          if (nextNode && matchedUids.has(current.uid) && visiblePackageKeys.has(nextNode.top_dir_key)) {
            return { packageKey: nextNode.top_dir_key, uid: current.uid };
          }
          if (current.packageKey && visiblePackageKeys.has(current.packageKey)) {
            return { packageKey: current.packageKey, uid: null };
          }
          return { packageKey: null, uid: null };
        }
        if (current.packageKey && visiblePackageKeys.has(current.packageKey)) {
          return current;
        }
        return { packageKey: null, uid: null };
      });
    }
    if (showMessage && response.message) {
      setNotice(response.message);
    }
  }

  async function scanCurrentPath() {
    await run(async () => {
      const api = await getApi();
      const response = await api.scan_game_path(pathInput);
      applyResponse(response);
      setSelection({ packageKey: null, uid: null });
    });
  }

  async function browsePath() {
    await run(async () => {
      const api = await getApi();
      const response = await api.choose_game_directory();
      if (!response.ok) {
        setError(response.error || '选择目录失败。');
        return;
      }
      if (response.path) {
        setPathInput(response.path);
        const scanResponse = await api.scan_game_path(response.path);
        applyResponse(scanResponse);
        setSelection({ packageKey: null, uid: null });
      }
    });
  }

  async function previewDisable() {
    if (!selectedActionTopKey) return;
    await previewPlan((await getApi()).plan_disable_top(selectedActionTopKey));
  }

  async function previewEnable() {
    if (!selectedActionTopKey) return;
    await previewPlan((await getApi()).plan_enable_top(selectedActionTopKey));
  }

  async function previewProfile() {
    if (!selectedProfile) return;
    await previewPlan((await getApi()).plan_apply_profile(selectedProfile));
  }

  async function previewPlan(promise: Promise<ApiResponse<{ plan: ActionPlan }>>) {
    await run(async () => {
      const response = await promise;
      if (!response.ok || !response.plan) {
        setError(response.error || '无法生成操作计划。');
        return;
      }
      setPlan(response.plan);
    });
  }

  async function applyPlan() {
    if (!plan || plan.blocked) return;
    await run(async () => {
      const response = await (await getApi()).apply_plan(plan.id);
      setPlan(null);
      applyResponse(response);
    });
  }

  async function saveProfile() {
    const name = profileName.trim();
    if (!name) {
      setError('配置组名称不能为空。');
      return;
    }
    await run(async () => {
      const response = await (await getApi()).save_profile(name);
      setProfileName('');
      applyResponse(response);
    });
  }

  async function getApi() {
    if (!apiRef.current) {
      apiRef.current = await resolveApi();
    }
    return apiRef.current;
  }

  function resetGraph() {
    setZoom(1);
    setPan({ x: 24, y: 26 });
  }

  const hasScan = Boolean(state?.nodes.length);
  const workspaceStyle = { '--sidebar-width': `${sidebarWidth}px` } as CSSProperties;

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="path-field">
          <span className="path-label">游戏目录</span>
          <input value={pathInput} onChange={(event) => setPathInput(event.target.value)} spellCheck={false} />
        </div>
        <IconButton title="选择目录" onClick={browsePath} disabled={busy}>
          <FolderOpen size={18} />
        </IconButton>
        <IconButton title="扫描" onClick={scanCurrentPath} disabled={busy || !pathInput.trim()}>
          <RefreshCcw size={18} />
        </IconButton>
        <div className="topbar-status">
          {busy ? <Loader2 className="spin" size={16} /> : hasScan ? <CheckCircle2 size={16} /> : <AlertTriangle size={16} />}
          <span>{notice || error || '请选择游戏目录。'}</span>
        </div>
      </header>

      <main className="workspace" style={workspaceStyle}>
        <aside className="sidebar">
          <section className="filter-strip">
            <div className="search-box">
              <Search size={15} />
              <input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="搜索名称 / UniqueID / 顶层目录" />
            </div>
            <select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}>
              {(state?.status_filters ?? ['全部']).map((filter) => (
                <option key={filter} value={filter}>
                  {filter}
                </option>
              ))}
            </select>
          </section>

          <div className="package-list">
            {state?.packages.length ? (
              state.packages.map((item) => (
                <PackageRow
                  key={item.top_key}
                  item={item}
                  nodeMap={nodeMap}
                  selected={item.top_key === selectedPackageKey}
                  selectedUid={selectedUid}
                  onSelectPackage={() => selectPackage(item.top_key, item.node_uids[0] ?? null)}
                  onSelectComponent={(uid) => selectNode(uid)}
                />
              ))
            ) : (
              <div className="empty-panel">暂无匹配的模组包。</div>
            )}
          </div>
        </aside>

        <div
          className={`sidebar-resizer ${sidebarResizing ? 'dragging' : ''}`}
          role="separator"
          aria-label="调整左侧模组包列表宽度"
          aria-orientation="vertical"
          aria-valuemin={MIN_SIDEBAR_WIDTH}
          aria-valuemax={MAX_SIDEBAR_WIDTH}
          aria-valuenow={sidebarWidth}
          onPointerDown={startSidebarResize}
          onPointerMove={updateSidebarResize}
          onPointerUp={stopSidebarResize}
          onPointerCancel={stopSidebarResize}
          onLostPointerCapture={() => stopSidebarResize()}
          onDoubleClick={resetSidebarWidth}
        />

        <section className="graph-panel">
          <div className="graph-toolbar">
            <div>
              <strong>依赖路线图</strong>
              <span>{state?.layout?.route?.match_uids.length ?? 0} / {state?.nodes.length ?? 0}</span>
            </div>
            <div className="toolbar-actions">
              <IconButton title="重置视图" onClick={resetGraph}>
                <RotateCcw size={17} />
              </IconButton>
            </div>
          </div>
          <GraphView
            state={state}
            nodeMap={nodeMap}
            rectMap={rectMap}
            selectedUid={selectedUid}
            selectionRequest={selectionRequest}
            relatedUids={relatedUids}
            zoom={zoom}
            pan={pan}
            dragRef={dragRef}
            setZoom={setZoom}
            setPan={setPan}
            selectUid={selectNode}
            clearSelection={clearNodeSelection}
          />
        </section>

        <aside className="details-panel">
          <DetailsPanel
            state={state}
            node={selectedNode}
            selectedUid={selectedUid}
            selectedPackage={selectedPackage}
            nodeMap={nodeMap}
            onDisable={previewDisable}
            onEnable={previewEnable}
          />
          <section className="profiles">
            <h2>配置组</h2>
            <div className="profile-row">
              <input value={profileName} onChange={(event) => setProfileName(event.target.value)} placeholder="配置组名称" />
              <IconButton title="保存配置组" onClick={saveProfile} disabled={!hasScan || busy}>
                <Save size={17} />
              </IconButton>
            </div>
            <div className="profile-row">
              <select value={selectedProfile} onChange={(event) => setSelectedProfile(event.target.value)}>
                {state?.profiles.map((profile) => (
                  <option key={profile.name} value={profile.name}>
                    {profile.name}
                  </option>
                ))}
              </select>
              <IconButton title="预览应用配置组" onClick={previewProfile} disabled={!selectedProfile || busy}>
                <Play size={17} />
              </IconButton>
            </div>
          </section>
        </aside>
      </main>

      {plan ? <PlanDialog plan={plan} onClose={() => setPlan(null)} onApply={applyPlan} busy={busy} /> : null}
      {error ? <Toast kind="error" message={error} onClose={() => setError('')} /> : null}
      {notice && !error ? <Toast kind="notice" message={notice} onClose={() => setNotice('')} /> : null}
    </div>
  );
}

function GraphView({
  state,
  nodeMap,
  rectMap,
  selectedUid,
  selectionRequest,
  relatedUids,
  zoom,
  pan,
  dragRef,
  setZoom,
  setPan,
  selectUid,
  clearSelection
}: {
  state: AppState | null;
  nodeMap: Map<string, ModNode>;
  rectMap: Map<string, GraphRect>;
  selectedUid: string | null;
  selectionRequest: number;
  relatedUids: Set<string>;
  zoom: number;
  pan: { x: number; y: number };
  dragRef: React.MutableRefObject<{ x: number; y: number } | null>;
  setZoom: (zoom: number) => void;
  setPan: (pan: { x: number; y: number }) => void;
  selectUid: (uid: string) => void;
  clearSelection: () => void;
}) {
  const svgRef = useRef<SVGSVGElement | null>(null);
  const latestZoom = useRef(zoom);
  const pointerRef = useRef<{ x: number; y: number; moved: boolean } | null>(null);
  const [smoothPan, setSmoothPan] = useState(false);
  const layout = state?.layout;
  const route = layout?.route;
  const matchSet = new Set(route?.match_uids ?? []);
  const matchActive = Boolean((state?.search ?? '').trim() || (state?.status_filter ?? '全部') !== '全部');
  const virtualUids = new Set(route?.virtual_uids ?? []);

  useEffect(() => {
    latestZoom.current = zoom;
  }, [zoom]);

  useEffect(() => {
    if (!selectedUid) return;
    const selectedRect = rectMap.get(selectedUid);
    const svg = svgRef.current;
    if (!selectedRect || !svg) return;

    const viewport = svg.getBoundingClientRect();
    if (viewport.width <= 0 || viewport.height <= 0) return;

    setSmoothPan(true);
    setPan(centerPanForRect(selectedRect, viewport, latestZoom.current));
  }, [selectedUid, selectionRequest, rectMap, setPan]);

  if (!layout || !route) {
    return <div className="graph-empty">尚未扫描游戏目录。</div>;
  }

  function onPointerMove(event: React.PointerEvent<SVGSVGElement>) {
    if (!dragRef.current) return;
    const dx = event.clientX - dragRef.current.x;
    const dy = event.clientY - dragRef.current.y;
    if (pointerRef.current && (Math.abs(event.clientX - pointerRef.current.x) > 4 || Math.abs(event.clientY - pointerRef.current.y) > 4)) {
      pointerRef.current.moved = true;
    }
    dragRef.current = { x: event.clientX, y: event.clientY };
    setPan({ x: pan.x + dx, y: pan.y + dy });
  }

  function onWheel(event: React.WheelEvent<SVGSVGElement>) {
    event.preventDefault();
    setSmoothPan(false);
    const rect = event.currentTarget.getBoundingClientRect();
    const screenX = event.clientX - rect.left;
    const screenY = event.clientY - rect.top;
    const factor = event.deltaY < 0 ? 1.14 : 1 / 1.14;
    const nextZoom = Math.min(2.4, Math.max(0.45, zoom * factor));
    if (nextZoom === zoom) return;

    const worldX = (screenX - pan.x) / zoom;
    const worldY = (screenY - pan.y) / zoom;
    setZoom(nextZoom);
    setPan({
      x: screenX - worldX * nextZoom,
      y: screenY - worldY * nextZoom
    });
  }

  function nodeOpacity(uid: string) {
    if (uid === selectedUid) return 1;
    const isVirtual = virtualUids.has(uid);
    const matched = isVirtual || !matchActive || matchSet.has(uid);
    const related = !selectedUid || relatedUids.has(uid);
    return matched && related ? 1 : matched ? 0.46 : 0.18;
  }

  return (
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
        <g className="grid-layer">
          {Array.from({ length: 12 }).map((_, index) => (
            <line key={index} x1={index * 180} y1={0} x2={index * 180} y2={Math.max(layout.height, 720)} />
          ))}
        </g>
        {route.edges.map((edge, index) => (
          <GraphEdge
            key={`${edge.source_uid}-${edge.target_uid}-${index}`}
            edge={edge}
            rectMap={rectMap}
            nodeMap={nodeMap}
            emphasized={Boolean(selectedUid) && relatedUids.has(edge.source_uid) && relatedUids.has(edge.target_uid)}
            dimmed={Boolean(selectedUid) && !(relatedUids.has(edge.source_uid) && relatedUids.has(edge.target_uid))}
          />
        ))}
        {layout.rects
          .slice()
          .sort((left, right) => left.x - right.x || left.y - right.y)
          .map((rect) => {
            const node = nodeMap.get(rect.uid);
            const isVirtual = virtualUids.has(rect.uid);
            if (!node && !isVirtual) return null;
            return (
              <GraphNode
                key={rect.uid}
                rect={rect}
                node={node}
                label={route.labels[rect.uid] ?? rect.uid}
                role={route.roles[rect.uid] ?? 'virtual'}
                selected={selectedUid === rect.uid}
                opacity={nodeOpacity(rect.uid)}
                virtual={isVirtual}
                onSelect={() => selectUid(rect.uid)}
              />
            );
          })}
      </g>
    </svg>
  );
}

function GraphEdge({
  edge,
  rectMap,
  nodeMap,
  emphasized,
  dimmed
}: {
  edge: RouteEdge;
  rectMap: Map<string, GraphRect>;
  nodeMap: Map<string, ModNode>;
  emphasized: boolean;
  dimmed: boolean;
}) {
  const sourceRect = rectMap.get(edge.source_uid);
  const targetRect = rectMap.get(edge.target_uid);
  if (!sourceRect || !targetRect) return null;
  const direction = targetRect.center_x >= sourceRect.center_x ? 1 : -1;
  const startX = sourceRect.center_x + direction * EDGE_NODE_CLEARANCE;
  const startY = sourceRect.center_y;
  const endX = targetRect.center_x - direction * EDGE_NODE_CLEARANCE;
  const endY = targetRect.center_y;
  const tone = edgeTone(edge, nodeMap);
  const color = edgeColor(tone);
  const marker = `url(#arrow-${tone})`;
  const opacity = dimmed ? 0.14 : emphasized ? 0.9 : 0.62;
  const strokeWidth = emphasized ? 2.6 : 1.45;
  const handle = Math.max(48, Math.abs(endX - startX) * 0.52);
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

function GraphNode({
  rect,
  node,
  label,
  role,
  selected,
  opacity,
  virtual,
  onSelect
}: {
  rect: GraphRect;
  node?: ModNode;
  label: string;
  role: string;
  selected: boolean;
  opacity: number;
  virtual: boolean;
  onSelect: () => void;
}) {
  const risk = Boolean(node?.missing_required.length || node?.disabled_required.length);
  const disabled = node ? !node.enabled : false;
  const leaf = Boolean(node && node.dependents.length === 0);
  const classes = ['graph-node', role, leaf ? 'leaf' : '', selected ? 'selected' : '', risk ? 'risk' : '', disabled ? 'disabled' : '', virtual ? 'virtual' : '']
    .filter(Boolean)
    .join(' ');
  return (
    <g className={classes} opacity={opacity} data-node="true" onClick={(event) => {
      event.stopPropagation();
      onSelect();
    }}>
      {selected ? <circle className="selection-ring" cx={rect.center_x} cy={rect.center_y} r={25} /> : null}
      <circle className="node-dot" cx={rect.center_x} cy={rect.center_y} r={17} />
      <text x={rect.center_x + 28} y={rect.center_y + 5}>
        {label}
      </text>
      {risk ? <text className="risk-mark" x={rect.center_x - 4} y={rect.center_y + 5}>!</text> : null}
    </g>
  );
}

function DetailsPanel({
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

function PlanDialog({ plan, onClose, onApply, busy }: { plan: ActionPlan; onClose: () => void; onApply: () => void; busy: boolean }) {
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

function PackageRow({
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

function buildPackageExpansion(item: PackageSummary, nodeMap: Map<string, ModNode>) {
  const packageNodeUids = new Set(item.node_uids);
  const requiredPackages = new Map<string, PackageChipItem>();
  const optionalPackages = new Map<string, PackageChipItem>();
  const affectedComponents = new Map<string, PackageChipItem>();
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
        label: depNode.top_dir_actual || depNode.name || dep.unique_id,
        uid: dep.unique_id
      });
    }

    for (const dependentUid of node.dependents) {
      if (packageNodeUids.has(dependentUid)) continue;
      affectedComponents.set(dependentUid, {
        label: nodeLabel(dependentUid, nodeMap),
        uid: dependentUid
      });
    }

    node.missing_required.forEach((ref) => issueItems.set(`missing-required-${ref}`, { label: `缺失必需：${ref}` }));
    node.disabled_required.forEach((ref) => issueItems.set(`disabled-required-${ref}`, { label: `禁用必需：${ref}`, uid: ref }));
    node.missing_optional.forEach((ref) => issueItems.set(`missing-optional-${ref}`, { label: `缺失可选：${ref}` }));
    node.disabled_optional.forEach((ref) => issueItems.set(`disabled-optional-${ref}`, { label: `禁用可选：${ref}`, uid: ref }));
  }

  return {
    requiredPackages: sortChipItems([...requiredPackages.values()]),
    optionalPackages: sortChipItems([...optionalPackages.values()]),
    affectedComponents: sortChipItems([...affectedComponents.values()]),
    issueItems: sortChipItems([...issueItems.values()]),
    componentNodes
  };
}

function nodeLabel(uid: string, nodeMap: Map<string, ModNode>) {
  const node = nodeMap.get(uid);
  return node?.name || uid;
}

function IconButton({ children, title, onClick, disabled = false }: { children: React.ReactNode; title: string; onClick: () => void; disabled?: boolean }) {
  return (
    <button className="icon-button" title={title} aria-label={title} onClick={onClick} disabled={disabled}>
      {children}
    </button>
  );
}

function StatusBadge({ enabled }: { enabled: boolean }) {
  return <span className={`status-badge ${enabled ? 'enabled' : 'disabled'}`}>{enabled ? '启用' : '禁用'}</span>;
}

function InfoRows({ rows }: { rows: [string, string][] }) {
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

function IssueList({ title, values, empty = '', danger = false }: { title: string; values: string[]; empty?: string; danger?: boolean }) {
  return (
    <div className={`issue-list ${danger ? 'danger' : ''}`}>
      <h3>{title}</h3>
      {(values.length ? values : empty ? [empty] : []).map((value) => (
        <span key={value}>{value}</span>
      ))}
    </div>
  );
}

function Toast({ kind, message, onClose }: { kind: 'notice' | 'error'; message: string; onClose: () => void }) {
  return (
    <button className={`toast ${kind}`} onClick={onClose}>
      {message}
    </button>
  );
}

function buildRelatedSet(selectedUid: string | null, nodeMap: Map<string, ModNode>, state: AppState | null) {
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

function componentType(node: ModNode) {
  if (node.has_dll && node.is_content_pack) return '混合包';
  if (node.has_dll) return 'DLL';
  if (node.is_content_pack) return '内容包';
  return '普通内容';
}

function sortLabels(values: string[]) {
  return values.sort((left, right) => left.localeCompare(right, 'zh-Hans-CN', { sensitivity: 'base' }));
}

function sortChipItems(values: PackageChipItem[]) {
  return values.sort((left, right) => left.label.localeCompare(right.label, 'zh-Hans-CN', { sensitivity: 'base' }));
}

type GraphTone = 'green' | 'blue' | 'red' | 'gray';

function edgeTone(edge: RouteEdge, nodeMap: Map<string, ModNode>): GraphTone {
  const sourceNode = nodeMap.get(edge.source_uid);
  const targetNode = nodeMap.get(edge.target_uid);
  if (sourceNode?.enabled === false || targetNode?.enabled === false) return 'gray';
  if (targetNode && isRequiredRiskNode(targetNode)) return 'red';
  if (targetNode && targetNode.dependents.length === 0) return 'blue';
  return 'green';
}

function edgeColor(tone: GraphTone) {
  if (tone === 'blue') return '#4f9ee5';
  if (tone === 'red') return '#e2676d';
  if (tone === 'gray') return '#8995a2';
  return '#53bd89';
}

function isRequiredRiskNode(node: ModNode) {
  return Boolean(node.missing_required.length || node.disabled_required.length);
}

function badgeClass(badge: string) {
  if (badge.includes('风险')) return 'red';
  if (badge.includes('禁用')) return 'gray';
  if (badge.includes('DLL') || badge.includes('主干')) return 'blue';
  if (badge.includes('内容')) return 'green';
  return 'amber';
}
