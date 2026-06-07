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
