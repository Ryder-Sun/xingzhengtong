// 报销通 — Electron 主进程
// 职责：拉起 PyInstaller 后端二进制 -> 探测端口 -> 创建窗口 -> 退出时清理后端
const { app, BrowserWindow, shell } = require('electron');
const { spawn, execFile } = require('child_process');
const path = require('path');
const http = require('http');

const BACKEND_PORT_START = 8742;
// 打印客户端联动：检测到未运行时自动拉起，用户无需分别启动两个 app
const PRINT_CLIENT_BUNDLE_ID = 'com.xuanzsoft.xzprintclient';
let mainWindow = null;
let backend = null;
let backendPort = 0;

function ensurePrintClient() {
  // 通过 launch services 查询应用是否在运行（LSUIElement/后台进程也覆盖不到，用 pgrep 双保险）
  const check = `tell application "System Events" to (count of (processes whose bundle identifier is "${PRINT_CLIENT_BUNDLE_ID}")) > 0`;
  execFile('osascript', ['-e', check], (err, out) => {
    if (err || String(out).trim() !== 'true') {
      console.log('[报销通] Print Client 未运行，自动拉起');
      // open -g 后台启动，不打扰用户当前焦点
      execFile('open', ['-g', '-b', PRINT_CLIENT_BUNDLE_ID], err2 => {
        if (err2) console.error('拉起 Print Client 失败:', err2.message);
      });
    } else {
      console.log('[报销通] Print Client 已在运行');
    }
  });
}

// 在受限宿主环境（如嵌套 Electron）里 Chromium 沙箱会初始化失败
if (process.env.SEALDESK_NO_SANDBOX) {
  app.commandLine.appendSwitch('no-sandbox');
}

// 打包后位于 .app/Contents/Resources/backend/；开发模式回退到项目 dist/
function backendBinary() {
  if (app.isPackaged) {
    return path.join(process.resourcesPath, 'backend', 'SEALDESK-backend');
  }
  return path.join(__dirname, '..', 'dist', 'SEALDESK-backend');
}

function startBackend() {
  // 让后端自己从 8742 起避让，通过 stdout 无法可靠读取(noconsole 丢弃)，
  // 所以固定 PORT 由 Electron 决定：先自己找空闲端口再传给后端
  backendPort = findFreePort(BACKEND_PORT_START);
  const env = Object.assign({}, process.env, {
    PORT: String(backendPort),
    NO_BROWSER: '1',
  });
  backend = spawn(backendBinary(), [], {
    env,
    stdio: ['ignore', 'ignore', 'pipe'],
  });
  backend.stderr.on('data', d => { /* 排障时打开: console.error('[backend]', d.toString()) */ });
  backend.on('error', err => {
    console.error('后端启动失败:', err);
    app.quit();
  });
}

function findFreePort(start) {
  const net = require('net');
  for (let p = start; p < start + 50; p++) {
    try {
      // 同步探测：net.createServer 试绑定
      const s = net.createServer();
      s.listen(p, '127.0.0.1');
      s.close();
      return p;
    } catch (e) { /* occupied, next */ }
  }
  return 0;
}

function waitBackendReady(port, timeoutMs) {
  const deadline = Date.now() + timeoutMs;
  return new Promise((resolve, reject) => {
    (function poll() {
      const req = http.get({ host: '127.0.0.1', port, path: '/', timeout: 2000 }, res => {
        res.resume();
        resolve(true);
      });
      req.on('error', () => {
        if (Date.now() > deadline) return reject(new Error('后端超时未就绪'));
        setTimeout(poll, 400);
      });
      req.on('timeout', () => { req.destroy(); if (Date.now() > deadline) return reject(new Error('超时')); setTimeout(poll, 400); });
    })();
  });
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 1024,
    minHeight: 700,
    title: '报销通',
    backgroundColor: '#F6F4EF',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });
  // 隐藏菜单栏（桌面工具不需要）
  mainWindow.setMenuBarVisibility(false);
  mainWindow.setAutoHideMenuBar(true);

  // 外部链接走系统浏览器，应用内跳转留在窗口里
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith('http://127.0.0.1')) return { action: 'allow' };
    shell.openExternal(url);
    return { action: 'deny' };
  });

  mainWindow.loadURL(`http://127.0.0.1:${backendPort}/`);
  mainWindow.on('closed', () => { mainWindow = null; });
}

// 单实例锁：避免两个实例抢数据目录
if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on('second-instance', () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.focus();
    }
  });

  app.whenReady().then(async () => {
    startBackend();
    ensurePrintClient();   // 联动：Print Client 未运行则自动拉起
    try {
      // onefile 首次启动要解压 112MB，给足 60s
      await waitBackendReady(backendPort, 60000);
      createWindow();
    } catch (e) {
      console.error(e);
      app.quit();
    }
  });

  app.on('window-all-closed', () => app.quit());

  app.on('before-quit', () => {
    if (backend && !backend.killed) {
      try { backend.kill(); } catch (e) { /* noop */ }
    }
  });
}
