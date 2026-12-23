// npm ci/install 后安装 Electron。两种来源（缓存、网络）都要先核对官方校验值。
const { execFileSync } = require('node:child_process');
const crypto = require('node:crypto');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const EXECUTABLE = { darwin: 'Electron.app/Contents/MacOS/Electron', linux: 'electron', win32: 'electron.exe' };
const sha256 = (file) => crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex');

function installed(dir, version, exe) {
  const dist = path.join(dir, 'dist');
  try {
    return fs.readFileSync(path.join(dist, 'version'), 'utf8').trim().replace(/^v/, '') === version &&
      fs.existsSync(path.join(dist, exe)) && fs.readFileSync(path.join(dir, 'path.txt'), 'utf8').trim() === exe;
  } catch (err) {
    if (err.code !== 'ENOENT') throw err;
    return false;
  }
}

function findCached(cache, file, want) {
  if (!fs.existsSync(cache)) return '';
  const hits = [path.join(cache, file), ...fs.readdirSync(cache).map((d) => path.join(cache, d, file))];
  return hits.find((f) => fs.existsSync(f) && sha256(f) === want) || '';
}

function download(cache, file, want, version) {
  const to = path.join(cache, file);
  fs.mkdirSync(cache, { recursive: true });
  console.log(`正在下载 ${file}…`);
  const prefix = process.env.ELECTRON_MIRROR || 'https://npmmirror.com/mirrors/electron/';
  const url = new URL(`${prefix}${version}/${file}`);
  if (url.protocol !== 'https:') throw new Error('请使用 HTTPS 下载 Electron');
  execFileSync('curl', ['-fL', '--retry', '8', '--retry-all-errors', '--retry-delay', '3', '-C', '-', '-o', to,
    url.href], { stdio: 'inherit' });
  if (sha256(to) !== want) { fs.rmSync(to); throw new Error('下载的 Electron 校验值不对，已删除，请重试'); }
  return to;
}

function extract(zip, dist, platform, run = execFileSync) {
  if (platform === 'darwin') run('ditto', ['-x', '-k', zip, dist]);
  else if (platform === 'win32') run('tar.exe', ['-xf', zip, '-C', dist]);
  else run('unzip', ['-q', zip, '-d', dist]);
}

function install(dir, cache, platform, arch, unpack = extract) {
  const { version } = require(path.join(dir, 'package.json'));
  const file = `electron-v${version}-${platform}-${arch}.zip`;
  const want = require(path.join(dir, 'checksums.json'))[file];
  if (!want || !EXECUTABLE[platform]) throw new Error(`Electron 没有提供这个平台的程序：${file}`);
  if (installed(dir, version, EXECUTABLE[platform])) return;
  const zip = findCached(cache, file, want) || download(cache, file, want, version);
  const dist = path.join(dir, 'dist');
  fs.rmSync(dist, { recursive: true, force: true });
  fs.mkdirSync(dist);
  unpack(zip, dist, platform);
  fs.writeFileSync(path.join(dir, 'path.txt'), EXECUTABLE[platform]);
  console.log(`Electron ${version} 装好了`);
}

if (require.main === module) {
  const cache = path.join(os.homedir(), process.platform === 'darwin' ? 'Library/Caches/electron' : '.cache/electron');
  install(path.join(__dirname, 'node_modules/electron'), cache, process.platform, process.arch);
}
module.exports = { extract, install };
