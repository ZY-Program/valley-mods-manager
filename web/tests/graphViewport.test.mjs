import assert from 'node:assert/strict';
import { readFile, rm, writeFile, mkdtemp } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { pathToFileURL } from 'node:url';
import ts from 'typescript';

async function importGraphViewport() {
  const sourcePath = path.resolve('src/graphViewport.ts');
  const source = await readFile(sourcePath, 'utf8');
  const compiled = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.ES2020,
      target: ts.ScriptTarget.ES2020,
    },
  });
  const tempDir = await mkdtemp(path.join(tmpdir(), 'vmm-graph-viewport-'));
  const outputPath = path.join(tempDir, 'graphViewport.mjs');
  await writeFile(outputPath, compiled.outputText, 'utf8');
  try {
    return await import(`${pathToFileURL(outputPath).href}?${Date.now()}`);
  } finally {
    await rm(tempDir, { recursive: true, force: true });
  }
}

test('centerPanForRect places the selected rect at the viewport center', async () => {
  const { centerPanForRect } = await importGraphViewport();

  const pan = centerPanForRect(
    { center_x: 300, center_y: 160 },
    { width: 1000, height: 700 },
    1.5,
  );

  assert.deepEqual(pan, { x: 50, y: 110 });
});

test('centerPanForRect preserves the current zoom level in the pan calculation', async () => {
  const { centerPanForRect } = await importGraphViewport();

  const pan = centerPanForRect(
    { center_x: 100, center_y: 200 },
    { width: 800, height: 600 },
    0.5,
  );

  assert.deepEqual(pan, { x: 350, y: 200 });
});

test('fitGraphViewForRects anchors content to a stable top-left inset', async () => {
  const { DEFAULT_GRAPH_INSET, FIT_GRAPH_MIN_ZOOM, MIN_GRAPH_ZOOM, fitGraphViewForRects } = await importGraphViewport();
  const rects = [
    { x: 120, y: 80, width: 48, height: 48 },
    { x: 1320, y: 520, width: 48, height: 48 },
  ];

  const view = fitGraphViewForRects(rects, { width: 1000, height: 640 });

  assert.ok(view.zoom >= MIN_GRAPH_ZOOM);
  assert.ok(view.zoom < 0.72);
  assert.equal(FIT_GRAPH_MIN_ZOOM, 0.56);
  assert.equal(MIN_GRAPH_ZOOM, 0.48);
  assert.equal(Math.round(rects[0].x * view.zoom + view.pan.x), DEFAULT_GRAPH_INSET.x);
  assert.equal(Math.round(rects[0].y * view.zoom + view.pan.y), DEFAULT_GRAPH_INSET.y);
});

test('fitGraphViewForRects keeps empty layouts inside the viewport inset', async () => {
  const { DEFAULT_GRAPH_INSET, fitGraphViewForRects } = await importGraphViewport();

  const view = fitGraphViewForRects([], { width: 1000, height: 640 });

  assert.deepEqual(view.pan, { x: DEFAULT_GRAPH_INSET.x, y: DEFAULT_GRAPH_INSET.y });
  assert.equal(view.zoom, 1);
});
