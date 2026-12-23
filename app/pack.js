// npm run pack [-- 名字] 复制本机 Electron，记录当前项目位置，不内嵌模型、会议或 Python。
const childProcess = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const pkg = require('./package.json');
const run = (cmd, ...args) => childProcess.execFileSync(cmd, args, { stdio: ['ignore', 'ignore', 'inherit'] });

function pack(name, platform = process.platform, root = __dirname) {
  if (!['darwin', 'win32'].includes(platform)) throw new Error('仅支持在 macOS 或 Windows 上打包');
  if (!/^[\p{L}\p{N}_ -]{1,64}$/u.test(name) || name.trim() !== name || /^(con|prn|aux|nul|com\d|lpt\d)$/i.test(name)) {
    throw new Error('应用名请使用文字、数字、空格、短横线或下划线，不能使用系统保留名');
  }
  const windows = platform === 'win32';
  const src = path.join(root, 'node_modules/electron/dist', windows ? '' : 'Electron.app');
  const dist = path.join(root, 'dist');
  const out = path.join(dist, name + (windows ? '-win32' : '.app'));
  const res = path.join(out, windows ? 'resources' : 'Contents/Resources');
  if (!fs.existsSync(windows ? path.join(src, 'electron.exe') : src)) {
    throw new Error('还没装 Electron，先在 app 目录运行 npm ci');
  }
  fs.mkdirSync(dist, { recursive: true });
  if (fs.lstatSync(dist).isSymbolicLink()) throw new Error('请使用本地 dist 目录');
  if (fs.existsSync(out) && !fs.existsSync(path.join(res, 'app/project.json'))) {
    throw new Error(`目录已存在，无法确认是本应用，未覆盖：${out}`);
  }
  fs.rmSync(out, { recursive: true, force: true });
  if (windows) fs.cpSync(src, out, { recursive: true });
  else run('ditto', src, out);

  fs.rmSync(path.join(res, 'default_app.asar'), { force: true });
  const appDir = path.join(res, 'app');
  fs.mkdirSync(appDir);
  for (const file of ['main.js', 'preload.js', 'backend.js']) fs.copyFileSync(path.join(root, file), path.join(appDir, file));
  const manifest = { name: pkg.name, productName: name, version: pkg.version, main: 'main.js' };
  fs.writeFileSync(path.join(appDir, 'package.json'), JSON.stringify(manifest));
  fs.writeFileSync(path.join(appDir, 'project.json'), JSON.stringify({ project: path.dirname(root) }));
  if (windows) {
    const exe = path.join(out, `${name}.exe`);
    if (name.toLowerCase() !== 'electron') fs.renameSync(path.join(out, 'electron.exe'), exe);
    return exe;
  }
  finishMac(root, name, out, res);
  return out;
}

function finishMac(root, NAME, OUT, RES) {
  const PLIST = path.join(OUT, 'Contents/Info.plist');
  const plist = (key, value) => run('plutil', '-replace', key, '-string', value, PLIST);
  // 名字、麦克风用途说明、图标
  plist('CFBundleName', NAME);
  plist('CFBundleDisplayName', NAME);
  plist('CFBundleIdentifier', 'local.meeting-avatar');
  plist('NSMicrophoneUsageDescription', '开会时用麦克风听大家说话。');
  plist('NSAudioCaptureUsageDescription', '你在这台电脑上开线上会时，听会议里其他人说话。');
  const icon = path.join(root, 'icon.png');
  if (fs.existsSync(icon)) {
    const set = path.join(root, 'dist/icon.iconset');
    fs.rmSync(set, { recursive: true, force: true });
    fs.mkdirSync(set);
    for (const size of [16, 32, 128, 256, 512]) {
      run('sips', '-z', String(size), String(size), icon, '--out', path.join(set, `icon_${size}x${size}.png`));
      run('sips', '-z', String(size * 2), String(size * 2), icon, '--out', path.join(set, `icon_${size}x${size}@2x.png`));
    }
    run('iconutil', '-c', 'icns', set, '-o', path.join(RES, 'electron.icns'));
    fs.rmSync(set, { recursive: true, force: true });
  }

  run('codesign', '--force', '--deep', '--sign', '-', OUT);
}

if (require.main === module) console.log(`打包好了：${pack(process.argv[2] || pkg.productName)}`);
module.exports = { pack };
