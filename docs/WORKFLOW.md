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
