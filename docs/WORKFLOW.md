> 本文描述 Agent 设计目标。工作台巡检只读执行，实际覆盖范围和未实现项见 [验收清单](ACCEPTANCE.md)。

# PCB Copilot 9 阶段闭环 Workflow 规范

机器可读定义见 [`skills/pcb-copilot-lceda/workflows/pcb-wish-loop.workflow.json`](../skills/pcb-copilot-lceda/workflows/pcb-wish-loop.workflow.json)。

```mermaid
flowchart LR
  S0["S0 需求解析与边界锁定"] --> S1["S1 基线盘点与 SHA-256 备份"]
  S1 --> S2["S2 约束与方案建模"]
  S2 --> S3["S3 原理图与库件同步"]
  S3 --> S4["S4 布局与器件调整"]
  S4 --> S5["S5 布线、圆弧与铺铜"]
  S5 --> S6{"S6 多维自动核验"}
  S6 -- "DRC/实铜/丝印未过（≤5轮）" --> S4
  S6 -- "走线间距/圆弧微调" --> S5
  S6 -- "通过" --> S7["S7 3D 装配与交付导出"]
  S7 --> S8["S8 归档、关会话与 HOLD 评审"]
  S1 -. "窗口冲突/备份失败" .-> ABORT(["ABORT 不写入"])
  S2 -. "硬约束冲突" .-> HOLD1(["HOLD 冲突报告"])
```

## 阶段门禁速查

| 阶段 | 核心工具/接口 | 必过门禁 | 失败出口 |
|---|---|---|---|
| S0 | 需求拆解 | 固定孔位、可移清单、授权边界明确 | 追问澄清 |
| S1 | `lceda-pro doctor / session list`、`lceda_session_guard.py` | 备份 + SHA-256 校验通过、副本隔离 | `ABORT_NO_MUTATION` |
| S2 | 数据手册、包络计算 | 与安装孔/板框/天线窗无硬冲突 | `HOLD_CONFLICT_REPORT` |
| S3 | `format validate`、`waitForAllDocsConsistent` | 零格式错误、必填字段完整、网表快照 | 回 S3 修复 |
| S4 | `pcb_PrimitiveComponent.modify` + `get` | 回读一致、极性旋转同步登记 | 回 S2 调方案 |
| S5 | `PCB_PrimitiveArc.create`、`rebuildAllCopperRegions` | 防 L2↔L16 层互换、弧退距合格、已落盘 | 回 S4 移件 |
| S6 | `PCB_Drc.check`、Gerber 审计、丝印审计 | 逐脚差 0、板间 100%、DRC/飞线 0、实铜开短漏 0 | 带坐标回 S4/S5 |
| S7 | STEP 布尔求交、插拔包络、HTML 导出 | 无新增干涉、包络通过、BOM/坐标同步 | 回 S4 |
| S8 | `shasum -a 256`、`session close --destroy` | CLI 会话清零、诚实四分类报告、Git 推送校验 | 保持 `HOLD` |


---

# v3.0：任意硬件一键开发 DAG 工作流

## 一、两套工作流的关系

| 工作流 | 入口 | 用途 |
|---|---|---|
| `pcb-wish-loop`（9 阶段） | 工作台 / AI 许愿 | 对**已有工程**做巡检、改动核验、HOLD 归档 |
| `hw-dev-<category>`（DAG） | 「一键开发」/「工作流」 | **从零生成任意硬件**：需求 → 架构 → 原理图 → 布局布线 → 生产资料 |

## 二、DAG 节点与并行调度

- 节点类型：`ai`（AI 规划/选型，未配 Key 自动降级确定性规则）、`gen`（生成）、`verify`（校验）、`export`（导出）、`gate`（人工门禁）。
- 依赖关系由 `deps` 声明，边自动推导；执行器按拓扑层**并行调度 3 路**，上游失败自动跳过下游。
- 支持：禁用节点（前端复选）、运行中取消、失败跳过、关键路径高亮。
- 实时性：SSE 推送 `started / plan / node / progress / done` 五类事件，运行快照持久化到 `~/.pcb-copilot/hw-runs/`。

## 三、品类与接口自适应

`server/workflow_defs.py` 会按品类追加专属节点（如电源板的「热设计与铜厚校核」、无线板的「天线净空与 RF 匹配」），
并按用户勾选的接口追加接口节点（USB 差分阻抗、RS485 终端匹配、CAN 终端电阻、以太网变压器等）。
因此**同一套引擎可以跑任意硬件**，节点数随方案自动伸缩。

## 四、门禁与诚实原则

所有门禁数字都来自真实计算，不接受"声明式通过"：

1. **ERC**：上拉、去耦配比、USB 差分完整性、位号唯一、供电路径；
2. **CAM 实铜**：对每层几何（焊盘/走线/过孔）做逐对距离计算，输出开路、短路、层内最小间距；
3. **布线完整性**：未布通的链路如实记入 `unrouted` 并让门禁失败；
4. **HOLD**：数字样机一律 `HOLD_DIGITAL_VERIFIED_PENDING_PHYSICAL`，投板前必须人工复核料号、结构与工艺。

## 五、产物目录

```text
<project>/
  spec/requirements.json          需求与指标冻结
  arch/architecture.json          功能框图 + 跨块网络 + 设计规则
  sch/Schematic1/P1.esch2         嘉立创真格式原理图（过 format validate 0 错 0 警）
  pcb/PCB1.epcb2                  布局 + 走线 + 过孔
  gerber/*.GKO|GTL|GBL|GTO        RS-274X 光绘
  bom/BOM.csv + bom/cost.json     物料清单与成本
  cpl/PickAndPlace.csv            贴片坐标
  verification/                   ERC / CAM 审计 / 3D 包络 / 接口包络
  production/                     制造说明 + SHA256SUMS
  report/                         开发报告 + 门禁结论
```
