# Package Component Selection Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将左侧“顶层文件夹/模组包”选择和中部“具体组件节点”选择拆开，点击文件夹只展开并显示包级详情，点击组件或依赖图节点才高亮具体节点。

**Architecture:** 主要改动集中在 React 前端 `web/src/App.tsx`。新增 `selectedPackageKey` 作为包级选择状态，保留 `selectedUid` 作为组件级选择状态；左侧列表、依赖图和右侧详情通过这两个状态同步。后端现有 `packages` 和 `nodes` 数据已经足够，本次不改 Python API。

**Tech Stack:** React 18、TypeScript、Vite、pywebview、现有 Python unittest。

---

## 文件结构

- 修改：`web/src/App.tsx`
  - 新增包级选择状态。
  - 改写左侧 `PackageRow` 的点击和展开逻辑。
  - 改写依赖图节点点击和空白点击同步逻辑。
  - 新增包级详情 UI。
  - 保留现有组件级详情 UI。
- 修改：`web/src/styles.css`
  - 新增组件列表、组件选中、包级详情相关样式。
  - 调整现有展开区样式，让“包信息”和“组件列表”清晰区分。
- 不修改：`valley_mods_manager/web_api.py`
  - 现有 `packages[].node_uids`、`packages[].upstream_uids`、`packages[].downstream_uids` 已满足需求。
- 不修改：`web/src/types.ts`
  - 现有 `PackageSummary` 和 `ModNode` 类型已满足需求。

---

### Task 1: 拆分选择状态并校正选择同步

**Files:**
- Modify: `web/src/App.tsx`

- [ ] **Step 1: 新增包级选择状态**

在 `App()` 顶部状态区，保留现有 `selectedUid`，新增 `selectedPackageKey`。

```tsx
const [selectedUid, setSelectedUid] = useState<string | null>(null);
const [selectedPackageKey, setSelectedPackageKey] = useState<string | null>(null);
```

- [ ] **Step 2: 替换 selectedPackage 推导逻辑**

把当前依赖 `selectedNode.top_dir_key` 的 `selectedPackage` 推导改成优先使用 `selectedPackageKey`。

```tsx
const selectedNode = selectedUid ? nodeMap.get(selectedUid) ?? null : null;
const selectedPackage = selectedPackageKey
  ? state?.packages.find((item) => item.top_key === selectedPackageKey) ?? null
  : null;
```

- [ ] **Step 3: 新增选择辅助函数**

在 `run()` 前新增三个辅助函数。`selectPackage()` 只选包；`selectNode()` 选组件并同步包；`clearNodeSelection()` 清空组件但保留包。

```tsx
function selectPackage(topKey: string) {
  setSelectedPackageKey(topKey);
  setSelectedUid(null);
}

function selectNode(uid: string | null) {
  setSelectedUid(uid);
  if (uid) {
    const node = nodeMap.get(uid);
    if (node) {
      setSelectedPackageKey(node.top_dir_key);
    }
    setSelectionRequest((request) => request + 1);
  }
}

function clearNodeSelection() {
  setSelectedUid(null);
}
```

如果文件中已有 `selectUid()`，用上面的 `selectNode()` 替换它的调用点，然后删除旧 `selectUid()`。

- [ ] **Step 4: 修改扫描和浏览后的清空逻辑**

在 `scanCurrentPath()` 和 `browsePath()` 中，原来只调用 `setSelectedUid(null)` 的地方改为同时清空包和组件。

```tsx
setSelectedPackageKey(null);
setSelectedUid(null);
```

- [ ] **Step 5: 修改 applyResponse 的选择状态校正**

在 `applyResponse()` 中，替换当前只检查 `selectedUid` 是否存在的逻辑。新的逻辑：

```tsx
if (response.state) {
  const nextState = response.state;
  setState(nextState);
  setPathInput(nextState.game_path || pathInput);
  setSearch(nextState.search ?? '');
  setStatusFilter(nextState.status_filter || '全部');

  if (selectedUid && selectedUid !== VIRTUAL_SMAPI_UID) {
    const nextNode = nextState.nodes.find((node) => node.unique_id === selectedUid);
    if (nextNode) {
      setSelectedPackageKey(nextNode.top_dir_key);
    } else if (selectedPackageKey && nextState.packages.some((item) => item.top_key === selectedPackageKey)) {
      setSelectedUid(null);
    } else {
      setSelectedUid(null);
      setSelectedPackageKey(null);
    }
  } else if (selectedPackageKey && !nextState.packages.some((item) => item.top_key === selectedPackageKey)) {
    setSelectedPackageKey(null);
  }
}
```

注意：`applyResponse()` 闭包会读取当前 `selectedUid` 和 `selectedPackageKey`。这和现有代码读取 `selectedUid` 的方式一致。

- [ ] **Step 6: 更新预览启用/关闭的目标**

新增当前操作目标，组件选中时使用组件所属包；只选包时使用包 key。

```tsx
const selectedActionTopKey = selectedNode?.top_dir_key ?? selectedPackage?.top_key ?? null;
```

修改 `previewDisable()` 和 `previewEnable()`：

```tsx
async function previewDisable() {
  if (!selectedActionTopKey) return;
  await previewPlan((await getApi()).plan_disable_top(selectedActionTopKey));
}

async function previewEnable() {
  if (!selectedActionTopKey) return;
  await previewPlan((await getApi()).plan_enable_top(selectedActionTopKey));
}
```

- [ ] **Step 7: 运行类型检查，确认中间状态无类型错误**

Run:

```powershell
npm.cmd run typecheck
```

Expected:

```text
> valley-mods-manager-web@1.0.0 typecheck
> tsc --noEmit
```

---

### Task 2: 改造左侧列表为“包行 + 包内组件行”

**Files:**
- Modify: `web/src/App.tsx`
- Modify: `web/src/styles.css`

- [ ] **Step 1: 修改 PackageRow 调用参数**

在左侧 `state.packages.map()` 里，把 `selected` 改成包级选择，把点击包行改成 `selectPackage()`，并传入组件选中信息。

```tsx
<PackageRow
  key={item.top_key}
  item={item}
  nodeMap={nodeMap}
  selected={item.top_key === selectedPackageKey}
  selectedUid={selectedUid}
  onSelectPackage={() => selectPackage(item.top_key)}
  onSelectComponent={(uid) => selectNode(uid)}
/>
```

- [ ] **Step 2: 修改 GraphView 调用参数名**

把 `selectUid={selectUid}` 改成：

```tsx
selectUid={selectNode}
clearSelection={clearNodeSelection}
```

如果 `GraphView` 参数名保持 `selectUid`，内部不需要大改；如果改名为 `selectNode`，同步改参数类型和调用点。

- [ ] **Step 3: 修改 PackageRow props**

把 `PackageRow` 函数签名改成：

```tsx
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
```

- [ ] **Step 4: 保留包摘要，新增组件列表数据**

在 `PackageRow` 内保留现有 `upstream`、`downstream`、`issueRefs`，新增组件对象列表。

```tsx
const componentNodes = item.node_uids
  .map((uid) => nodeMap.get(uid))
  .filter((node): node is ModNode => Boolean(node));
```

- [ ] **Step 5: 修改包行按钮点击**

包行按钮只选择并展开包，不再选代表组件。

```tsx
<button
  className={`package-row ${selected ? 'selected' : ''} ${item.risk_count ? 'risk' : ''} ${!item.enabled ? 'disabled' : ''}`}
  onClick={onSelectPackage}
>
```

- [ ] **Step 6: 替换展开区内容**

在 `{selected ? (...) : null}` 的展开区内，保留包摘要信息，并增加组件列表。展开区结构使用：

```tsx
{selected ? (
  <div className="package-expand">
    <PackageDetailLine label={firstDetail.label} values={firstDetail.values} />
    {secondDetail ? <PackageDetailLine label={secondDetail.label} values={secondDetail.values} danger={Boolean(issueRefs.length)} /> : null}
    <div className="component-list">
      <span className="package-detail-label">包内组件</span>
      {componentNodes.map((node) => (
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
      ))}
    </div>
  </div>
) : null}
```

- [ ] **Step 7: 新增组件列表 CSS**

在 `web/src/styles.css` 的 `.package-expand` 和 `.package-detail-line` 附近新增：

```css
.component-list {
  display: grid;
  gap: 5px;
  min-width: 0;
}

.component-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 8px;
  width: 100%;
  min-height: 26px;
  border: 1px solid rgba(91, 168, 255, 0.24);
  border-radius: 5px;
  background: rgba(54, 129, 204, 0.1);
  color: #cfe2f5;
  padding: 4px 7px;
  text-align: left;
  cursor: pointer;
}

.component-row:hover,
.component-row.selected {
  border-color: rgba(91, 168, 255, 0.55);
  background: rgba(54, 129, 204, 0.22);
}

.component-row.selected {
  box-shadow: inset 3px 0 0 #5ba8ff;
}

.component-row.disabled {
  color: #95a2ae;
  background: rgba(100, 117, 135, 0.1);
  border-color: rgba(100, 117, 135, 0.24);
}

.component-name {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 11px;
  font-weight: 650;
}

.component-meta {
  color: #9fb0c2;
  font-size: 10px;
  white-space: nowrap;
}
```

- [ ] **Step 8: 运行类型检查**

Run:

```powershell
npm.cmd run typecheck
```

Expected: `tsc --noEmit` exits with code 0.

---

### Task 3: 新增右侧包级详情面板

**Files:**
- Modify: `web/src/App.tsx`
- Modify: `web/src/styles.css`

- [ ] **Step 1: 修改 DetailsPanel 调用**

保持 `node={selectedNode}`，确保 `selectedPackage={selectedPackage}` 在只选包时也有值。

```tsx
<DetailsPanel
  state={state}
  node={selectedNode}
  selectedUid={selectedUid}
  selectedPackage={selectedPackage}
  nodeMap={nodeMap}
  onDisable={previewDisable}
  onEnable={previewEnable}
/>
```

- [ ] **Step 2: 修改 DetailsPanel props**

给 `DetailsPanel` 增加 `nodeMap`。

```tsx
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
```

- [ ] **Step 3: 在 DetailsPanel 内添加包级详情分支**

在 `if (!node)` 的概览分支之前插入包级分支。这样只选包时先显示包详情；没有包也没有组件时才显示概览。

```tsx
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
```

- [ ] **Step 4: 确认组件级详情不变**

组件级详情继续使用 `node.dependencies` 和 `node.dependents`。不要把包级依赖混入组件详情。

- [ ] **Step 5: 调整右侧列表样式容量**

如果右侧包内组件很多，现有 `.details-section` 已经 `overflow: auto`。不需要新增滚动容器。只确认 `.issue-list span` 已经 `overflow-wrap: anywhere`，长 UniqueID 不会撑破面板。

- [ ] **Step 6: 运行类型检查**

Run:

```powershell
npm.cmd run typecheck
```

Expected: `tsc --noEmit` exits with code 0.

---

### Task 4: 依赖图点击和清空行为最终校验

**Files:**
- Modify: `web/src/App.tsx`

- [ ] **Step 1: 确认 GraphView 节点点击调用 selectNode**

在 `GraphNode` 渲染处，节点点击继续通过 props 调用选择函数。

```tsx
onSelect={() => selectUid(rect.uid)}
```

这里的 `selectUid` 参数可以保留名称，但父组件传入的是 `selectNode`。

- [ ] **Step 2: 确认图空白点击只清空组件**

`GraphView` 空白点击继续调用 `clearSelection()`，父组件传入 `clearNodeSelection()`。

```tsx
onClick={(event) => {
  if (event.target === event.currentTarget) clearSelection();
}}
```

预期行为：只清空 `selectedUid`，不清空 `selectedPackageKey`。

- [ ] **Step 3: 确认自动居中只在组件选择时触发**

`GraphView` 的自动居中 effect 已经依赖 `selectedUid`：

```tsx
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
```

不用修改。点击包时 `selectedUid` 被清空，所以不会自动居中到代表节点。

- [ ] **Step 4: 运行前端类型检查**

Run:

```powershell
npm.cmd run typecheck
```

Expected: `tsc --noEmit` exits with code 0.

- [ ] **Step 5: 运行 Python 测试**

Run:

```powershell
python -m unittest discover -s tests
```

Expected:

```text
Ran 26 tests

OK
```

---

### Task 5: 本地 UI 验证

**Files:**
- No source edits unless verification exposes a concrete issue.

- [ ] **Step 1: 启动 Vite 开发服务器**

Run:

```powershell
npm.cmd run dev
```

Working directory: `D:\Valley-Mods-Manager\web`

Expected: Vite serves at `http://127.0.0.1:5173`.

- [ ] **Step 2: 用浏览器打开 mock 前端**

Open:

```text
http://127.0.0.1:5173
```

Expected: 如果没有 pywebview API，前端使用 `mockApi`。

- [ ] **Step 3: 验证包点击行为**

Manual check:

- 点击左侧 `Ridgeside Village` 这类多组件包。
- 预期左侧行展开。
- 预期中部依赖图没有具体节点被选中。
- 预期右侧显示包级详情。

- [ ] **Step 4: 验证组件点击行为**

Manual check:

- 点击展开区里的 `Ridgeside Village` 或 `Ridgeside Village Content` 组件。
- 预期中部对应节点高亮并自动居中。
- 预期右侧显示该组件的 UniqueID 和组件级依赖。

- [ ] **Step 5: 验证图节点反向同步**

Manual check:

- 点击中部依赖图中的任意组件节点。
- 预期左侧对应包自动展开。
- 预期展开区内对应组件显示选中。
- 预期右侧显示组件级详情。

- [ ] **Step 6: 验证图空白点击**

Manual check:

- 先选中一个组件。
- 点击图空白处。
- 预期组件高亮消失。
- 预期左侧包仍保持展开和选中。
- 预期右侧回到包级详情。

- [ ] **Step 7: 停止开发服务器**

Stop Vite with `Ctrl+C` in its terminal session.

---

### Task 6: 最终提交

**Files:**
- Modify: `web/src/App.tsx`
- Modify: `web/src/styles.css`

- [ ] **Step 1: 查看改动范围**

Run:

```powershell
git status --short
git diff -- web/src/App.tsx web/src/styles.css
```

Expected: 只包含本功能相关改动。

- [ ] **Step 2: 最终验证**

Run:

```powershell
python -m unittest discover -s tests
npm.cmd run typecheck
```

Expected: 两个命令都通过。

- [ ] **Step 3: 提交代码**

Run:

```powershell
git add web/src/App.tsx web/src/styles.css
git commit -m "feat: separate package and component selection"
```

Expected: 创建一个只包含前端选择交互改造的提交。

---

## 自查清单

- 规格中的“点击文件夹只展开，不高亮节点”由 Task 1、Task 2、Task 4 覆盖。
- 规格中的“点击组件才高亮中部节点”由 Task 2、Task 4 覆盖。
- 规格中的“点击中部节点反向展开左侧文件夹并选中组件”由 Task 1、Task 2、Task 4 覆盖。
- 规格中的“右侧包级详情”由 Task 3 覆盖。
- 规格中的“状态同步规则”由 Task 1 覆盖。
- 后端不需要修改，数据需求由现有 `packages` 和 `nodes` 满足。
