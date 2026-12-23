// 后台在哪个端口：先找已经在跑的自家后台，没有就挑一个空端口。
// 端口上有回应不算数，要认出是自家的（/api/state 的 app）——8765 会被别的程序占，它们也可能有 /api/state。
const net = require('node:net');
const path = require('node:path');
const fs = require('node:fs');

const APP_ID = 'meeting-avatar';
const PORTS = [8765, ...Array.from({ length: 10 }, (_, i) => 8775 + i)];   // 跳过 8766（开发）和 8767（演示）

// ours 自家后台 / other 别的程序 / silent 连上了但不回话 / none 没人
async function probe(base, timeout = 1500) {
  try {
    const res = await fetch(`${base}/api/state`, { signal: AbortSignal.timeout(timeout) });
    const body = await res.json().catch((e) => { if (e.name === 'TimeoutError') throw e; return null; });
    return res.ok && body?.app === APP_ID ? 'ours' : 'other';
  } catch (e) {
    if (e.name === 'TimeoutError') return 'silent';
    return e.cause?.code === 'ECONNREFUSED' ? 'none' : 'other';
  }
}

const bindable = (port) => new Promise((done) => {
  const s = net.createServer().once('error', () => done(false));
  s.listen(port, '127.0.0.1', () => s.close(() => done(true)));
});

// 返回 { base, running }。不回话的可能是正忙的自家后台：多等几次，还不回话就报错，
// 不另起一个——两个后台会同时往一份会议记录里写
async function locate(ports = PORTS, { tries = 6, timeout = 1500 } = {}) {
  let free = 0;
  for (const port of ports) {
    const base = `http://127.0.0.1:${port}`;
    // Windows 上连接不存在的服务也可能等待数秒。先试绑定，避免空端口被误判为卡住的后台。
    if (process.platform === 'win32' && await bindable(port)) {
      if (!free) free = port;
      continue;
    }
    let who = await probe(base, timeout);
    for (let i = 1; who === 'silent' && i < tries; i++) who = await probe(base, timeout);
    if (who === 'ours') return { base, running: true };
    if (who === 'silent') throw new Error(`端口 ${port} 上有个程序没有反应，关掉它再打开`);
    if (who === 'none' && !free && await bindable(port)) free = port;
  }
  if (!free) throw new Error('可用的端口都被别的程序占了');
  return { base: `http://127.0.0.1:${free}`, running: false };
}

function launchSpec(project, port, platform = process.platform) {
  const pythonArgs = ['-m', 'avatar', '--port', String(port)];
  const args = ['run', 'python', ...pythonArgs];
  const options = { cwd: project, stdio: ['ignore', 'pipe', 'pipe'], windowsHide: true };
  if (platform === 'win32') {
    const exe = path.join(project, '.venv', 'Scripts', 'python.exe');
    const command = fs.existsSync(exe) ? { command: exe, args: pythonArgs } : { command: 'uv.exe', args };
    return { ...command, options: { ...options, env: { ...process.env, PYTHONUTF8: '1' } } };
  }
  // 访达不一定有 uv 的 PATH。给登录 shell 传参数，不把项目路径当成 shell 代码。
  const script = 'export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"; exec uv "$@"';
  return { command: '/bin/zsh', args: ['-lc', script, 'avatar', ...args], options };
}

function stopChild(child, platform = process.platform, run = require('node:child_process').execFileSync) {
  if (!child?.pid || child.exitCode !== null || child.signalCode !== null) return;
  if (platform !== 'win32') return child.kill('SIGTERM');
  // Windows 上 uv 和 Python 是两个进程。只清理当前应用启动的那棵进程树。
  const taskkill = path.win32.join(process.env.SystemRoot || 'C:\\Windows', 'System32', 'taskkill.exe');
  try {
    run(taskkill, ['/PID', String(child.pid), '/T', '/F'], { windowsHide: true, stdio: 'ignore', timeout: 5000 });
  } catch (err) {
    console.error('后台进程树未能关闭，可能已经退出', err.message);
  }
}

module.exports = { probe, locate, launchSpec, stopChild };
