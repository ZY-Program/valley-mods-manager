import assert from 'node:assert/strict';
import { mkdir, readFile, rm, writeFile, mkdtemp } from 'node:fs/promises';
import path from 'node:path';
import test from 'node:test';
import { pathToFileURL } from 'node:url';
import ts from 'typescript';

const SOURCE_FILES = ['src/hooks/useSelection.ts', 'src/graphPresentation.ts', 'src/packageExpansion.ts'];

async function importTsModule(sourceRelativePath, outputName) {
  const sourcePath = path.resolve(sourceRelativePath);
  const source = await readFile(sourcePath, 'utf8');
  const compiled = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.ES2020,
      target: ts.ScriptTarget.ES2020,
    },
  });
  const cacheRoot = path.resolve('node_modules/.cache');
  await mkdir(cacheRoot, { recursive: true });
  const tempDir = await mkdtemp(path.join(cacheRoot, 'vmm-ts-test-'));

  for (const rel of SOURCE_FILES) {
    const abs = path.resolve(rel);
    const src = await readFile(abs, 'utf8');
    const out = ts.transpileModule(src, {
      compilerOptions: {
        module: ts.ModuleKind.ES2020,
        target: ts.ScriptTarget.ES2020,
      },
    });
    const outName = rel.replace(/^src\//, '').replace(/\.ts$/, '.mjs');
    const outFile = path.join(tempDir, outName);
    await mkdir(path.dirname(outFile), { recursive: true });
    const rewritten = out.outputText.replace(
      /from\s+['"](\.\.[\/][^'"]+)['"]/g,
      (match, p1) => `from '${p1}.mjs'`
    );
    await writeFile(outFile, rewritten, 'utf8');
  }

  const outputPath = path.join(tempDir, outputName);
  try {
    return await import(`${pathToFileURL(outputPath).href}?${Date.now()}`);
  } finally {
    await rm(tempDir, { recursive: true, force: true });
  }
}

function appState({ matchKeys = ['CorePack', 'ChildPack'], packages, graphPackages, virtualKeys = ['__virtual_smapi_route_start__'] } = {}) {
  const pkgs = packages ?? [
    pkgSummary('CorePack', ['Core'], [], ['ChildPack']),
    pkgSummary('ChildPack', ['Child'], ['CorePack'], []),
  ];
  const graphPkgs = graphPackages ?? pkgs;
  return {
    nodes: [
      node('Core', 'CorePack', [], ['Child']),
      node('Child', 'ChildPack', ['Core'], []),
    ],
    packages: pkgs,
    graph_packages: graphPkgs,
    layout: {
      package_route: {
        match_keys: matchKeys,
        virtual_keys: virtualKeys,
        trunk_roots: ['CorePack'],
      },
    },
  };
}

function node(uniqueId, topDirKey, dependencies = [], dependents = [], overrides = {}) {
  return {
    unique_id: uniqueId,
    name: uniqueId,
    top_dir_key: topDirKey,
    enabled: true,
    dependencies: dependencies.map((unique_id) => ({ unique_id })),
    dependents,
    missing_required: [],
    disabled_required: [],
    ...overrides,
  };
}

function pkgSummary(topKey, nodeUids = [], interUpstream = [], interDownstream = []) {
  return {
    top_key: topKey,
    label: topKey,
    enabled: true,
    node_uids: nodeUids,
    matched_uids: nodeUids,
    representative_uid: nodeUids[0] ?? null,
    type_badges: ['DLL'],
    route_badge: '主干',
    risk_count: 0,
    required_issue_refs: [],
    optional_issue_refs: [],
    layer: 0,
    inter_upstream_keys: interUpstream,
    inter_downstream_keys: interDownstream,
  };
}

test('reconcileSelection keeps a visible selected package', async () => {
  const { reconcileSelection } = await importTsModule('src/hooks/useSelection.ts', 'hooks/useSelection.mjs');

  const next = reconcileSelection({ packageKey: 'ChildPack', componentUid: null }, appState());

  assert.deepEqual(next, { packageKey: 'ChildPack', componentUid: null });
});

test('reconcileSelection clears selection when package is filtered out', async () => {
  const { reconcileSelection } = await importTsModule('src/hooks/useSelection.ts', 'hooks/useSelection.mjs');

  const next = reconcileSelection(
    { packageKey: 'ChildPack', componentUid: null },
    appState({
      matchKeys: ['CorePack'],
      packages: [pkgSummary('CorePack', ['Core'])],
      graphPackages: [pkgSummary('CorePack', ['Core'])],
    }),
  );

  assert.deepEqual(next, { packageKey: null, componentUid: null });
});

test('reconcileSelection keeps a graph-visible package filtered out of the sidebar', async () => {
  const { reconcileSelection } = await importTsModule('src/hooks/useSelection.ts', 'hooks/useSelection.mjs');

  const next = reconcileSelection(
    { packageKey: 'ChildPack', componentUid: null },
    appState({
      matchKeys: ['CorePack'],
      packages: [pkgSummary('CorePack', ['Core'])],
      graphPackages: [
        pkgSummary('CorePack', ['Core']),
        { ...pkgSummary('ChildPack', ['Child'], ['CorePack'], []), matched_uids: [] },
      ],
    }),
  );

  assert.deepEqual(next, { packageKey: 'ChildPack', componentUid: null });
});

test('reconcileSelection clears stale virtual SMAPI selection', async () => {
  const { reconcileSelection } = await importTsModule('src/hooks/useSelection.ts', 'hooks/useSelection.mjs');

  const next = reconcileSelection(
    { packageKey: '__virtual_smapi_route_start__', componentUid: null },
    appState({ virtualKeys: [] }),
  );

  assert.deepEqual(next, { packageKey: null, componentUid: null });
});

test('reconcileSelection syncs component selection to its package', async () => {
  const { reconcileSelection } = await importTsModule('src/hooks/useSelection.ts', 'hooks/useSelection.mjs');

  const next = reconcileSelection({ packageKey: null, componentUid: 'Child' }, appState());

  assert.deepEqual(next, { packageKey: 'ChildPack', componentUid: 'Child' });
});

test('buildRelatedSet includes recursive upstream and downstream packages', async () => {
  const { buildRelatedSet } = await importTsModule('src/graphPresentation.ts', 'graphPresentation.mjs');
  const state = appState();
  const packages = state.graph_packages;

  const related = buildRelatedSet('ChildPack', packages, state);

  assert.deepEqual([...related].sort(), ['ChildPack', 'CorePack', '__virtual_smapi_route_start__'].sort());
});

test('edgeTone reflects disabled and risk states before leaf coloring', async () => {
  const { edgeTone } = await importTsModule('src/graphPresentation.ts', 'graphPresentation.mjs');
  const packageMap = new Map([
    ['CorePack', pkgSummary('CorePack', ['Core'])],
    ['DisabledPack', { ...pkgSummary('DisabledPack', ['Disabled']), enabled: false }],
    ['RiskPack', { ...pkgSummary('RiskPack', ['Risk']), risk_count: 1 }],
    ['LeafPack', pkgSummary('LeafPack', ['Leaf'])],
  ]);

  assert.equal(edgeTone({ source_key: 'CorePack', target_key: 'DisabledPack', required: true, kind: 'branch' }, packageMap), 'gray');
  assert.equal(edgeTone({ source_key: 'CorePack', target_key: 'RiskPack', required: true, kind: 'branch' }, packageMap), 'red');
  assert.equal(edgeTone({ source_key: 'CorePack', target_key: 'LeafPack', required: true, kind: 'branch' }, packageMap), 'blue');
});

test('dependentRequirement reflects optional downstream dependencies', async () => {
  const { dependentRequirement } = await importTsModule('src/packageExpansion.ts', 'packageExpansion.mjs');
  const dependent = node('OptionalChild', 'ChildPack', ['Core'], [], {
    dependencies: [{ unique_id: 'Core', required: false }],
  });

  assert.equal(dependentRequirement(dependent, 'Core'), false);
  assert.equal(dependentRequirement(dependent, 'Missing'), true);
});

test('overview summary omits legacy manager status', async () => {
  const source = await readFile(path.resolve('src/components/DetailsPanel.tsx'), 'utf8');
  const legacyLabel = ['Vor', 'tex'].join('');
  const legacySummaryAccess = ['summary', legacyLabel.toLowerCase()].join('.');

  assert.equal(source.includes(legacyLabel), false);
  assert.equal(source.includes(legacySummaryAccess), false);
  assert.equal(source.includes("['SMAPI'"), false);
  assert.equal(source.includes('已检测到'), false);
  assert.equal(source.includes('未检测到'), false);
});

test('status messages stay in the topbar instead of rendering a toast', async () => {
  const source = await readFile(path.resolve('src/App.tsx'), 'utf8');

  assert.match(source, /className=\{statusClassName\}/);
  assert.match(source, /role="status"/);
  assert.match(source, /aria-live="polite"/);
  assert.match(source, /statusTone = busy \? 'busy' : error \? 'error' : notice \? 'success' : hasScan \? 'ready' : 'idle'/);
  assert.match(source, /status-attention/);
  assert.match(source, /请选择游戏目录'/);
  assert.equal(source.includes('请选择游戏目录。'), false);
  assert.equal(source.includes('Toast'), false);
  assert.equal(source.includes('<Toast'), false);
});

test('fixed topbar status messages use compact punctuation-free copy', async () => {
  const appSource = await readFile(path.resolve('src/App.tsx'), 'utf8');
  const apiSource = await readFile(path.resolve('src/api.ts'), 'utf8');
  const serviceSource = await readFile(path.resolve('../valley_mods_manager/service.py'), 'utf8');
  const actionSource = await readFile(path.resolve('../valley_mods_manager/actions.py'), 'utf8');

  assert.match(apiSource, /API 未连接/);
  assert.match(serviceSource, /扫描完成/);
  assert.match(serviceSource, /计划已阻止/);
  assert.match(actionSource, /计划已阻止/);
  assert.match(appSource, /操作失败'/);
  assert.match(appSource, /选择目录失败'/);
  assert.match(appSource, /无法生成操作计划'/);
  assert.match(appSource, /模组方案名称不能为空'/);
  assert.match(appSource, /模组方案/);
  assert.match(apiSource, /Mock 模组方案已保存/);
  assert.match(apiSource, /应用模组方案/);
  assert.equal(appSource.includes('配置组'), false);
  assert.equal(apiSource.includes('配置组'), false);
  assert.equal(apiSource.includes('未连接到桌面 API'), false);
  assert.equal(serviceSource.includes('已扫描 {len(self.scan.nodes)} 个组件'), false);
  assert.equal(serviceSource.includes('{len(self.scan.top_dirs)} 个顶层模组组；'), false);
  assert.equal(serviceSource.includes('操作计划已被阻止，不能应用'), false);
  assert.equal(actionSource.includes('操作计划已被阻止，不能应用'), false);
});

test('topbar status uses semantic pill styles and attention animation', async () => {
  const styles = await readFile(path.resolve('src/styles.css'), 'utf8');

  assert.match(styles, /\.app-shell \{[\s\S]*grid-template-rows: 46px 1fr/);
  assert.match(styles, /\.topbar-status \{[\s\S]*height: 28px/);
  assert.match(styles, /\.topbar-status \{[\s\S]*border-radius: 999px/);
  assert.match(styles, /\.topbar-status\.status-busy/);
  assert.match(styles, /\.topbar-status\.status-error/);
  assert.match(styles, /\.topbar-status\.status-success/);
  assert.match(styles, /\.topbar-status\.status-ready/);
  assert.match(styles, /\.topbar-status\.status-idle/);
  assert.match(styles, /\.topbar-status\.status-attention \{[\s\S]*animation: status-attention 1\.8s ease-out/);
  assert.match(styles, /@keyframes status-attention/);
});

test('graph view omits background grid lines', async () => {
  const source = await readFile(path.resolve('src/components/GraphView.tsx'), 'utf8');

  assert.equal(source.includes('grid-layer'), false);
  assert.equal(source.includes('<line'), false);
});

test('graph view renders a fixed legend for node and edge semantics', async () => {
  const source = await readFile(path.resolve('src/components/GraphView.tsx'), 'utf8');
  const styles = await readFile(path.resolve('src/styles.css'), 'utf8');

  assert.match(source, /<GraphLegend \/>/);
  assert.match(source, /className="graph-legend"/);
  assert.match(source, /包状态/);
  assert.match(source, /上游包/);
  assert.match(source, /下游包/);
  assert.match(source, /禁用包/);
  assert.match(source, /问题包/);
  assert.match(source, /依赖类型/);
  assert.match(source, /必需依赖/);
  assert.match(source, /可选依赖/);
  assert.equal(source.includes('当前选中'), false);
  assert.equal(source.includes('路径颜色'), false);
  assert.equal(source.includes('普通依赖'), false);
  assert.equal(source.includes('指向无下游'), false);
  assert.equal(source.includes('指向风险'), false);
  assert.equal(source.includes('连接禁用'), false);
  assert.equal(source.includes('箭头上游到下游'), false);
  assert.match(styles, /\.graph-stage/);
  assert.match(styles, /\.graph-legend/);
  assert.match(styles, /pointer-events: none/);
  assert.match(styles, /\.legend-node\.risk/);
  assert.match(styles, /\.legend-edge\.optional/);
  assert.match(styles, /\.legend-edge::after/);
  assert.equal(styles.includes('.legend-node.selected'), false);
  assert.equal(styles.includes('.legend-edge.leaf'), false);
  assert.equal(styles.includes('.legend-edge.risk'), false);
  assert.equal(styles.includes('.legend-edge.disabled'), false);
});

test('topbar path field and details panel use unified font scale', async () => {
  const styles = await readFile(path.resolve('src/styles.css'), 'utf8');

  assert.match(styles, /\.app-shell \{[\s\S]*grid-template-rows: 46px 1fr/);
  assert.match(styles, /\.topbar \{[\s\S]*padding: 6px 12px/);
  assert.match(styles, /\.path-field \{[\s\S]*flex: 1/);
  assert.equal(styles.includes('max-width: clamp(520px, 58vw, 1120px)'), false);
  assert.match(styles, /--font-micro: 10px/);
  assert.match(styles, /--font-small: 12px/);
  assert.match(styles, /--font-body: 13px/);
  assert.match(styles, /--font-title: 15px/);
  assert.equal(/font-size:\s*(?:10|11|12|13|14|15|16|17)px/.test(styles), false);
  assert.match(styles, /\.path-label \{[\s\S]*font-size: var\(--font-small\)/);
  assert.match(styles, /\.package-detail-label \{[\s\S]*font-size: var\(--font-micro\)/);
  assert.match(styles, /\.package-chip \{[\s\S]*font-size: var\(--font-micro\)/);
  assert.match(styles, /\.component-row \{[\s\S]*gap: 6px/);
  assert.match(styles, /\.component-row \{[\s\S]*grid-template-columns: minmax\(0, 1fr\)/);
  assert.match(styles, /\.component-row \{[\s\S]*width: 85%/);
  assert.match(styles, /\.component-row \{[\s\S]*max-width: 100%/);
  assert.match(styles, /\.component-row \{[\s\S]*min-height: 24px/);
  assert.match(styles, /\.component-row \{[\s\S]*padding: 3px 7px/);
  assert.equal(styles.includes('.component-meta'), false);
  assert.match(styles, /\.component-name \{[\s\S]*font-size: var\(--font-small\)/);
  assert.match(styles, /\.issue-chip \{[\s\S]*font-size: var\(--font-small\)/);
  assert.match(styles, /\.path-field input[\s\S]*height: 28px/);
  assert.match(styles, /\.path-field input[\s\S]*font-size: var\(--font-body\)/);
  assert.match(styles, /\.details-section \{[\s\S]*font-size: var\(--font-small\)/);
  assert.match(styles, /\.details-section h2 \{[\s\S]*font-size: var\(--font-title\)/);
  assert.match(styles, /\.info-rows dd[\s\S]*font-size: var\(--font-small\)/);
  assert.match(styles, /\.graph-node text \{[\s\S]*font-size: var\(--font-body\)/);
  assert.match(styles, /\.modal-title h2 \{[\s\S]*font-size: var\(--font-title\)/);
});

test('single-component packages cannot drill into component detail from the sidebar', async () => {
  const source = await readFile(path.resolve('src/components/PackageList.tsx'), 'utf8');

  assert.match(source, /const canSelectComponents = componentCount > 1/);
  assert.match(source, /disabled=\{!canSelectComponents\}/);
  assert.match(source, /if \(canSelectComponents\) onSelectComponent/);
  assert.equal(source.includes('component-meta'), false);
  assert.equal(source.includes('componentType(node)'), false);
});

test('graph selection scrolls the sidebar package row into view', async () => {
  const source = await readFile(path.resolve('src/App.tsx'), 'utf8');

  assert.match(source, /packageRowRefs/);
  assert.match(source, /scrollIntoView/);
  assert.match(source, /block: 'nearest'/);
});

test('details panel uses a compact state switch', async () => {
  const source = await readFile(path.resolve('src/components/DetailsPanel.tsx'), 'utf8');
  const styles = await readFile(path.resolve('src/styles.css'), 'utf8');
  const oldDisableLabel = ['预览', '关闭'].join('');
  const oldEnableLabel = ['预览', '启用'].join('');

  assert.equal(source.includes(oldDisableLabel), false);
  assert.equal(source.includes(oldEnableLabel), false);
  assert.equal(source.includes('PreviewStateSwitch'), false);
  assert.equal(source.includes('preview-state'), false);
  assert.equal(source.includes('仅预览，不直接执行'), false);
  assert.match(source, /function StateSwitch/);
  assert.equal([...source.matchAll(/<StateSwitch/g)].length, 1);
  assert.match(source, /<StateSwitch enabled=\{selectedPackage\.enabled\}/);
  assert.equal(source.includes('<StateSwitch enabled={node.enabled}'), false);
  assert.match(source, /<StatusBadge enabled=\{node\.enabled\}/);
  assert.match(source, /onClick=\{enabled \? onDisable : undefined\}/);
  assert.match(source, /onClick=\{enabled \? undefined : onEnable\}/);
  assert.match(source, /disabled=\{!enabled\}/);
  assert.match(source, /disabled=\{enabled\}/);
  assert.match(styles, /\.detail-state-row/);
  assert.equal(styles.includes('preview-state'), false);
  assert.match(styles, /\.state-switch \{[\s\S]*width: 132px/);
  assert.match(styles, /\.state-switch \{[\s\S]*height: 26px/);
  assert.match(styles, /\.state-option/);
  assert.equal(styles.includes('detail-action-button'), false);
});
