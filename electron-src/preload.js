// 钤印台 SEALDESK — preload：暴露最小桌面能力
const { contextBridge, shell } = require('electron');

contextBridge.exposeInMainWorld('sealdesk', {
  isDesktop: true,
  version: process.env.npm_package_version || '1.0.0',
  // 用系统默认应用打开本地文件（后端下载目录里的 PDF）
  openPath: (p) => shell.openPath(p),
});
