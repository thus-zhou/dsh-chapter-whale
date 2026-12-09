import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync } from 'node:fs';
import { mkdtemp, mkdir, writeFile, rm, readFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { c as createTar } from 'tar';
import { validateTarListing, validateArchiveEntry, extractPackage, verifyInstalled, AUTO_UPDATE_ENABLED, updateAvailable, normalizePath, compareRunDescription } from '../managed-runtime.mjs';

test('lightweight download descriptor matches the current runtime and version', async () => {
  const read = async name => JSON.parse(await readFile(new URL('../' + name, import.meta.url), 'utf8'));
  const [pkg, manifest, spec] = await Promise.all(['package.json', 'runtime-manifest.json', 'runtime-download.json'].map(read));
  // A plugin-only installer patch reuses the identical pinned backend runtime.
  assert.equal(spec.buildId, manifest.buildId);
  assert.match(spec.sha256, /^[a-f0-9]{64}$/);
  assert.ok(Number.isSafeInteger(spec.bytes) && spec.bytes > 0 && spec.bytes <= 512 * 1024 * 1024);
  assert.equal(spec.url, `https://github.com/thus-zhou/dsh-chapter-whale/releases/download/v${manifest.version}/dsh-chapter-whale-runtime-win32-x64-${manifest.version}.tgz`);
});

test('archive entries reject traversal, alternate streams and links before extraction', () => {
  for (const path of ['package/../outside', '/package/a', 'package/a:b', 'package\\a']) {
    assert.throws(() => validateArchiveEntry(path, 'File'), /路径异常/);
  }
  assert.throws(() => validateArchiveEntry('package/link', 'SymbolicLink'), /链接或特殊文件/);
  assert.throws(() => validateArchiveEntry('package/link', 'Link'), /链接或特殊文件/);
});

test('actual UTF-8 archive round trip preserves Chinese directory and file names', async () => {
  const root = await mkdtemp(join(tmpdir(), 'cw-unicode-'));
  try {
    await mkdir(join(root, 'package', '中文目录'), { recursive: true });
    await writeFile(join(root, 'package', '中文目录', '场景.md'), '中文正文', 'utf8');
    const archive = join(root, 'unicode.tgz');
    await createTar({ cwd: root, file: archive, gzip: true, portable: true }, ['package']);
    const output = join(root, 'unpacked');
    await mkdir(output);
    const result = await extractPackage(archive, output);
    assert.ok(result.entries >= 3);
    assert.equal(await readFile(join(output, 'package', '中文目录', '场景.md'), 'utf8'), '中文正文');
  } finally { await rm(root, { recursive: true, force: true }); }
});

test('accepts a normal package listing', () => {
  const listing = [
    'drwxr-xr-x  0 0 0        0 Nov 14 12:00 package/',
    '-rw-r--r--  0 0 0     1024 Nov 14 12:00 package/runtime-manifest.json',
    '-rw-r--r--  0 0 0     2048 Nov 14 12:00 package/backend/manager/app.py',
  ].join('\n');
  assert.equal(validateTarListing(listing), 3);
  assert.equal(validateTarListing('package/a.txt\npackage/b/c.txt'), 2);
});

test('rejects traversal, absolute paths and backslashes', () => {
  assert.throws(() => validateTarListing('package/../evil.txt'), /路径异常/);
  assert.throws(() => validateTarListing('/etc/passwd'), /路径异常/);
  assert.throws(() => validateTarListing('package\\backend\\app.py'), /路径异常/);
  assert.throws(() => validateTarListing('other/package/app.py'), /路径异常/);
});

test('rejects links and special files in the archive', () => {
  assert.throws(
    () => validateTarListing('lrwxrwxrwx  0 0 0 0 Nov 14 12:00 package/python -> /usr/bin/python'),
    /链接或特殊文件/);
  assert.throws(
    () => validateTarListing('hrw-r--r--  0 0 0 0 Nov 14 12:00 package/hard'),
    /链接或特殊文件/);
  assert.throws(() => validateTarListing(''), /目录为空/);
});

test('auto update stays disabled without a signature', () => {
  assert.equal(AUTO_UPDATE_ENABLED, false);
  const state = updateAvailable();
  assert.equal(state.enabled, false);
  assert.match(state.reason, /签名/);
  assert.match(state.reason, /手动/);
});

test('installed files are compared against the manifest', async () => {
  const root = await mkdtemp(join(tmpdir(), 'chw-install-'));
  try {
    await mkdir(join(root, 'manager'), { recursive: true });
    const body = 'print("ok")\n';
    await writeFile(join(root, 'manager', 'app.py'), body);
    const bridge = 'packages/host-dsh/dist/index.js';
    const manifest = { files: {
      'backend/manager/app.py': createHash('sha256').update(body).digest('hex'),
      [bridge]: createHash('sha256').update(await readFile(new URL('../' + bridge, import.meta.url))).digest('hex'),
    } };
    const good = await verifyInstalled(root, manifest, ['manager']);
    assert.equal(good.checked, 2);
    assert.deepEqual(good.mismatched, []);
    assert.deepEqual(good.missing, []);

    await writeFile(join(root, 'manager', 'app.py'), 'print("old")\n');
    const stale = await verifyInstalled(root, manifest, ['manager']);
    assert.deepEqual(stale.mismatched, ['backend/manager/app.py']);

    await rm(join(root, 'manager', 'app.py'));
    const gone = await verifyInstalled(root, manifest, ['manager']);
    assert.deepEqual(gone.missing, ['backend/manager/app.py']);
  } finally {
    await rm(root, { recursive: true, force: true });
  }
});

test('Windows 8.3 short paths match canonical long paths in run description checks', {
  skip: process.platform !== 'win32' || !existsSync('C:\\PROGRA~1') || !existsSync('C:\\Program Files'),
}, () => {
  const shortChild = 'C:\\PROGRA~1\\ChapterWhaleTest\\workspace';
  const longChild = 'C:\\Program Files\\ChapterWhaleTest\\workspace';
  assert.equal(normalizePath(shortChild), normalizePath(longChild));
  const verdict = compareRunDescription(null, { service: 'novel-helper-manager', root: longChild }, shortChild, 18975);
  assert.equal(verdict.ok, true, verdict.message);
});
