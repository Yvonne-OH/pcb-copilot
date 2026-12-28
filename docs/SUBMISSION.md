# PCB Copilot · 一键式许愿项目（参赛申报书）

- **项目名称**：PCB Copilot —— 基于嘉立创 EDA CLI 的 AI 全流程硬件设计与自动化验证助手（一键式许愿项目）
- **独立参赛仓库**：[Yvonne-OH/pcb-copilot](https://github.com/Yvonne-OH/pcb-copilot)
- **联动验证载体**：[Yvonne-OH/Lab2350（RP2350B-MINI-A 三板四层测量仪器）](https://github.com/Yvonne-OH/Lab2350)
- **表单字数控制**：下方标记区正文严格 **≤ 2000 字**，可直接整段复制填入参赛表单。

<!-- SUBMISSION_BODY_START -->
1. 场景与痛点：
面向嵌入式硬件与多层/多板 PCB 迭代环节。从需求拆解、原理图同步、布局布线，到 DRC、Gerber 实铜核验、3D 装配检查及资料导出，链路长且高度依赖经验。高密度多板堆叠中，哪怕只把底板缩短 5 mm 或调整一个接口位置，都会引发器件干涉、丝印压窗、阻焊连窗与贴片极性风险；且大模型直接操作 EDA 易出现“返回 ok:true 但未落盘”“自动布线层互换”“删规则凑零 DRC”等事故。

2. 核心功能：
交付一套**零外部依赖、开箱可运行的通用 AI 硬件工作台（`./start.sh`）**、Agent Skill（`pcb-copilot-lceda`）与 9 阶段闭环 Workflow：
（1）通用工程扫描与多 AI API 接入：支持导入任意本地 `.eprj3`/Gerber/PDF/STEP 工程，可自由接入 OpenAI、DeepSeek、通义千问、智谱、Kimi、Claude、Gemini、Ollama 或自定义兼容端点（未配 Key 自动降级本地规则规划）；
（2）实时交互与执行进度：提供 AI 对话许愿与 SSE 实时进度控制台，实际执行需求解析、SHA-256 备份、`.esch2` 格式校验、Gerber 实铜门禁、3D 场景刷新并持久化运行记录；
（3）内置三大真实工程预览器：`.esch2` 源文件解析与 PDF 原理图预览、纯 Canvas RS-274X Gerber 2D 多层交互视图（图层开关/平移缩放/mm 坐标）、零依赖 Canvas 3D 堆叠旋转与分层爆炸视图；
（4）任意硬件一键开发 + 可视化工作流：10 类硬件品类 × 参数化器件库，一句话需求即生成嘉立创真格式 `.esch2`（`lceda-pro format validate` 0 错 0 警）、Gerber/BOM/CPL/3D 与生产资料包；DAG 工作流按依赖并行调度，实时节点看板 + 门禁（开路/短路/间距均为真实几何逐对复核）；
差异点：不是静态展示页，也不是只绑死单一工程的脚本，而是可面向任意硬件工程运行、且内建“备份 + 回读 + 防层互换 + 实铜复核 + 诚实 HOLD”安全门禁的工程级工作台。

3. EDA 接入方案：
以嘉立创 EDA 专业版 CLI（`lceda-pro V4.1.140`）为执行底座，使用 Python 3 标准库实现 `server/`（REST + SSE + 安全文件路由）与真实解析器（JLCEDA `||` NDJSON 格式 `.esch2/.epcb2` 与 RS-274X Gerber）。支持 `doctor/session list/format validate/close --destroy` 与隔离副本备份，检出 `TEXT.strikeout` 缺失、防 `L2↔L16` 层互换；无 CLI 环境亦可优雅降级运行规划、静态检查、Gerber 与 2D/3D 预览。

4. 预期交付与验证：
最终交付独立开源仓库 `Yvonne-OH/pcb-copilot`：① 一键可运行前后端工作台与内置通用示例工程 `Demo_Sensor`（含故意埋入的 `.esch2` 缺陷，启动即跑通检出）；② 可安装 `pcb-copilot-lceda` Skill 与 Workflow JSON；③ 备份守卫与 Gerber 门禁脚本；④ 与自主硬件全栈项目 `Yvonne-OH/Lab2350`（RP2350B + ESP32-C5 三板四层仪器）联动验证：
- 827 引脚 SCH↔PCB 零差异，100/100 跨板触点同网；
- 原生 DRC 65→0、飞线 0，ERC 710→6（V4 阶段）；
- 底板 120 网 Gerber 实铜开/短/漏均 0（V4.3.4 三板共 207 网）；
- 1,191 个 STEP 实体装配无新增干涉，43 项插拔包络无碰撞；
- 正背面丝印压阻焊开窗为 0，BOM 三方案 ¥207.50–¥362.83（58 行/166 件）。
后续维持 `HOLD`，拟通过实际打样、插头试插、板厂 DFM 与电源/射频/高速实测完成物理闭环。
<!-- SUBMISSION_BODY_END -->
