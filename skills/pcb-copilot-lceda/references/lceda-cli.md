# 嘉立创 EDA Pro CLI 操作与实战坑点

实测基线：`JLCEDA Pro 4.1.140.8cc86230`。每次换版先运行本地帮助，不凭记忆猜 API 参数。

## 标准探测命令

```sh
command -v lceda-pro
lceda-pro --help
lceda-pro doctor
lceda-pro session list
lceda-pro doc api --class-name 'PCB_PrimitiveComponent' --method-name 'modify'
lceda-pro doc api --class-name 'PCB_PrimitiveArc' --method-name 'create'
lceda-pro doc api --class-name 'PCB_Drc' --method-name 'check'
lceda-pro format validate --file '<path/to/P1.esch2>'
```

## 实战验证过的 7 个关键坑点

1. **移件必须回读验证**
   - 直接写坐标或未回读可能导致画布与持久化不一致。
   - 必须调用 `eda.pcb_PrimitiveComponent.modify(id, ...)`，再按 `id` 执行 `get()` 核对坐标、层、旋转角、焊盘坐标和网络。
   - 若涉及 LED/二极管旋转（如 V4.3.9 中 D6/D7 `0° → 180°`），必须同步刷新 `PickAndPlace.csv` 并标注料带极性复核。

2. **自动布线会互换 L2 ↔ L16 层号**
   - 在本机 `ULTRA_FAST` 自动布线模式下曾出现 L2（GBL）与 L16（G2）走线层互换。
   - **禁止全局盲换层号**：须按物理叠层（L1/GTL、L15/G1、L16/G2、L2/GBL）逐网分层和过孔起止层回读复核。
   - 复杂板（如 `Bottom_IO`）自动布线易提前终止，需注入 `softLimitSeconds` 钩子控制预算并在后处理逐网检查。

3. **直接生成 `.esch2` 的必填字段缺失**
   - `sch_PrimitiveText.create` 生成的 `TEXT` 记录可能缺少 `strikeout: false`，导致 `format validate` 报错。
   - 任何程序生成的 `.esch2` / `.epcb2` 在打开保存前必须跑 `lceda-pro format validate --file '<file>'`。

4. **`sys_Tool.netlistComparison` 不可单独依赖**
   - 传文档 ID 时曾返回空 PCB 侧，传文件参数曾调用失败。
   - 可靠做法：分别导出原理图网表、PCB 网表与独立焊盘回读数据，先按 `位号 + 脚号` 核对，统一 Unique ID 后再按 `UID + 位号 + 脚号` 复核（保留空网）。

5. **保存与重开的“假成功”陷阱**
   - `invoke` 返回 `ok: true` 仅说明脚本执行未抛异常；`pcb_Document.save()` 返回 `true` 也只代表接口未报错。
   - 正确验收链路：`rebuildAllCopperRegions()` → `save()` → 检查磁盘文件哈希/时间戳 → `session close --destroy` → 重新 `open` → 回读网表/DRC/Gerber。

6. **原生 DRC 检查与分组树**
   - `PCB_Drc.check(true, false, false)` 返回布尔汇总；第三参传 `true` 可获取分组详情树。
   - 逐叶展开并记录类别、对象对、层和坐标；**不要把 `Device/Device` 警报统一当作丝印误报**。

7. **会话泄漏与并发写冲突**
   - 源工程和同 ID 副本禁止同时在两个窗口编辑；不要抢占用户打开的 GUI 窗口（查看 `session list` 的 `origin` 字段）。
   - 每次任务收尾或异常退出时必须执行：
     ```sh
     lceda-pro session close --session '<sid>' --destroy
     lceda-pro session list
     ```
