import assert from 'node:assert/strict';
import { mkdir, readFile, rm, writeFile, mkdtemp } from 'node:fs/promises';
import path from 'node:path';
import test from 'node:test';
import { pathToFileURL } from 'node:url';
import ts from 'typescript';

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
  const outputPath = path.join(tempDir, outputName);
  await writeFile(outputPath, compiled.outputText, 'utf8');
  try {
    return await import(`${pathToFileURL(outputPath).href}?${Date.now()}`);
  } finally {
    await rm(tempDir, { recursive: true, force: true });
  }
}

function appState({ matchUids = ['Core', 'Child'], packages = [{ top_key: 'CorePack' }, { top_key: 'ChildPack' }] } = {}) {
  return {
    nodes: [
      node('Core', 'CorePack', [], ['Child']),
      node('Child', 'ChildPack', ['Core'], []),
    ],
    packages,
    layout: {
      route: {
        match_uids: matchUids,
        virtual_uids: ['__virtual_smapi_route_start__'],
        trunk_roots: ['Core'],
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

test('reconcileSelection keeps a visible selected component and syncs its package', async () => {
  const { reconcileSelection } = await importTsModule('src/hooks/useSelection.ts', 'useSelection.mjs');

  const next = reconcileSelection({ packageKey: 'StalePack', uid: 'Child' }, appState());

  assert.deepEqual(next, { packageKey: 'ChildPack', uid: 'Child' });
});

test('reconcileSelection falls back to the package when selected component is filtered out', async () => {
  const { reconcileSelection } = await importTsModule('src/hooks/useSelection.ts', 'useSelection.mjs');

  const next = reconcileSelection(
    { packageKey: 'ChildPack', uid: 'Child' },
    appState({ matchUids: ['Core'], packages: [{ top_key: 'ChildPack' }] }),
  );

  assert.deepEqual(next, { packageKey: 'ChildPack', uid: null });
});

test('buildRelatedSet includes recursive upstream, downstream, and virtual route start', async () => {
  const { buildRelatedSet } = await importTsModule('src/graphPresentation.ts', 'graphPresentation.mjs');
  const state = appState();
  const nodeMap = new Map(state.nodes.map((item) => [item.unique_id, item]));

  const related = buildRelatedSet('Child', nodeMap, state);

  assert.deepEqual([...related].sort(), ['Child', 'Core', '__virtual_smapi_route_start__'].sort());
});

test('edgeTone reflects disabled and risk states before leaf coloring', async () => {
  const { edgeTone } = await importTsModule('src/graphPresentation.ts', 'graphPresentation.mjs');
  const nodeMap = new Map([
    ['Core', node('Core', 'CorePack')],
    ['Disabled', node('Disabled', 'DisabledPack', [], [], { enabled: false })],
    ['Risk', node('Risk', 'RiskPack', [], [], { missing_required: ['Missing.Required'] })],
    ['Leaf', node('Leaf', 'LeafPack')],
  ]);

  assert.equal(edgeTone({ source_uid: 'Core', target_uid: 'Disabled' }, nodeMap), 'gray');
  assert.equal(edgeTone({ source_uid: 'Core', target_uid: 'Risk' }, nodeMap), 'red');
  assert.equal(edgeTone({ source_uid: 'Core', target_uid: 'Leaf' }, nodeMap), 'blue');
});
