<div align="center">

![行政通 Logo](assets/baoxiao_icon_master.png)

# 行政通 · XingZhengTong

**行政材料一站搞定 —— 自动转 PDF、电子签名、电子章、批量盖章打印，并让 AI Agent 全流程接管。**

![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)

![Platform](https://img.shields.io/badge/Platform-macOS%20Apple%20Silicon-lightgrey.svg)

![MCP](https://img.shields.io/badge/MCP-Agent--ready-green.svg)

---

## 为什么做这个项目

行政材料处理是一串**确定性的体力活**：下载附件 → 转 PDF → 抠签名 → 盖章 → 合并 → 打印。  
这些步骤规则固定、要求精确，却又反复手工操作。

另一方面，AI Agent 擅长理解意图和跨系统取料，但让它去"重新实现"盖章、抠图、合并这些能力，既慢又不可靠。

**行政通的解法：能力封装在系统里，编排交给 Agent。**

- 系统侧：把每个动作做成毫秒级、可复现的本地能力；
- Agent 侧：用一句话从钉钉群聊 / 邮箱把材料取出来，然后按顺序调用这些能力；
- 中间层：用 [MCP](https://modelcontextprotocol.io/) 把能力标准化暴露出来，任何 Agent 宿主都能挂载。

> 人不需要手动下载任何文件。说一句话，材料就处理完并送进打印队列。

## 核心特性

- 📄 **自动转 PDF** —— Word / 图片 / 多种格式一键转 PDF
- ✍️ **电子签名** —— 上传手写签名，自动抠背景，`所见即所得` 试穿预览
- 🔴 **电子章** —— 上传印章图片自动抠白底，与签名各自摆放、可单独或同时盖；骑缝章优先用章
- 📌 **批量盖章** —— 每份文件按自身正文**各自自动避让**落点，不搞"所有文件盖同一处"；拖动微调只作用于当前文件，其他文件不受影响
- 📎 **材料合并** —— 多份 PDF 合并成材料包，自动生成封面清单
- 🖨️ **批量打印** —— 直连本机打印机，任意尺寸原文件统一**等比适配成 A4** 出纸，自动拉起 Print Client
- 🧾 **行政加工** —— 页脚页码、骑缝章
- 🤖 **Agent 接入** —— 标准 MCP Server，10 个工具，全链路可被自然语言驱动
- 🔒 **数据不出本机** —— 所有处理本地完成，无云端上传

## 快速开始

### 方式一：macOS 客户端（推荐）

从 [Releases](../../releases) 下载 `行政通-x.x.x-arm64.dmg`，拖入 Applications 即可。  
首次启动会自动拉起本地 Print Client，无需分别打开两个 App。

### 方式二：源码运行

```bash
# 1. 克隆
git clone https://github.com/Ryder-Sun/xingzhengtong.git
cd xingzhengtong

# 2. 安装依赖（Python 3.10+）
pip install -r requirements.txt

# 3. 启动
python launcher.py
```

浏览器打开 `http://127.0.0.1:8742` 即可使用。

> 转换 Word 需要本机安装 [LibreOffice](https://www.libreoffice.org/)。未安装时该功能会优雅降级，其余功能不受影响。

## Agent 接入（MCP）

行政通的后端二进制支持双模式：

- 不带参数 → 启动 Web UI
- 带 `--mcp` → 作为 stdio MCP Server

### 挂载配置

安装客户端后，在任意 MCP 宿主（Claude Desktop / Cursor / WorkBuddy 等）的配置中加入：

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

未安装客户端时可直接指向源码：`command: python3`，`args: [<项目目录>/mcp_server.py]`，`cwd: <项目目录>`。

完整说明见 [MCP\_SETUP.md](MCP_SETUP.md)。

### 工具清单

| 工具                 | 作用                         |
| ------------------ | -------------------------- |
| `workspace_status` | 查看材料、签名/电子章状态与默认打印机        |
| `import_files`     | **取料入口**：导入本地文件并转 PDF      |
| `upload_signature` | 导入签名图并自动抠背景                |
| `upload_seal`      | 导入电子章图片并自动抠白底              |
| `stamp`            | 给 PDF 盖签名和/或电子章（默认都盖，自动错开） |
| `merge_materials`  | 合并材料包 + 生成封面清单             |
| `admin_process`    | 加页脚页码 / 骑缝章（优先用电子章）        |
| `list_printer`     | 查询默认打印机                    |
| `print_pdfs`       | 批量打印                       |
| `clear_workspace`  | 清空工作区                      |

### 一句话驱动全流程

```
"把钉钉 XX 群里张三发的发票导出来，转 PDF，盖上我的签名和公章，合并成材料包打印出来"
```

Agent 用 `dws cli` 取料，用行政通 MCP 执行 —— 能力不重写，直接编排。

## 技术架构

```
┌──────────────────────────────────────────────────────┐
│  Agent 宿主（Claude / Cursor / WorkBuddy）            │
│  理解意图 · dws 取料 · 编排调用                       │
└───────────────────────┬──────────────────────────────┘
                        │ MCP (stdio / JSON-RPC 2.0)
┌───────────────────────▼──────────────────────────────┐
│  行政通能力层                                         │
│  converter · signature · proc · printer              │
│  转PDF / 抠图 / 签名+电子章 / 合并 / 行政加工 / 打印   │
└───────────────────────┬──────────────────────────────┘
                        │
┌───────────────────────▼──────────────────────────────┐
│  Electron 客户端 + Flask 本地服务                     │
│  PyInstaller 单文件后端 · 动态端口 · Print Client 联动 │
└──────────────────────────────────────────────────────┘
```

设计要点：

- **能力零重写** —— MCP 工具直接调用现有业务函数，不重复实现；
- **协议层零依赖** —— 用标准库实现 JSON-RPC over stdio，不引入 MCP SDK，二进制体积几乎不变，无 PyInstaller 隐藏导入风险；
- **单一二进制双模式** —— Web UI 与 MCP Server 共用同一个后端；
- **数据目录统一** —— 客户端与 Agent 共用 `~/Library/Application Support/行政通`，双向可见。

## 项目结构

```
xingzhengtong/
├── app.py                  # Flask Web 服务与 API 路由
├── converter.py            # 格式转换（LibreOffice / PDF）
├── signature.py            # 电子签名 / 电子章抠图与多印记盖章
├── proc.py                 # 盖章 / 合并 / 骑缝章等文档加工
├── printer.py              # 本机打印机调用
├── paths.py                # 统一路径管理（源码 / 打包两态）
├── launcher.py             # 启动器（Web / --mcp 双模式）
├── mcp_tools.py            # MCP 工具逻辑层（纯函数）
├── mcp_server.py           # MCP stdio 协议层（零依赖）
├── templates/index.html    # 客户端界面
├── electron-src/           # Electron 打包与 DMG 构建
├── assets/                 # 品牌资产（Logo / 图标 / 安装背景）
├── assets/ai/              # 图像素材生成工具（可选）
├── SEALDESK-backend.spec   # PyInstaller 打包配置
├── MCP_SETUP.md            # MCP 接入完整指南
└── requirements.txt        # Python 依赖
```

## 技术栈

Python 3.10+ · Flask · Pillow · PyMuPDF · python-docx · Electron · PyInstaller · MCP

## 安全说明

- 所有文件处理均在本机完成，数据不上传云端；
- `import_files` 接受任意本地路径，请以可信来源为输入；
- `print_pdfs` 会真实触发打印，`clear_workspace` 会删除中间文件，建议 Agent 在执行前向用户确认。

## 许可

[MIT](LICENSE) © 2026 Ryder Sun

---

<div align="center">  
  <sub>Built with care by Ryder Sun · AI Builder</sub>  
</div>
