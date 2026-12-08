// P02 负例：清单与真实分发字节必须互相印证，任何一处偏差都要非零退出。
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdir, mkdtemp, writeFile, readFile, rm, appendFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';

const REPO = fileURLToPath(new URL('..', import.meta.url));
const CHECKER = join(REPO, 'scripts', 'check-release.mjs');
const VERSION = '0.6.0';
const sha = (buffer) => createHash('sha256').update(buffer).digest('hex');
// Runtime manifest buildId is Python's sha256(json.dumps(files, sort_keys=True)).
// These fixture keys/values are ASCII, so JSON.stringify matches Python's
// quoted strings; only the separators and key order differ from JSON.stringify.
const pyBuildId = (files) => sha(Buffer.from('{' + Object.keys(files).sort()
  .map((name) => `${JSON.stringify(name)}: ${JSON.stringify(files[name])}`).join(', ') + '}'));

const SOURCES = {
  'deploy/macos/requirements-macos.txt': `fastapi==0.141.1 --hash=sha256:${'a'.repeat(64)}\n`,
  'packages/host-dsh/dist/index.js': 'export {};\n',
  ...Object.fromEntries(['cw_core', 'cw_domain', 'cw_app', 'cw_adapters', 'cw_migrate']
    .map(name => [`backend/${name}/__init__.py`, '\n'])),
  'backend/manager/app.py': 'print("manager")\n',
  'backend/integration/writer_runner.py': 'print("writer")\n',
  'backend/integration/__init__.py': '\n',
  'backend/fanqie_auto_publish/publication_safety.py': 'print("safety")\n',
  'backend/webnovel-writer/skill.md': '# skill\n',
};

async function makePackage() {
  const root = await mkdtemp(join(REPO, 'test', 'release-'));
  for (const [name, body] of Object.entries(SOURCES)) {
    const path = join(root, ...name.split('/'));
    await mkdir(join(path, '..'), { recursive: true });
    await writeFile(path, body);
  }
  const files = Object.fromEntries(Object.entries(SOURCES).map(([name, body]) => [name, sha(Buffer.from(body))]));
  // 薄源码检出不带 runtime，但清单里仍然要有它（跳过磁盘检查，不跳过清单项）。
  files['runtime/python/python.exe'] = sha(Buffer.from('interpreter'));
  await writeFile(join(root, 'runtime-manifest.json'), JSON.stringify({
    version: VERSION, packageVersion: VERSION, buildId: pyBuildId(files), files,
  }, null, 2));
  await writeFile(join(root, 'package.json'), JSON.stringify({ name: 'dsh-chapter-whale', version: VERSION, license: 'GPL-3.0-only' }));
  await writeFile(join(root, 'runtime-download.json'), JSON.stringify({
    url: `https://github.com/thus-zhou/dsh-chapter-whale/releases/download/v${VERSION}/dsh-chapter-whale-runtime-win32-x64-${VERSION}.tgz`,
    bytes: 1234, sha256: 'a'.repeat(64), buildId: pyBuildId(files),
  }));
  return root;
}

function run(root, extra = []) {
  const result = spawnSync(process.execPath, [CHECKER, '--root', root, ...extra], { encoding: 'utf8' });
  return { code: result.status, out: `${result.stdout}${result.stderr}` };
}

async function withPackage(worker) {
  const root = await makePackage();
  try { return await worker(root); } finally { await rm(root, { recursive: true, force: true }); }
}

test('P02 干净薄检出的清单一致性校验通过', async () => {
  await withPackage(async (root) => {
    const result = run(root, ['--local']);
    assert.equal(result.code, 0, result.out);
    assert.match(result.out, /发行清单校验通过/);
    // 非 --local 时 private 才有意义；这里断言 --local 也能通过同一份清单
    const json = join(root, 'report.json');
    const second = run(root, ['--local', '--json', json]);
    assert.equal(second.code, 0, second.out);
    const report = JSON.parse(await readFile(json, 'utf8'));
    assert.equal(report.errors, 0);
    assert.ok(report.skippedRuntime >= 1);
  });
});

test('P02 改一个受管源码字节立刻非零退出', async () => {
  await withPackage(async (root) => {
    await appendFile(join(root, 'backend', 'manager', 'app.py'), '# tampered\n');
    const result = run(root, ['--local']);
    assert.equal(result.code, 1);
    assert.match(result.out, /哈希不符：backend\/manager\/app\.py/);
  });
});

test('P02 清单列了磁盘上没有的文件必须失败', async () => {
  await withPackage(async (root) => {
    const manifest = JSON.parse(await readFile(join(root, 'runtime-manifest.json'), 'utf8'));
    manifest.files['backend/vendor/missing_module.py'] = 'b'.repeat(64);
    await writeFile(join(root, 'runtime-manifest.json'), JSON.stringify(manifest, null, 2));
    const result = run(root, ['--local']);
    assert.equal(result.code, 1);
    assert.match(result.out, /缺失：backend\/vendor\/missing_module\.py/);
  });
});

test('P02 禁止残留已退役的 OFM 产物与硬编码云凭据', async () => {
  await withPackage(async (root) => {
    const ofmDir = join(root, 'backend', 'vendor', 'our-free-model-source', 'src');
    await mkdir(ofmDir, { recursive: true });
    await writeFile(join(ofmDir, 'index.js'), 'export default {};\n');
    const result = run(root, ['--local']);
    assert.equal(result.code, 1);
    assert.match(result.out, /已退役 OFM 产物/);
  });

  await withPackage(async (root) => {
    await writeFile(
      join(root, 'backend', 'integration', 'leaked.js'),
      "const cfg = { accessKeySecret: 'fakeSecretLiteral1234567890' };\n",
    );
    const result = run(root, ['--local']);
    assert.equal(result.code, 1);
    assert.match(result.out, /疑似硬编码第三方云凭据/);
  });
});

test('P02 下载描述 buildId 与清单不一致必须失败', async () => {
  await withPackage(async (root) => {
    const spec = JSON.parse(await readFile(join(root, 'runtime-download.json'), 'utf8'));
    spec.buildId = 'c'.repeat(64);
    await writeFile(join(root, 'runtime-download.json'), JSON.stringify(spec));
    const result = run(root, ['--local']);
    assert.equal(result.code, 1);
    assert.match(result.out, /buildId 与发行清单不一致/);
  });
});

test('P02 下载描述 URL 必须是本版本的完整包名', async () => {
  await withPackage(async (root) => {
    const spec = JSON.parse(await readFile(join(root, 'runtime-download.json'), 'utf8'));
    spec.url = spec.url.replace('runtime-win32-x64-', '');
    await writeFile(join(root, 'runtime-download.json'), JSON.stringify(spec));
    const result = run(root, ['--local']);
    assert.equal(result.code, 1);
    assert.match(result.out, /URL 与版本不符/);
  });
});

test('P02 清单哈希覆盖 CRLF 字节时必须失败（同提交在 autocrlf 机器上会失配）', async () => {
  await withPackage(async (root) => {
    const path = join(root, 'backend', 'integration', '__init__.py');
    const crlf = Buffer.from('import os\r\nimport sys\r\n');
    await writeFile(path, crlf);
    const manifest = JSON.parse(await readFile(join(root, 'runtime-manifest.json'), 'utf8'));
    manifest.files['backend/integration/__init__.py'] = sha(crlf);
    await writeFile(join(root, 'runtime-manifest.json'), JSON.stringify(manifest, null, 2));
    const result = run(root, ['--local']);
    assert.equal(result.code, 1);
    assert.match(result.out, /CRLF/);
  });
});

test('P02 后端混入本机状态目录必须失败', async () => {
  await withPackage(async (root) => {
    await mkdir(join(root, 'backend', 'integration_data'), { recursive: true });
    await writeFile(join(root, 'backend', 'integration_data', 'state.json'), '{}');
    const result = run(root, ['--local']);
    assert.equal(result.code, 1);
    assert.match(result.out, /混入本地状态：backend\/integration_data/);
  });
});

test('P02 清单混入作者数据必须失败', async () => {
  await withPackage(async (root) => {
    const path = join(root, 'backend', 'books', '潮汐钟', 'chapters.json');
    await mkdir(join(path, '..'), { recursive: true });
    await writeFile(path, '{}');
    const manifest = JSON.parse(await readFile(join(root, 'runtime-manifest.json'), 'utf8'));
    manifest.files['backend/books/潮汐钟/chapters.json'] = sha(Buffer.from('{}'));
    await writeFile(join(root, 'runtime-manifest.json'), JSON.stringify(manifest, null, 2));
    const result = run(root, ['--local']);
    assert.equal(result.code, 1);
    assert.match(result.out, /不应分发/);
  });
});

test('P02 private 包只在非 --local 时被拒绝', async () => {
  await withPackage(async (root) => {
    const pkg = JSON.parse(await readFile(join(root, 'package.json'), 'utf8'));
    pkg.private = true;
    await writeFile(join(root, 'package.json'), JSON.stringify(pkg));
    assert.equal(run(root, ['--local']).code, 0);
    const strict = run(root);
    assert.equal(strict.code, 1);
    assert.match(strict.out, /private/);
  });
});

test('P02 插件补丁版复用上一版 runtime-manifest 时通过校验', async () => {
  await withPackage(async (root) => {
    const pkg = JSON.parse(await readFile(join(root, 'package.json'), 'utf8'));
    pkg.version = '0.7.1';
    pkg.dsh = { bundle: { platforms: ['win32', 'darwin'] } };
    await writeFile(join(root, 'package.json'), JSON.stringify(pkg));
    const manifest = JSON.parse(await readFile(join(root, 'runtime-manifest.json'), 'utf8'));
    manifest.version = '0.7.0';
    manifest.packageVersion = pkg.version;
    await writeFile(join(root, 'runtime-manifest.json'), JSON.stringify(manifest, null, 2));
    await writeFile(join(root, 'runtime-download.json'), JSON.stringify({
      url: 'https://github.com/thus-zhou/dsh-chapter-whale/releases/download/v0.7.0/dsh-chapter-whale-runtime-win32-x64-0.7.0.tgz',
      bytes: 1234, sha256: 'a'.repeat(64), buildId: manifest.buildId,
    }));
    await mkdir(join(root, 'deploy', 'macos'), { recursive: true });
    await writeFile(join(root, 'deploy', 'macos', 'requirements-macos.txt'), 'fastapi>=0.115\n');
    const unlocked = run(root, ['--local']);
    assert.notEqual(unlocked.code, 0);
    assert.match(unlocked.out, /macOS 依赖必须锁定版本/);
    await writeFile(join(root, 'deploy', 'macos', 'requirements-macos.txt'),
      `fastapi==0.141.1 --hash=sha256:${'a'.repeat(64)}\n`);
    const result = run(root, ['--local']);
    assert.equal(result.code, 0, result.out);
  });
});

test('P02 package.json 声明的根入口缺失时 check-release/prepublishOnly 必须非零 (D-RG1)', async () => {
  const real = JSON.parse(await readFile(join(REPO, 'package.json'), 'utf8'));
  for (const name of ['client.js', 'index.js', 'managed-runtime.mjs']) {
    assert.ok(Array.isArray(real.files) && real.files.includes(name),
      `package.json files 必须发布根入口 ${name}，否则发布门禁无从校验`);
  }
  assert.equal(real.exports['./client'], './client.js');
  assert.equal(real.scripts.prepublishOnly, 'node scripts/check-release.mjs --local');
  await withPackage(async (root) => {
    const pkg = JSON.parse(await readFile(join(root, 'package.json'), 'utf8'));
    // index.js and managed-runtime.mjs have no generated-asset dependency, so
    // this fixture can also prove the unchanged baseline is green.
    pkg.files = ['index.js', 'managed-runtime.mjs'];
    await writeFile(join(root, 'package.json'), JSON.stringify(pkg));
    for (const name of pkg.files) await writeFile(join(root, name), '// entry\n');
    assert.equal(run(root, ['--local']).code, 0);
    for (const name of pkg.files.slice()) {
      const path = join(root, name);
      const body = await readFile(path);
      await rm(path, { force: true });
      const result = run(root, ['--local']);
      assert.equal(result.code, 1, `${name} 缺失时不得返回 0：${result.out}`);
      assert.match(result.out, new RegExp(`缺少根入口：${name.replace(/\./g, '\\.')}`));
      await writeFile(path, body);
    }
    // client.js is declared but absent: the entry check must fire before the
    // generated-asset check that needs a shipped assets/ tree.
    pkg.files = ['index.js', 'managed-runtime.mjs', 'client.js'];
    await writeFile(join(root, 'package.json'), JSON.stringify(pkg));
    const missingClient = run(root, ['--local']);
    assert.equal(missingClient.code, 1, missingClient.out);
    assert.match(missingClient.out, /缺少根入口：client\.js/);
  });
});

test('D-R4-02 根入口存在但被 package.json files 排除时必须非零', async () => {
  await withPackage(async (root) => {
    await writeFile(join(root, 'index.js'), '// index\n');
    await writeFile(join(root, 'entry.js'), '// entry\n');
    const pkg = JSON.parse(await readFile(join(root, 'package.json'), 'utf8'));
    pkg.exports = { '.': './index.js', './entry': './entry.js' };
    pkg.files = ['index.js'];
    await writeFile(join(root, 'package.json'), JSON.stringify(pkg));
    const blocked = run(root, ['--local']);
    assert.equal(blocked.code, 1, blocked.out);
    assert.match(blocked.out, /files 中：entry\.js/);

    pkg.files = ['index.js', 'entry.js'];
    await writeFile(join(root, 'package.json'), JSON.stringify(pkg));
    const packed = run(root, ['--local']);
    assert.equal(packed.code, 0, packed.out);
  });
});

test('D-R4-02 files 的目录与 glob 规则都算作已打包', async () => {
  await withPackage(async (root) => {
    await mkdir(join(root, 'modules'), { recursive: true });
    await writeFile(join(root, 'modules', 'index.js'), '// module entry\n');
    const pkg = JSON.parse(await readFile(join(root, 'package.json'), 'utf8'));
    pkg.exports = { '.': './modules/index.js' };
    pkg.files = ['modules/'];
    await writeFile(join(root, 'package.json'), JSON.stringify(pkg));
    assert.equal(run(root, ['--local']).code, 0);

    pkg.files = ['modules/*.js'];
    await writeFile(join(root, 'package.json'), JSON.stringify(pkg));
    assert.equal(run(root, ['--local']).code, 0);

    pkg.files = ['modules/other.js'];
    await writeFile(join(root, 'package.json'), JSON.stringify(pkg));
    const blocked = run(root, ['--local']);
    assert.equal(blocked.code, 1);
    assert.match(blocked.out, /files 中：modules\/index\.js/);
  });
});

test('D-R4-02 根入口的相对 import 也算发布包入口', async () => {
  await withPackage(async (root) => {
    await writeFile(join(root, 'index.js'), "import './helper.mjs';\n");
    await writeFile(join(root, 'helper.mjs'), 'export {};\n');
    const pkg = JSON.parse(await readFile(join(root, 'package.json'), 'utf8'));
    pkg.exports = { '.': './index.js' };
    pkg.files = ['index.js'];
    await writeFile(join(root, 'package.json'), JSON.stringify(pkg));
    const blocked = run(root, ['--local']);
    assert.equal(blocked.code, 1, blocked.out);
    assert.match(blocked.out, /files 中：helper\.mjs/);

    pkg.files = ['index.js', 'helper.mjs'];
    await writeFile(join(root, 'package.json'), JSON.stringify(pkg));
    assert.equal(run(root, ['--local']).code, 0);
  });
});

test('D-RG2 RELEASE_STATUS 的 buildId/文件数漂移必须在门禁输出中可见', async () => {
  await withPackage(async (root) => {
    await writeFile(join(root, 'RELEASE_STATUS.md'),
      '# 0.6.0\n\n- buildId `' + 'd'.repeat(64) + '`\n- 1000 个文件通过\n');
    const result = run(root, ['--local']);
    assert.equal(result.code, 0, result.out);
    assert.match(result.out, /RELEASE_STATUS\.md 的 buildId/);
    assert.match(result.out, /RELEASE_STATUS\.md 的文件数记录/);
  });
});
