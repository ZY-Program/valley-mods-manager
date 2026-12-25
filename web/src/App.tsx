import {
  AlertTriangle,
  CheckCircle2,
  FolderOpen,
  Loader2,
  Play,
  RefreshCcw,
  RotateCcw,
  Save,
  Search,
} from 'lucide-react';
import { useEffect, useMemo, useRef, useState, type CSSProperties } from 'react';
import { resolveClient, type ValleyClient } from './api';
import { IconButton, PlanDialog } from './components/CommonUi';
import { DetailsPanel } from './components/DetailsPanel';
import { GraphView } from './components/GraphView';
import { PackageRow } from './components/PackageList';
import { buildRelatedSet } from './graphPresentation';
import { useSelection } from './hooks/useSelection';
import type { ActionPlan, ApiResponse, AppState } from './types';

const DEFAULT_SIDEBAR_WIDTH = 360;
const MIN_SIDEBAR_WIDTH = 320;
const MAX_SIDEBAR_WIDTH = 540;
const GRAPH_PANEL_MIN_WIDTH = 560;
const DETAILS_PANEL_RESERVED_WIDTH = 400;
const SIDEBAR_RESIZER_WIDTH = 8;

export default function App() {
  const clientRef = useRef<ValleyClient | null>(null);
  const filterTimer = useRef<number | null>(null);
  const dragRef = useRef<{ x: number; y: number } | null>(null);
  const sidebarResizeRef = useRef<{ pointerId: number; startX: number; startWidth: number } | null>(null);
  const packageRowRefs = useRef<Map<string, HTMLDivElement>>(new Map());
  const [state, setState] = useState<AppState | null>(null);
  const [pathInput, setPathInput] = useState('');
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('全部');
  const [selectedScheme, setSelectedScheme] = useState('');
  const [schemeName, setSchemeName] = useState('');
  const [plan, setPlan] = useState<ActionPlan | null>(null);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 24, y: 26 });
  const [graphResetRequest, setGraphResetRequest] = useState(0);
  const [sidebarWidth, setSidebarWidth] = useState(DEFAULT_SIDEBAR_WIDTH);
  const [sidebarResizing, setSidebarResizing] = useState(false);

  useEffect(() => {
    void run(async () => {
      clientRef.current = await resolveClient();
      const response = await clientRef.current.loadApp();
      applyResponse(response);
      resetGraph();
    });
  }, []);

  useEffect(() => {
    if (!state || !clientRef.current) return;
    if (filterTimer.current) {
      window.clearTimeout(filterTimer.current);
    }
    filterTimer.current = window.setTimeout(() => {
      void run(async () => {
        const response = await clientRef.current?.setViewOptions(search, statusFilter);
        if (response) applyResponse(response, false);
      }, false);
    }, 140);
  }, [search, statusFilter]);

  useEffect(() => {
    if (!state?.schemes.length) {
      setSelectedScheme('');
      return;
    }
    if (!state.schemes.some((scheme) => scheme.name === selectedScheme)) {
      setSelectedScheme(state.schemes[0].name);
    }
  }, [state?.schemes, selectedScheme]);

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
  const graphPackages = state?.graph_packages ?? state?.packages ?? [];
  const packageMap = useMemo(() => new Map(graphPackages.map((pkg) => [pkg.top_key, pkg])), [graphPackages]);
  const rectMap = useMemo(() => new Map((state?.layout?.rects ?? []).map((rect) => [rect.uid, rect])), [state]);
  const {
    selectedPackageKey,
    selectedPackage,
    selectedComponentUid,
    selectedComponent,
    selectedActionTopKey,
    selectionRequest,
    selectPackage,
    selectComponent,
    clearComponentSelection,
    clearSelection
  } = useSelection(state);
  const relatedKeys = useMemo(() => buildRelatedSet(selectedPackageKey, graphPackages, state), [selectedPackageKey, graphPackages, state]);

  useEffect(() => {
    if (!selectedPackageKey) return;
    packageRowRefs.current.get(selectedPackageKey)?.scrollIntoView({
      block: 'nearest',
      behavior: 'smooth',
    });
  }, [selectedPackageKey, state?.packages]);

  function clampSidebarWidth(width: number) {
    const viewportLimitedMax = window.innerWidth - DETAILS_PANEL_RESERVED_WIDTH - GRAPH_PANEL_MIN_WIDTH - SIDEBAR_RESIZER_WIDTH;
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
      setError(response.error || '操作失败');
    }
    if (response.state) {
      const nextState = response.state;
      setState(nextState);
      setPathInput(nextState.game_path || pathInput);
      setSearch(nextState.search ?? '');
      setStatusFilter(nextState.status_filter || '全部');

    }
    if (showMessage && response.message) {
      setNotice(response.message);
    }
  }

  async function scanCurrentPath() {
    await run(async () => {
      const client = await getClient();
      const response = await client.scanGame(pathInput);
      applyResponse(response);
      resetGraph();
      clearSelection();
    });
  }

  async function browsePath() {
    await run(async () => {
      const client = await getClient();
      const response = await client.chooseGameDirectory();
      if (!response.ok) {
        setError(response.error || '选择目录失败');
        return;
      }
      if (response.path) {
        setPathInput(response.path);
        const scanResponse = await client.scanGame(response.path);
        applyResponse(scanResponse);
        resetGraph();
        clearSelection();
      }
    });
  }

  async function previewDisable() {
    if (!selectedActionTopKey) return;
    await previewPlan((await getClient()).previewDisableTop(selectedActionTopKey));
  }

  async function previewEnable() {
    if (!selectedActionTopKey) return;
    await previewPlan((await getClient()).previewEnableTop(selectedActionTopKey));
  }

  async function previewScheme() {
    if (!selectedScheme) return;
    await previewPlan((await getClient()).previewApplyScheme(selectedScheme));
  }

  async function previewPlan(promise: Promise<ApiResponse<{ plan: ActionPlan }>>) {
    await run(async () => {
      const response = await promise;
      if (!response.ok || !response.plan) {
        setError(response.error || '无法生成操作计划');
        return;
      }
      setPlan(response.plan);
    });
  }

  async function applyPlan() {
    if (!plan || plan.blocked) return;
    await run(async () => {
      const response = await (await getClient()).applyPlan(plan.id);
      setPlan(null);
      applyResponse(response);
    });
  }

  async function saveScheme() {
    const name = schemeName.trim();
    if (!name) {
      setError('模组方案名称不能为空');
      return;
    }
    await run(async () => {
      const response = await (await getClient()).saveScheme(name);
      setSchemeName('');
      applyResponse(response);
    });
  }

  async function getClient() {
    if (!clientRef.current) {
      clientRef.current = await resolveClient();
    }
    return clientRef.current;
  }

  function resetGraph() {
    setGraphResetRequest((current) => current + 1);
  }

  const hasScan = Boolean(state?.total_package_count);
  const statusTone = busy ? 'busy' : error ? 'error' : notice ? 'success' : hasScan ? 'ready' : 'idle';
  const statusMessage = busy ? '处理中' : error || notice || (hasScan ? '已准备就绪' : '请选择游戏目录');
  const statusNeedsAttention = statusTone === 'error' || statusTone === 'success';
  const statusClassName = `topbar-status status-${statusTone}${statusNeedsAttention ? ' status-attention' : ''}`;
  const statusKey = statusNeedsAttention ? `${statusTone}:${statusMessage}` : statusTone;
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
        <div key={statusKey} className={statusClassName} role="status" aria-live="polite">
          {statusTone === 'busy' ? (
            <Loader2 className="spin" size={16} />
          ) : statusTone === 'error' || statusTone === 'idle' ? (
            <AlertTriangle size={16} />
          ) : (
            <CheckCircle2 size={16} />
          )}
          <span>{statusMessage}</span>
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
                  selectedComponentUid={selectedComponentUid}
                  rowRef={(element) => {
                    if (element) {
                      packageRowRefs.current.set(item.top_key, element);
                    } else {
                      packageRowRefs.current.delete(item.top_key);
                    }
                  }}
                  onSelectPackage={() => {
                    if (item.top_key === selectedPackageKey && !selectedComponentUid) {
                      clearSelection();
                    } else {
                      selectPackage(item.top_key);
                    }
                  }}
                  onSelectComponent={selectComponent}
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
              <span>{state?.layout?.package_route?.match_keys.length ?? 0} / {state?.total_package_count ?? 0}</span>
            </div>
            <div className="toolbar-actions">
              <IconButton title="重置视图" onClick={resetGraph}>
                <RotateCcw size={17} />
              </IconButton>
            </div>
          </div>
          <GraphView
            state={state}
            packageMap={packageMap}
            rectMap={rectMap}
            selectedKey={selectedPackageKey}
            selectionRequest={selectionRequest}
            viewResetRequest={graphResetRequest}
            relatedKeys={relatedKeys}
            zoom={zoom}
            pan={pan}
            dragRef={dragRef}
            setZoom={setZoom}
            setPan={setPan}
            selectPackage={selectPackage}
            clearSelection={clearSelection}
          />
        </section>

        <aside className="details-panel">
          <DetailsPanel
            state={state}
            selectedPackageKey={selectedPackageKey}
            selectedPackage={selectedPackage}
            selectedComponentUid={selectedComponentUid}
            selectedComponent={selectedComponent}
            nodeMap={nodeMap}
            onSelectComponent={selectComponent}
            onClearComponent={clearComponentSelection}
            onDisable={previewDisable}
            onEnable={previewEnable}
          />
          <section className="schemes">
            <h2>模组方案</h2>
            <div className="scheme-row">
              <input value={schemeName} onChange={(event) => setSchemeName(event.target.value)} placeholder="模组方案名称" />
              <IconButton title="保存模组方案" onClick={saveScheme} disabled={!hasScan || busy}>
                <Save size={17} />
              </IconButton>
            </div>
            <div className="scheme-row">
              <select value={selectedScheme} onChange={(event) => setSelectedScheme(event.target.value)}>
                {state?.schemes.map((scheme) => (
                  <option key={scheme.name} value={scheme.name}>
                    {scheme.name}
                  </option>
                ))}
              </select>
              <IconButton title="预览应用模组方案" onClick={previewScheme} disabled={!selectedScheme || busy}>
                <Play size={17} />
              </IconButton>
            </div>
          </section>
        </aside>
      </main>

      {plan ? <PlanDialog plan={plan} onClose={() => setPlan(null)} onApply={applyPlan} busy={busy} /> : null}
    </div>
  );
}
