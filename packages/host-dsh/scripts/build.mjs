#!/usr/bin/env node
/** 构建 DSH 宿主适配；workbench dist 作为外部依赖，避免第二套 React。 */
import { build } from 'esbuild';
import { mkdir, stat } from 'node:fs/promises';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, '..');
const out = join(root, 'dist', 'index.js');
await mkdir(join(root, 'dist'), { recursive: true });

await build({
  absWorkingDir: root,
  entryPoints: ['src/index.ts'],
  outfile: out,
  bundle: true,
  format: 'esm',
  platform: 'node',
  target: ['node20'],
  sourcemap: false,
  legalComments: 'none',
  logLevel: 'info',
  external: ['../../workbench/dist/workbench.js', 'node:crypto'],
});

const info = await stat(out);
console.log(`dist/index.js: ${(info.size / 1024).toFixed(1)} KiB`);
