import assert from 'node:assert/strict';
import { mkdir, readFile, rm, writeFile, mkdtemp } from 'node:fs/promises';
import path from 'node:path';
import test from 'node:test';
import { pathToFileURL } from 'node:url';
import ts from 'typescript';

const SOURCE_FILES = ['src/hooks/useSelection.ts', 'src/graphPresentation.ts'];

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

function appState({ matchKeys = ['CorePack', 'ChildPack'], packages } = {}) {
  const pkgs = packages ?? [
    pkgSummary('CorePack', ['Core'], [], ['ChildPack']),
    pkgSummary('ChildPack', ['Child'], ['CorePack'], []),
  ];
  return {
    nodes: [
      node('Core', 'CorePack', [], ['Child']),
      node('Child', 'ChildPack', ['Core'], []),
    ],
    packages: pkgs,
    layout: {
      package_route: {
        match_keys: matchKeys,
        virtual_keys: ['__virtual_smapi_route_start__'],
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
    upstream_uids: [],
    downstream_uids: [],
    required_issue_refs: [],
    optional_issue_refs: [],
    layer: 0,
    inter_upstream_keys: interUpstream,
    inter_downstream_keys: interDownstream,
  };
}

test('reconcileSelection keeps a visible selected package', async () => {
  const { reconcileSelection } = await importTsModule('src/hooks/useSelection.ts', 'hooks/useSelection.mjs');

  const next = reconcileSelection({ packageKey: 'ChildPack' }, appState());

  assert.deepEqual(next, { packageKey: 'ChildPack' });
});

test('reconcileSelection clears selection when package is filtered out', async () => {
  const { reconcileSelection } = await importTsModule('src/hooks/useSelection.ts', 'hooks/useSelection.mjs');

  const next = reconcileSelection(
    { packageKey: 'ChildPack' },
    appState({ matchKeys: ['CorePack'], packages: [pkgSummary('CorePack', ['Core'])] }),
  );

  assert.deepEqual(next, { packageKey: null });
});

test('buildRelatedSet includes recursive upstream and downstream packages', async () => {
  const { buildRelatedSet } = await importTsModule('src/graphPresentation.ts', 'graphPresentation.mjs');
  const state = appState();
  const packages = state.packages;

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
