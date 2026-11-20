# -*- coding: utf-8 -*-
"""报销通 MCP Server — 零依赖 stdio 协议层（JSON-RPC 2.0）。

把 mcp_tools 里的能力暴露给任意 MCP 宿主（WorkBuddy / Claude Desktop / Cursor / …）。
不依赖 mcp SDK：MCP 的 stdio 传输就是换行分隔的 JSON-RPC 2.0，标准库即可实现，
因此打进 PyInstaller backend 时零新增体积、无 hidden-import 风险。

启动方式：
  源码模式:  python mcp_server.py
  打包模式:  SEALDESK-backend --mcp
"""
from __future__ import annotations

import json
import sys

import mcp_tools

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "报销通", "version": "1.0.0"}


def _reply(id_, result):
    sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": id_, "result": result},
                                ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _error(id_, code, message):
    sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": id_,
                                 "error": {"code": code, "message": message}},
                                ensure_ascii=False) + "\n")
    sys.stdout.flush()


def handle(msg: dict):
    id_ = msg.get("id")
    method = msg.get("method")
    params = msg.get("params") or {}

    if method == "initialize":
        _reply(id_, {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": SERVER_INFO,
        })
    elif method in ("notifications/initialized", "initialized"):
        pass  # 通知，无响应
    elif method == "ping":
        _reply(id_, {})
    elif method == "tools/list":
        _reply(id_, {"tools": [
            {"name": t["name"], "description": t["description"],
             "inputSchema": t["inputSchema"]}
            for t in mcp_tools.TOOLS
        ]})
    elif method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments") or {}
        tool = mcp_tools.TOOL_MAP.get(name)
        if not tool:
            _error(id_, -32602, f"unknown tool: {name}")
            return
        try:
            data = tool["handler"](arguments)
            _reply(id_, {
                "content": [{"type": "text",
                             "text": json.dumps(data, ensure_ascii=False)}],
                "isError": bool(data.get("ok") is False),
            })
        except Exception as e:
            _reply(id_, {"content": [{"type": "text",
                                      "text": json.dumps({"ok": False, "error": str(e)},
                                                         ensure_ascii=False)}],
                         "isError": True})
    else:
        if id_ is not None:
            _error(id_, -32601, f"method not found: {method}")


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            _error(None, -32700, "parse error")
            continue
        # 批量请求暂不处理，单条即可覆盖所有主流宿主
        if isinstance(msg, list):
            for m in msg:
                handle(m)
        else:
            handle(msg)


if __name__ == "__main__":
    main()
