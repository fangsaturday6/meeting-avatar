// 跑法：cd app && npm test
const test = require('node:test');
const assert = require('node:assert');
const http = require('node:http');
const { probe, locate } = require('./backend.js');

async function serve(t, handler) {
  const s = http.createServer(handler);
  await new Promise((r) => s.listen(0, '127.0.0.1', r));
  t.after(() => { s.closeAllConnections(); s.close(); });
  return s.address().port;
}
const json = (body) => (_q, r) => r.end(JSON.stringify(body));
async function emptyPort() {
  const s = http.createServer();
  await new Promise((r) => s.listen(0, '127.0.0.1', r));
  const { port } = s.address();
  await new Promise((r) => s.close(r));
  return port;
}
const url = (p) => `http://127.0.0.1:${p}`;

test('别的程序也回 /api/state：不认它，换下一个空端口', async (t) => {
  const other = await serve(t, json({ last_pull: 1, paused: false })), free = await emptyPort();
  assert.equal(await probe(url(other)), 'other');
  assert.deepEqual(await locate([other, free]), { base: url(free), running: false });
});

test('网页、数组、null 都不算自家后台', async (t) => {
  for (const body of ['<html>', '[]', 'null']) assert.equal(await probe(url(await serve(t, (_q, r) => r.end(body)))), 'other');
});

test('自家后台在靠后的端口上：接上它，不另起', async (t) => {
  const free = await emptyPort(), ours = await serve(t, json({ app: 'meeting-avatar' }));
  assert.deepEqual(await locate([free, ours]), { base: url(ours), running: true });
});

test('默认端口空着就用它', async () => {
  const free = await emptyPort();
  assert.deepEqual(await locate([free, await emptyPort()]), { base: url(free), running: false });
});

test('占着端口不回话：报错，不另起一个', async (t) => {
  const stuck = await serve(t, () => {});
  await assert.rejects(locate([stuck, await emptyPort()], { tries: 2, timeout: 100 }), /没有反应/);
});

test('全被占了：报错', async (t) => {
  await assert.rejects(locate([await serve(t, json({}))]), /都被别的程序占了/);
});

const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const { launchSpec, stopChild } = require('./backend.js');

test('Windows 直接启动 uv，项目目录与端口不会拼进 shell', () => {
  const project = 'C:\\我的 项目 & 笔记';
  const { command, args, options } = launchSpec(project, '8775', 'win32');
  assert.equal(command, 'uv.exe');
  assert.deepEqual(args, ['run', 'python', '-m', 'avatar', '--port', '8775']);
  assert.equal(options.cwd, project);
  assert.equal(options.windowsHide, true);
  assert.ok(!options.shell);
  assert.equal(options.env.PYTHONUTF8, '1');
});

test('Mac 登录 shell 只接收独立参数，保留带特殊字符的路径', () => {
  const project = '/tmp/$(exit 1) `exit 1`';
  const { command, args, options } = launchSpec(project, '8765', 'darwin');
  assert.equal(command, '/bin/zsh');
  assert.ok(!args.join(' ').includes(project));
  assert.equal(options.cwd, project);
  assert.equal(args.at(-1), '8765');
});

test('Windows 只关闭本次启动且仍在运行的后台进程树', () => {
  const calls = [];
  const run = (...args) => calls.push(args);
  const child = { pid: 451, exitCode: null, signalCode: null };
  for (const dead of [null, {}, { ...child, exitCode: 0 }, { ...child, signalCode: 'SIGTERM' }]) {
    stopChild(dead, 'win32', run);
  }
  assert.equal(calls.length, 0);
  stopChild(child, 'win32', run);
  assert.equal(calls.length, 1);
  assert.match(calls[0][0], /taskkill\.exe$/i);
  assert.deepEqual(calls[0][1], ['/PID', '451', '/T', '/F']);
  stopChild({ ...child, kill: (signal) => calls.push(signal) }, 'darwin', run);
  assert.equal(calls[1], 'SIGTERM');
});

test('Windows 打包生成可执行文件、外壳和本机路径，保留运行库且支持再次打包', (t) => {
  const { pack } = require('./pack.js');
  const root = fs.mkdtempSync(path.join(os.tmpdir(), '会议 app-'));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const src = path.join(root, 'node_modules/electron/dist');
  fs.mkdirSync(path.join(src, 'resources'), { recursive: true });
  for (const file of ['resources/default_app.asar', 'electron.exe', 'icudtl.dat']) fs.writeFileSync(path.join(src, file), file);
  for (const file of ['backend.js', 'main.js', 'preload.js']) fs.copyFileSync(path.join(__dirname, file), path.join(root, file));
  for (const name of ['../unsafe', 'D:\\file', 'CON', 'a|b', '点.']) {
    assert.throws(() => pack(name, 'win32', root), /应用名/);
  }
  for (let i = 0; i < 2; i++) {
    const exe = pack('小克', 'win32', root), out = path.dirname(exe);
    assert.equal(exe, path.join(root, 'dist/小克-win32/小克.exe'));
    assert.equal(fs.readFileSync(exe, 'utf8'), 'electron.exe');
    assert.ok(fs.existsSync(path.join(out, 'icudtl.dat')));
    assert.ok(!fs.existsSync(path.join(out, 'resources/default_app.asar')));
    const app = path.join(out, 'resources/app');
    assert.equal(JSON.parse(fs.readFileSync(path.join(app, 'project.json'))).project, path.dirname(root));
    assert.equal(JSON.parse(fs.readFileSync(path.join(app, 'package.json'))).main, 'main.js');
    for (const file of ['backend.js', 'main.js', 'preload.js']) assert.ok(fs.existsSync(path.join(app, file)));
  }
});

test('Windows 安装用系统 tar 解压，保留空格', () => {
  const { extract } = require('./setup.js');
  const calls = [];
  extract('with space.zip', 'to dir', 'win32', (...args) => calls.push(args));
  assert.deepEqual(calls, [['tar.exe', ['-xf', 'with space.zip', '-C', 'to dir']]]);
});

test('安装从缓存选择校验通过的 Electron，第二次安装无需解压', (t) => {
  const { install } = require('./setup.js');
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'electron-'));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  const cache = path.join(dir, 'cache');
  const version = '43.10.1', file = `electron-v${version}-win32-x64.zip`;
  const good = Buffer.from('verified');
  fs.mkdirSync(path.join(cache, 'nested'), { recursive: true });
  fs.writeFileSync(path.join(cache, file), 'broken');
  fs.writeFileSync(path.join(cache, 'nested', file), good);
  fs.writeFileSync(path.join(dir, 'package.json'), JSON.stringify({ version }));
  const checksums = { [file]: require('node:crypto').createHash('sha256').update(good).digest('hex') };
  fs.writeFileSync(path.join(dir, 'checksums.json'), JSON.stringify(checksums));
  let count = 0;
  const unzip = (zip, dest) => {
    count++;
    assert.deepEqual(fs.readFileSync(zip), good);
    fs.writeFileSync(path.join(dest, 'electron.exe'), '');
    fs.writeFileSync(path.join(dest, 'version'), version);
  };
  for (let i = 0; i < 2; i++) install(dir, cache, 'win32', 'x64', unzip);
  assert.equal(count, 1);
  assert.equal(fs.readFileSync(path.join(dir, 'path.txt'), 'utf8'), 'electron.exe');
  assert.throws(() => install(dir, cache, 'win32', 'unknown', unzip), /没有提供/);
});

test('打包不覆盖同名的无关目录', (t) => {
  const { pack } = require('./pack.js');
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'meeting-'));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  assert.throws(() => pack('demo', 'linux', root), /仅支持/);
  assert.throws(() => pack('demo', 'win32', root), /还没装/);
  fs.mkdirSync(path.join(root, 'node_modules/electron/dist'), { recursive: true });
  fs.writeFileSync(path.join(root, 'node_modules/electron/dist/electron.exe'), '');
  fs.mkdirSync(path.join(root, 'dist/demo-win32'), { recursive: true });
  assert.throws(() => pack('demo', 'win32', root), /未覆盖/);
  assert.ok(fs.existsSync(path.join(root, 'dist/demo-win32')));
});

test('Mac 打包保留签名、图标和项目路径', (t) => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'meeting-mac-'));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const src = path.join(root, 'node_modules/electron/dist/Electron.app');
  fs.mkdirSync(path.join(src, 'Contents/Resources'), { recursive: true });
  for (const file of ['main.js', 'backend.js', 'preload.js', 'icon.png']) {
    fs.copyFileSync(path.join(__dirname, file), path.join(root, file));
  }
  const calls = [];
  t.mock.method(require('node:child_process'), 'execFileSync', (cmd, args) => {
    calls.push(cmd);
    if (cmd === 'ditto') fs.cpSync(args[0], args[1], { recursive: true });
  });
  const out = require('./pack.js').pack('小克', 'darwin', root);
  assert.equal(out, path.join(root, 'dist/小克.app'));
  assert.ok(calls.includes('iconutil'));
  assert.equal(calls.at(-1), 'codesign');
  assert.equal(JSON.parse(fs.readFileSync(path.join(out, 'Contents/Resources/app/project.json'))).project, path.dirname(root));
});

test('Windows 已有虚拟环境时直接用项目 Python，不再触发 uv 更新', (t) => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'meeting-python-'));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const exe = path.join(root, '.venv', 'Scripts', 'python.exe');
  fs.mkdirSync(path.dirname(exe), { recursive: true });
  fs.writeFileSync(exe, '');
  const { command, args, options } = launchSpec(root, 8765, 'win32');
  assert.equal(command, exe);
  assert.deepEqual(args, ['-m', 'avatar', '--port', '8765']);
  assert.equal(options.env.PYTHONUTF8, '1');
});
