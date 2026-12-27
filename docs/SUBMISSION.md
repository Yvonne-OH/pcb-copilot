# PCB Copilot · 一键式许愿项目（参赛申报书）

- **项目名称**：PCB Copilot —— 基于嘉立创 EDA CLI 的 AI 全流程硬件设计与自动化验证助手（一键式许愿项目）
- **独立参赛仓库**：[Yvonne-OH/pcb-copilot](https://github.com/Yvonne-OH/pcb-copilot)
- **联动验证载体**：[Yvonne-OH/Lab2350（RP2350B-MINI-A 三板四层测量仪器）](https://github.com/Yvonne-OH/Lab2350)
- **表单字数控制**：下方标记区正文严格 **≤ 2000 字**，可直接整段复制填入参赛表单。

<!-- SUBMISSION_BODY_START -->
1. 场景与痛点：
面向嵌入式硬件与多层/多板 PCB 迭代环节。从需求拆解、器件选型、原理图同步、布局布线，到 DRC、Gerber 实铜核验、3D 装配检查及生产资料导出，链路长且高度依赖经验。高密度多板堆叠中，哪怕只把底板缩短 5 mm 或调整一个接口位置，都会引发器件干涉、丝印压窗、阻焊连窗、层间回流断裂与贴片极性风险；传统人工改板易漏检且返工周期长。同时，直接让大模型操作 EDA 容易出现“返回成功但未落盘”“自动布线层互换”“放宽规则凑零 DRC”等工程事故。

2. 核心功能：
交付一套面向嘉立创 EDA 专业版的 AI Agent Skill（pcb-copilot-lceda）与 9 阶段闭环 Workflow（Wish → Backup → Constraint → SCH Sync → Layout → Route/Arc → Multi-Verify Repair Loop → 3D/Export → Archive/HOLD）：
（1）自然语言需求转约束：把“缩窄板宽”“四口改 90° 侧插”“外露灯位与丝印居中对齐”等口语需求拆解为固定孔位、可移器件清单与净空硬约束；
（2）受控改板与圆弧优化：原子移件并强制回读，支持原生相切圆弧走线与退距检查，撤除无依据方折蛇形；
（3）多维自动验证与修复回环：串联原理图/PCB 逐脚网表、跨板触点映射、原生 DRC/飞线、四层 Gerber 实铜连通与异铜岛间距、正背面丝印净空检查，失败自动带坐标回流修复；
（4）多板 3D 装配与离线交付：自动完成 STEP 跨组求交、接口插拔包络分析、BOM 多方案成本对比、同尺度前后对照图与交互式 HTML 总览；
差异点：不同于单纯“生成脚本/画草图”的 AI 工具，本方案内建“改前 SHA-256 备份 + 禁止删规则 + 重开回读 + 实铜复核 + 诚实标注 HOLD/退步项”的工程级安全门禁。

3. EDA 接入方案：
以嘉立创 EDA 专业版 CLI（lceda-pro V4.1.140）为统一执行底座，结合 Python/JS 几何计算脚本与可复用 Agent Skills（兼容 Codex、Claude Code、OpenCode、Antigravity）。通过 lceda-pro doctor/session 管理隔离副本会话，避免抢占用户窗口；写 .esch2/.epcb2 前先跑 format validate 校验必填字段（如补齐 TEXT.strikeout）；通过 invoke 调用 pcb_PrimitiveComponent.modify（强制 get 回读）、PCB_PrimitiveArc.create、rebuildAllCopperRegions 与 PCB_Drc.check 分组树，并以逐网分层校验防范自动布线 L2↔L16 层互换；收尾自动关闭并销毁会话，执行 SHA-256 全量校验。

4. 预期交付与验证：
最终交付四类可运行成果：① 可安装的 pcb-copilot-lceda Skill 包与机器可读 Workflow JSON；② 通用备份/会话守卫、Gerber 门禁汇总与自检脚本；③ 面向评审的精美交互式前端工作台（含 Workflow 动态回放、许愿模拟器、演进图表、踩坑经验库与申报书一键复制）；④ 真实工程验证与复盘文档。
已以自主设计的 Lab2350（RP2350B + ESP32-C5，三板四层堆叠，含双路示波器/AWG/12 路逻辑分析）完成 V3→V4.3.9 共 11 轮迭代验证：
- 827 引脚 SCH↔PCB 逐脚零差异，100/100 跨板触点同网；
- 底板原生 DRC 65→0、飞线 0，ERC 警告 710→6（V4 阶段）；
- 120 个底板命名网络 Gerber 实铜开路/短路/漏焊盘均为 0（V4.3.4 三板共 207 网）；
- 1,191 个 STEP 实体装配检查无新增干涉，43 项插拔包络无碰撞；
- 正背面丝印压阻焊开窗面积均为 0，BOM 三方案覆盖 ¥207.50–¥362.83（58 行/166 件）。
后续维持 HOLD，拟通过实际打样、Ø7.50/8.00 mm 插头试插、板厂 DFM、4.75V 电源热/反灌及高速/射频实测完成物理闭环验证。
<!-- SUBMISSION_BODY_END -->
