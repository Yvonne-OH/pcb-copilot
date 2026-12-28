<div align="center">

# PCB Copilot v3.0

**可运行的 AI 全流程硬件工作台 —— 任意硬件「一句话 → 整套生产资料」一键开发、可视化 DAG 工作流、多厂商 AI API、实时进度、原理图 / 2D Gerber / 3D 装配交互预览**

[![Runnable](https://img.shields.io/badge/Runtime-Python%203%20stdlib%20(Zero%20Deps)-30D158?style=flat-square)](#-一键启动可运行工作台)
[![AI APIs](https://img.shields.io/badge/AI%20APIs-OpenAI%20%7C%20DeepSeek%20%7C%20Qwen%20%7C%20Claude%20%7C%20Gemini%20%7C%20Ollama-0A84FF?style=flat-square)](#多厂商-ai-api-接入)
[![Workflow](https://img.shields.io/badge/Workflow-9--Stage%20Closed%20Loop%20(SSE)-5E5CE6?style=flat-square)](docs/WORKFLOW.md)
[![Lab2350](https://img.shields.io/badge/Verified%20on-Lab2350%20V4.3.9-ff9f0a?style=flat-square)](https://github.com/Yvonne-OH/Lab2350)
[![License](https://img.shields.io/badge/License-MIT-8E8E93?style=flat-square)](LICENSE)

[一键启动](#-一键启动可运行工作台) · [核心能力](#-核心可运行能力) · [联动 Lab2350](#-与-lab2350-的联动) · [参赛申报书](docs/SUBMISSION.md) · [实战经验库](docs/EXPERIENCE.md) · [Agent Skill](skills/pcb-copilot-lceda/)

</div>

---

## 一键启动可运行工作台

**零 `pip install`、零构建、开箱即跑**（仅需 Python 3.9+ 标准库）：

```sh
git clone https://github.com/Yvonne-OH/pcb-copilot.git
cd pcb-copilot
./start.sh
# 或：python3 -m server --port 8787
```

浏览器会自动打开 **`http://127.0.0.1:8787/`**，默认加载内置的通用示例工程 **[`samples/demo-sensor-board/`](samples/demo-sensor-board/)**（包含故意埋入的 `.esch2` `TEXT.strikeout` 缺失缺陷，启动后点一次 **「▶ 运行巡检」** 即可现场看到真实检出！）；同时自动探测本机上的 **Lab2350 V4.3.9**（也可在「设置」中输入**任意**本地 `.eprj3` / Gerber / STEP 工程目录！）。

---

## 任意硬件一键开发（v3.0 核心）

**选品类 → 填参数 → 一句话需求 → 自动产出整套可投产资料**，全程本地确定性生成、每一步都可复核：

| 环节 | 真实产出 |
|---|---|
| 品类 × 参数 | 10 类硬件（传感器采集 / 主控核心 / 电源 / 电机驱动 / 载板 / 人机 / 无线 / 仪器 DAQ / LED 驱动 / 自由定制）× 全参数化器件库、设计规则（线宽/铜厚/间距/阻抗/温升） |
| 原理图 | **嘉立创 EDA Pro 真格式 `.esch2`**（`DEVICE`/`SYMBOL` 库文档 + `SCH_PAGE` 实例/连线），`lceda-pro format validate` **0 错误 0 警告** |
| PCB 与布线 | 1mm 网格化布局 + **双层 A\* 布线器**（过孔换层、撕线重布、多顺序择优），10/10 品类全部布通 |
| 校验门禁 | ERC 电气规则（上拉/去耦/差分/供电路径）+ CAM 实铜审计（开路/短路/最小间距均为**真实几何逐对计算**） |
| 生产资料 | RS-274X Gerber（GKO/GTL/GBL/GTO）+ BOM（含 LCSC 候选料号与可信度）+ 贴片坐标 CPL + 3D 装配包络 + 制造说明 + `SHA256SUMS` |

**可视化 DAG 工作流**：11 个基础节点 + 品类/接口专属节点，按依赖**并行调度**（3 路），支持禁用节点、取消、失败自动跳过、关键路径高亮；节点卡片上的每个数字都来自该节点真实产物。

```text
N1 需求解析 → N2 架构选型 → N3 电源树 ↘
                                  N4 原理图 → N5 ERC → N6 布局 → N7 布线 DRC → N8 导出 → N9 3D → N10 打包 → N11 人工门禁(HOLD)
                     品类节点 C1 ↗          接口节点 I1/I2/… ↗
```

---

## 核心可运行能力

| 视图 / 模块 | 真实实现（非静态展示） |
|---|---|
| **AI 许愿与实时进度（工作台）** | 接入任意 AI API 与当前工程扫描上下文对话；后台线程执行 9 阶段 `pcb-wish-loop`，通过 **SSE 实时推送**每阶段状态、日志与运行记录持久化（`~/.pcb-copilot/runs/`）。 |
| **多厂商 AI API 接入** | 内置预设：`DeepSeek`、`OpenAI`、`通义千问`、`智谱 GLM`、`Moonshot Kimi`、`Anthropic Claude`、`Google Gemini`、`Ollama 本地免费` 及任意 OpenAI 兼容端点；支持「测试连接」，Key 仅存本地 `~/.pcb-copilot/config.json`（`0600` 权限，绝不入库）。未填 Key 时自动降级离线规则规划器。 |
| **原理图检视（`.esch2` / PDF / PNG）** | 真实解析 JLCEDA Pro `.esch2`（`\|\|` NDJSON 格式），统计器件/引脚/导线/网络，直接检测 `TEXT.strikeout` 必填字段缺陷并支持一键调用 `lceda-pro format validate`；自动内嵌 PDF 与渲染图。 |
| **PCB / Gerber 2D 交互查看器** | 纯 HTML5 Canvas 真实解析 **RS-274X Gerber**（`G01/G02/G03` 线段/圆弧 + `D03` 焊盘闪光），支持图层独立开关（GKO/GTL/G1/G2/GBL/GTO/GTS）、拖拽平移、滚轮缩放、实时 `(X, Y) mm` 坐标读数与 `cam_audit.json` 门禁表。 |
| **3D 装配交互预览** | 零依赖纯 Canvas 3D 投影引擎：解析 `assembly_collision.json` / `ports.json` / `GKO` 动态生成多板堆叠 3D 场景，支持 **360° 拖动旋转、缩放、自动旋转、线框模式与分层爆炸滑块**。 |
| **嘉立创 EDA CLI 安全桥** | 调用真实 `lceda-pro doctor / session list / format validate / session close --destroy`；改前支持一键生成带 `SHA256SUMS` 的时间戳备份；CLI 未安装时优雅降级不报错。 |
| **Agent Skill 包** | [`skills/pcb-copilot-lceda/`](skills/pcb-copilot-lceda/) 可直接安装至 Codex / Claude Code / OpenCode / Antigravity。 |

---

## 与 Lab2350 的联动

本工具仓库与 **[Yvonne-OH/Lab2350（RP2350B-MINI-A 三板四层测量仪器）](https://github.com/Yvonne-OH/Lab2350)** 清晰解耦、双向协同：
- **通用工具**：本仓库可在**任何** `.eprj3` / Gerber / STEP 项目上运行（内置 `Demo_Sensor` 2 层板作为通用性验证）。
- **复杂工程实证**：已在 Lab2350 V3 → V4.3.9 共 11 轮迭代上完成实测验证 —— **827 引脚零差异**、**100/100 跨板触点同网**、**DRC 65 → 0**、**120 网 Gerber 实铜开短漏 0**、**1,191 STEP 实体**、**43 项插拔包络无碰撞**；物理状态诚实保持 **`HOLD`**。

| 实导对照（V4.3.8 → V4.3.9） | 三板 STEP 总装 |
| :---: | :---: |
| ![MCX 与灯位对照](assets/lab2350/mcx-led-compare.png) | ![STEP 总装](assets/lab2350/step-assembly.png) |

---

## 目录结构

```text
pcb-copilot/
├── start.sh                          # 一键启动工作台
├── server/                           # 零依赖 Python 后端（REST + SSE + 解析器 + 多 AI API）
│   ├── app.py                        # HTTP 服务与安全文件路由
│   ├── ai_client.py                  # OpenAI / DeepSeek / Qwen / Claude / Gemini / Ollama
│   ├── project_scanner.py            # 通用 .eprj3 / Gerber / PDF / STEP / BOM 扫描器
│   ├── parsers.py                    # 真实 .esch2 / .epcb2 (|| NDJSON) + RS-274X Gerber 解析
│   ├── eda_bridge.py                 # lceda-pro CLI 安全桥接
│   └── workflow_runner.py            # 9 阶段闭环后台执行引擎 + SSE 实时推送
├── web/                              # 交互式前端工作台（AI 对话 + 原理图 + 2D Gerber + 3D 视图）
├── samples/demo-sensor-board/        # 内置通用 2 层示例工程（含故意埋入的缺陷供现场演示）
├── skills/pcb-copilot-lceda/         # 可安装 Agent Skill + Workflow JSON
├── scripts/                          # 备份/会话守卫、Gerber 门禁、包自检脚本
├── docs/                             # 参赛申报书、经验库、Workflow 规范、路线图
└── assets/lab2350/                   # Lab2350 V4.3.9 精选参考实图
```

## 自检与测试

```sh
python3 scripts/verify_bundle.py
python3 -m py_compile server/*.py scripts/*.py
node --check web/app.js && node --check web/data.js
```
