# 行政通 MCP — Agent 接入指南

把行政通已封装的确定性能力（转 PDF / 抠图 / 电子签名 / 合并材料包 / 行政加工 / 打印）
暴露成标准 MCP 工具。Agent 负责「取料 + 编排」，系统负责「执行」——能力不重写，直接复用。

## 一、挂载配置（复制到你的 Agent 宿主）

行政通的后端二进制同时支持两种模式：
- 不带参数：启动 Web 服务（客户端 UI 用）
- 带 `--mcp`：作为 stdio MCP server（Agent 用）

二进制路径（安装到 Applications 后）：

```
/Applications/行政通.app/Contents/Resources/backend/SEALDESK-backend
```

### 通用 stdio 配置（Claude Desktop / Cursor / 其它 MCP 宿主）

```json
{
  "mcpServers": {
    "行政通": {
      "command": "/Applications/行政通.app/Contents/Resources/backend/SEALDESK-backend",
      "args": ["--mcp"]
    }
  }
}
```

### WorkBuddy

写入 `~/.workbuddy/mcp.json`：

```json
{
  "mcpServers": {
    "行政通": {
      "command": "/Applications/行政通.app/Contents/Resources/backend/SEALDESK-backend",
      "args": ["--mcp"]
    }
  }
}
```

写完后需在连接器管理页右上角入口对该 server 点「信任」才会生效。

> 如果还没安装客户端，可指向源码目录用 Python 启动：
> `command: python3`, `args: [<项目目录>/mcp_server.py]`, `cwd: <项目目录>`

## 二、工具清单

| 工具 | 作用 |
|------|------|
| `workspace_status` | 查看当前材料、签名/电子章是否就绪、默认打印机 |
| `import_files` | **取料入口**：本地文件（dws / 邮件下载的）导入并转 PDF |
| `upload_signature` | 本地签名图导入并自动抠背景 |
| `upload_seal` | 本地电子章图片导入并自动抠白底 |
| `stamp` | 给 PDF 盖签名和/或电子章，生成 `*_signed.pdf`（默认都盖、自动错开；`use_signature`/`use_seal` 可分别关闭） |
| `merge_materials` | 多份 PDF 合并成材料包 + 自动封面清单 |
| `admin_process` | 加页脚页码 / 骑缝章（优先用电子章） |
| `list_printer` | 查询默认打印机 |
| `print_pdfs` | 批量打印到默认打印机 |
| `clear_workspace` | 清空工作区（含签名与电子章） |

## 三、端到端流程示意

用户一句话：「把钉钉 XX 群里张三发的行政发票导出来，转 PDF，盖上我的签名和公章，合并成材料包打印出来」

Agent 的编排（取料用 dws，执行用行政通 MCP）：

```
1. dws chat +chat-search            # 找到「XX 群」
2. dws chat +chat-messages          # 读消息，找到发票文件
3. dws chat +messages-resource-download --output ./downloads/
                                    # 文件落地本地
4. 行政通 import_files(paths=[...])  # 导入 + 转 PDF，拿到 name
5. 行政通 upload_signature(path=...) # 设置电子签名
6. 行政通 upload_seal(path=...)      # 设置电子章（公章）
7. 行政通 stamp(pdfs=[names])       # 签名 + 电子章一起盖
8. 行政通 merge_materials(files=...) # 合并材料包
9. 行政通 print_pdfs(pdfs=[...])    # 打印（客户端自动拉起 Print Client）
```

> 只需签名或只需章时，第 5/6 步任选其一；`stamp` 会自动检测已上传的印记。
> 骑缝章（`admin_process` 的 `side_seal`）优先使用电子章，未上传章时回退到签名。

邮件来源同理，把第 1–3 步换成：
```
dws mail +search-mail               # 搜邮件
dws mail +message                   # 看附件元数据
dws mail attachment download ...    # 附件落地本地
```
然后第 4 步起完全一样。

## 四、关键设计说明

- **数据目录统一**：MCP 和客户端 UI 共用 `~/Library/Application Support/行政通`，
  UI 处理过的文件 Agent 能看到，反之亦然。
- **零新增依赖**：协议层是纯标准库的 JSON-RPC over stdio，没装 mcp SDK，
  所以打进后端二进制后体积几乎不变，也不会有 PyInstaller 隐藏导入问题。
- **能力不重写**：所有实际操作都调用项目现有的 converter / signature / proc / printer 函数。
- **取料与执行解耦**：dws 下载到任意本地目录，通过 `import_files` 把路径接进来即可，
  不需要改 dws 的全局配置。

## 五、安全提示

- `print_pdfs` 会真实触发打印，`clear_workspace` 会删除中间文件——真实执行前建议先向用户确认。
- `import_files` 接受任意本地路径，仅在本机运行，数据不出本机。
