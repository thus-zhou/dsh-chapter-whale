#!/usr/bin/env node
/**
 * 构建单一 ESM 产物：dist/workbench.js + dist/workbench.css。
 * React 与 React DOM 打进产物，避免 DSH 与桌面宿主出现两套 hooks。
 */
import { build } from 'esbuild';
import { copyFile, rm, stat } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, '..');
const dist = join(root, 'dist');

await rm(dist, { recursive: true, force: true });
await build({
  absWorkingDir: root,
  entryPoints: ['src/index.tsx'],
  outfile: join(dist, 'workbench.js'),
  bundle: true,
  format: 'esm',
  platform: 'browser',
  target: ['es2020'],
  jsx: 'automatic',
  minify: false,
  sourcemap: false,
  legalComments: 'none',
  charset: 'utf8',
  logLevel: 'info',
  define: {
    'process.env.NODE_ENV': '"production"',
  },
  loader: {
    '.css': 'css',
  },
});

for (const file of ['workbench.js', 'workbench.css']) {
  const info = await stat(join(dist, file));
  console.log(`${file}: ${(info.size / 1024).toFixed(1)} KiB`);
}
await copyFile(join(root, 'index.html'), join(dist, 'index.html'));
console.log('index.html: standalone host page');
