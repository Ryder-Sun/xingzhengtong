# -*- coding: utf-8 -*-
"""macOS 桌面应用入口：启动本地服务 + 自动打开浏览器 + 端口避让"""
import os
import socket
import sys
import threading
import webbrowser

# PyInstaller onefile 模式下 cwd 可能异常，先切到数据目录
from paths import DATA_DIR, ensure_dirs
ensure_dirs()
os.chdir(DATA_DIR)

import app as webapp


def run_mcp():
    """以 stdio MCP server 模式运行，供外部 agent 宿主挂载。"""
    os.chdir(DATA_DIR)
    import mcp_server
    mcp_server.main()


def free_port(preferred: int = 8742) -> int:
    """从 preferred 起找第一个空闲端口，避免与已运行的本地服务冲突"""
    for p in range(preferred, preferred + 50):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("127.0.0.1", p))
                return p
            except OSError:
                continue
    return 0  # 让系统随机分配


def open_browser_later(port: int):
    def go():
        import time
        time.sleep(1.2)
        webbrowser.open(f"http://127.0.0.1:{port}/")
    threading.Thread(target=go, daemon=True).start()


def main():
    # --mcp: 作为外部 agent 的 MCP 工具服务启动（stdio），不启动 Web/浏览器
    if "--mcp" in sys.argv:
        run_mcp()
        return
    env_port = os.environ.get("PORT")
    port = int(env_port) if env_port else free_port()
    # Electron 内嵌时由壳负责打开窗口，不再唤起系统浏览器
    if not os.environ.get("NO_BROWSER"):
        open_browser_later(port)
    print(f"行政通启动: http://127.0.0.1:{port}", flush=True)
    print(f"数据目录: {DATA_DIR}", flush=True)
    webapp.app.run(host="127.0.0.1", port=port, debug=False, use_reloader=False)


if __name__ == "__main__":
    main()
