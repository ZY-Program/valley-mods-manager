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
import { resolveApi } from './api';
import { IconButton, PlanDialog, Toast } from './components/CommonUi';
import { DetailsPanel } from './components/DetailsPanel';
import { GraphView } from './components/GraphView';
import { PackageRow } from './components/PackageList';
import { buildRelatedSet, VIRTUAL_SMAPI_UID } from './graphPresentation';
import type { ActionPlan, ApiResponse, AppState, ValleyApi } from './types';

const DEFAULT_SIDEBAR_WIDTH = 350;
const MIN_SIDEBAR_WIDTH = 320;
const MAX_SIDEBAR_WIDTH = 560;
const GRAPH_PANEL_MIN_WIDTH = 420;
const DETAILS_PANEL_WIDTH = 340;
const SIDEBAR_RESIZER_WIDTH = 10;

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
