<div align="center">

# PCB Copilot

**一键式许愿项目 —— 基于嘉立创 EDA Pro CLI（`lceda-pro`）的 AI 全流程硬件设计与自动化验证助手**

[![Workflow](https://img.shields.io/badge/Workflow-9--Stage%20Closed%20Loop-0A84FF?style=flat-square)](docs/WORKFLOW.md)
[![Skill](https://img.shields.io/badge/Agent%20Skill-pcb--copilot--lceda-30D158?style=flat-square)](skills/pcb-copilot-lceda/SKILL.md)
[![Lab2350](https://img.shields.io/badge/Verified%20on-Lab2350%20V4.3.9-5E5CE6?style=flat-square)](https://github.com/Yvonne-OH/Lab2350)
[![Status](https://img.shields.io/badge/Physical%20Verify-HOLD-FF9F0A?style=flat-square)](docs/ROADMAP.md)
[![License](https://img.shields.io/badge/License-MIT-8E8E93?style=flat-square)](LICENSE)

[展示前端](web/index.html) · [参赛申报书](docs/SUBMISSION.md) · [9 阶段 Workflow](docs/WORKFLOW.md) · [实战经验库](docs/EXPERIENCE.md) · [Agent Skill 包](skills/pcb-copilot-lceda/) · [联动项目 Lab2350](https://github.com/Yvonne-OH/Lab2350)

</div>

---

## 与 Lab2350 的联动关系

本项目是独立参赛工具仓库，将 **[Lab2350（RP2350B-MINI-A 三板四层测量仪器）](https://github.com/Yvonne-OH/Lab2350)** 作为真实工程验证载体与全栈闭环样板：

```text
用户自然语言“许愿”
        │
        ▼
┌──────────────────────────────────────────────────────────┐
│  PCB Copilot（本仓库 · Yvonne-OH/pcb-copilot）            │
│  Agent Skill + 9 阶段闭环 Workflow + CLI 安全守卫/核验脚本  │
└──────────────────────────────────────────────────────────┘
        │  lceda-pro V4.1.140 (.eprj3 原生操作 / 实铜复核)
        ▼
┌──────────────────────────────────────────────────────────┐
│  Lab2350（硬件工程 + 固件 + WebUSB 上位机全栈项目）         │
│  V4.3.9 三板四层工程 · 827 脚网表 · 100 跨板触点 · 120 网   │
└──────────────────────────────────────────────────────────┘
```

| 联动实拍（V4.3.9 接口区与灯位改前改后） | 整机三板 STEP 总装 |
| :---: | :---: |
| ![MCX 与灯位改前改后](assets/lab2350/mcx-led-compare.png) | ![V4.3.9 总装 STEP](assets/lab2350/step-assembly.png) |

直达 Lab2350 对应工程：
- [Lab2350 主仓库（WebUSB 上位机 + 协议栈 + 固件）](https://github.com/Yvonne-OH/Lab2350)
- [V4.3.9 三板硬件交付目录](https://github.com/Yvonne-OH/Lab2350/tree/main/docs/hardware/RP2350B-MINI-A/V4.3.9) · [提交 `af73b4e`](https://github.com/Yvonne-OH/Lab2350/commit/af73b4e7cd22e7bc1296fe6b3950ddb641a32f95)
- [V4.3.4 基准交付目录（ESP32-C5-Zero + LM66100/TPS2553）](https://github.com/Yvonne-OH/Lab2350/tree/main/docs/hardware/RP2350B-MINI-A/V4.3.4)

---

## 核心交付物

| 模块 | 路径 | 说明 |
|---|---|---|
| **参赛展示前端** | [`web/index.html`](web/index.html) | Apple Pro Instrument 风格交互式工作台：9 阶段 Workflow 动态回放、许愿模拟器、演进图表、12 条踩坑经验库、Skill 浏览器与申报书一键复制 |
| **参赛申报书** | [`docs/SUBMISSION.md`](docs/SUBMISSION.md) | 严格对应参赛表单 4 大板块，正文 ≤ 2000 字，可一键复制粘贴提交 |
| **实战经验总结** | [`docs/EXPERIENCE.md`](docs/EXPERIENCE.md) | 总结自 Lab2350 V3 → V4.3.9 共 11 轮迭代的真实故障、根因与防呆经验 |
| **Workflow 规范** | [`docs/WORKFLOW.md`](docs/WORKFLOW.md) | 9 阶段闭环 DAG（含 S6 → S4/S5 修复回环与 `ABORT`/`HOLD` 出口） |
| **Agent Skill 包** | [`skills/pcb-copilot-lceda/`](skills/pcb-copilot-lceda/) | 通用 `SKILL.md`、6 份工程手册、`openai.yaml` 与 `pcb-wish-loop.workflow.json` |
| **通用安全与核验脚本** | [`scripts/`](scripts/) | `lceda_session_guard.py`（备份/哈希/关会话）、`gerber_continuity_summary.py`（实铜门禁）、`verify_bundle.py`（自检） |
| **实测数据快照** | [`scripts/data/lab2350_metrics.json`](scripts/data/lab2350_metrics.json) | 全部指标均提取自 Lab2350 真实 CSV/JSON 核验输出 |
| **验证路线图** | [`docs/ROADMAP.md`](docs/ROADMAP.md) | 诚实区分已数字验证、模型估算与实物 `HOLD` 项 |

## 实证指标（Lab2350 V4.3.9 基线）

- **827** 引脚 SCH↔PCB 逐脚零差异，**100/100** 跨板触点同网映射
- **0 / 0** 底板原生 DRC / 飞线（从 V3 的 **65** 条归零）
- **120** 底板命名网络 Gerber 实铜开路/短路/漏焊盘均为 **0**（V4.3.4 三板合计 **207** 网）
- **1,191** 个 STEP 实体总装布尔检查无新增干涉，**43** 项插拔包络无碰撞
- **0 mm²** 正背面丝印压阻焊开窗及字线交叠面积
- **¥207.50 / ¥232.71 / ¥362.83** 三档 BOM 成本对比（58 行 / 166 件）
- **物理状态维持 `HOLD`**：待打样、实际插头试插、板厂 DFM、电源热/反灌及高速/射频实测

## 安装 Skill 与本地预览

```sh
# 1. 安装到 Codex / Claude Code / 通用 .agents 目录
cp -R skills/pcb-copilot-lceda ~/.agents/skills/
# 或
cp -R skills/pcb-copilot-lceda ~/.claude/skills/

# 2. 运行包结构与申报书字数门禁自检（仅需 Python 标准库）
python3 scripts/verify_bundle.py

# 3. 本地预览参赛展示前端
python3 -m http.server 8765
# 浏览器打开 http://127.0.0.1:8765/web/
```

> 若希望通过 GitHub Pages 在线浏览前端，在仓库 `Settings → Pages` 中启用后访问 `/web/` 即可（前端全静态、零构建依赖、自带全部实图资源）。
