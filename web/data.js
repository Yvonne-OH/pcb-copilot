window.PCB_COPILOT_DATA = {
  repoUrl: "https://github.com/Yvonne-OH/pcb-copilot",
  labRepoUrl: "https://github.com/Yvonne-OH/Lab2350",
  labV439Url: "https://github.com/Yvonne-OH/Lab2350/tree/main/docs/hardware/RP2350B-MINI-A/V4.3.9",
  labCommitUrl: "https://github.com/Yvonne-OH/Lab2350/commit/af73b4e7cd22e7bc1296fe6b3950ddb641a32f95",

  kpis: [
    { label: "SCH↔PCB 逐脚核对", value: "827", sub: "零差异 · 保留空网", led: "green" },
    { label: "跨板对插触点", value: "100/100", sub: "20 + 40 + 40 同网映射", led: "green" },
    { label: "原生 DRC / 飞线", value: "0 / 0", sub: "V3 65 条 → V4.3.9 归零", led: "green" },
    { label: "Gerber 实铜网络", value: "120", sub: "开/短/漏均 0（三板 207）", led: "green" },
    { label: "STEP 3D 实体", value: "1,191", sub: "43 项插拔包络无碰撞", led: "amber" },
    { label: "最低单套 BOM", value: "¥207.50", sub: "方案 A · 58 行 / 166 件", led: "blue" }
  ],

  wishes: [
    {
      id: "align-leds",
      label: "V4.3.9 外露灯位与丝印对齐",
      prompt: "把底板外露区的两颗指示灯和 R55 向内对齐，下面驱动件跟上方灯珠对正，三个 MCX 接口名称横排居中，保持 7.92 mm 间距。",
      stages: ["S0", "S1", "S2", "S4", "S5", "S6", "S7", "S8"],
      deltas: [
        { k: "D7 / D6 / R55", v: "Y 58.23 → 57.40 mm (-0.83)" },
        { k: "R41 / R40", v: "Y 57.72 → 57.40 mm (-0.32)" },
        { k: "Q1 / R7", v: "Y 55.76 → 53.92 mm (-1.84)" },
        { k: "LED 贴装角", v: "D6/D7 旋转 0° → 180°（已告警）" },
        { k: "ESP_5V_EN 实铜间距", v: "0.119866 → 0.120563 mm PASS" }
      ],
      image: "../assets/lab2350/mcx-led-compare.png",
      caption: "V4.3.8 与 V4.3.9 同视角对照：MCX 间距保持 7.92 mm，STAT / PWR / RP USB 横排齐平。",
      caveat: "HOLD：D6/D7 已旋转 180°，贴片前须核对 PickAndPlace.csv 与料带方向；正面一处丝印距过孔孔边约 0.00915 mm 待板厂确认。"
    },
    {
      id: "side-ports",
      label: "V4.3.8 四口 90° 侧插与 MCX 拉宽",
      prompt: "把 J5–J8 四个接口全部改成 90° 沿短边侧插，尽可能拉开三个 MCX 的距离，解决相邻阻焊连窗。",
      stages: ["S0", "S1", "S2", "S4", "S5", "S6", "S7", "S8"],
      deltas: [
        { k: "MCX 相邻中心距", v: "7.30 → 7.92 mm (+0.62)" },
        { k: "6 mm 方形座体净距", v: "1.30 → 1.92 mm" },
        { k: "Ø6.50 插头包络净距", v: "0.80 → 1.42 mm" },
        { k: "相邻地焊盘铜间距", v: "0.06 → 0.68 mm" },
        { k: "阻焊开窗间距", v: "-0.0416 → +0.5784 mm（分开）" }
      ],
      image: "../assets/lab2350/j5-j8-compare.png",
      caption: "J5–J8 短边侧插局部同尺度对照：地脚阻焊由连窗彻底转为独立开窗。",
      caveat: "HOLD：四个侧插座采用简化 STEP 模型；若实物插头包胶直径达 Ø8.00 mm 将重叠 0.08 mm，须实物试插。"
    },
    {
      id: "shorten-5mm",
      label: "V4.3.5 底板接口端缩短 5 mm",
      prompt: "只缩短底板 J5–J8 接口端 5.00 mm，顶板、中板、三板共轴安装孔和模拟前端保持不变。",
      stages: ["S0", "S1", "S2", "S4", "S5", "S6", "S7", "S8"],
      deltas: [
        { k: "Bottom_IO 外框尺寸", v: "42.00 × 72.05 → 67.05 mm" },
        { k: "三板共轴 NPTH 孔", v: "(7.10/42.90, 3.05/42.90) 锁定" },
        { k: "冲突预检拦截", v: "拒绝会切焊盘的移孔方案" },
        { k: "板间连接器映射", v: "100/100 同网未破坏" }
      ],
      image: "../assets/lab2350/short-edge-top.png",
      caption: "缩短后的 42.00 × 67.05 mm 底板接口短边俯视图。",
      caveat: "HOLD：RP USB 与接口壳体 Y 向投影余量仅 0.16 mm，需带壳与实际线缆联调确认。"
    },
    {
      id: "esp32-c5",
      label: "V4.3.4 切换微雪 ESP32-C5-Zero",
      prompt: "顶板开发板更换为微雪 ESP32-C5-Zero 无排针版，同步更新封装、天线净空窗与供电保护（LM66100 + TPS2553）。",
      stages: ["S0", "S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8"],
      deltas: [
        { k: "开发板切换", v: "ESP32-C3 → ESP32-C5-Zero (SKU 34599)" },
        { k: "天线四层净空铣窗", v: "13.85 × 5.65 mm · 铜交叠 0 mm²" },
        { k: "供电与防反灌升级", v: "SS14 → LM66100 · U3 → TPS2553" },
        { k: "三板原生 DRC", v: "Top 0 / Mid 0 / Bottom 0" }
      ],
      image: "../assets/lab2350/esp32-c5-alignment.png",
      caption: "ESP32-C5-Zero 封装对位核查：P4 位置按微雪背面照片仿射拟合（残差约 0.075 mm）。",
      caveat: "HOLD：4.75 V 输入时 +5V_ESP ≥4.6 V 压降、限流、温升及双频 Wi-Fi 6 / BLE 整机射频均待实物验证。"
    }
  ],

  gallery: [
    { src: "../assets/lab2350/mcx-led-compare.png", title: "MCX 与灯位改前改后", desc: "V4.3.8 → V4.3.9 同视角基准对照" },
    { src: "../assets/lab2350/short-edge-top.png", title: "四口短边俯视", desc: "CH1 IN · CH2 IN · AWG OUT · J5" },
    { src: "../assets/lab2350/short-edge-front.png", title: "四口短边正视", desc: "90° 侧插平行板面沿 −Y 插入" },
    { src: "../assets/lab2350/step-assembly.png", title: "三板 STEP 总装", desc: "1,191 个实体 · 仅 3 组预期对插" },
    { src: "../assets/lab2350/step-exploded.png", title: "三板 STEP 分层", desc: "Top · Mid · Bottom 堆叠结构" },
    { src: "../assets/lab2350/bottom-gerber-front.png", title: "底板正面实导 Gerber", desc: "120 命名网络 · 开/短/漏均 0" },
    { src: "../assets/lab2350/esp32-c5-alignment.png", title: "ESP32-C5-Zero 对位", desc: "18×28 mm · 天线窗四层无铜" },
    { src: "../assets/lab2350/j5-j8-compare.png", title: "J5–J8 局部对照", desc: "阻焊开窗 -0.0416 → +0.5784 mm" }
  ],

  stages: [
    {
      id: "S0",
      phase: "Plan",
      name: "需求解析与边界锁定",
      short: "需求解析",
      x: 42, y: 120,
      inputs: "自然语言许愿指令、交接文档、当前版本基线",
      outputs: "change_spec、锁定边界清单、只读/写入授权标记",
      tools: "需求拆解模板 · 约束核对表",
      gates: ["明确允许移动器件清单", "明确禁止修改的孔位/板框/模拟区", "明确不含未授权下单与发布"],
      fail: "边界模糊或与授权冲突时立即追问，不进入写操作。",
      caseNote: "V4.3.9 将“灯位更居中”精确拆解为 D7/D6/R55 下移 0.83 mm、R40/R41 对齐 57.40 mm、Q1/R7 下移 1.84 mm，锁定四口与安装孔不动。",
      logs: [
        ["cmd", "$ pcb-copilot parse --wish '对齐外露 LED、驱动件与 MCX 丝印'"],
        ["ok",  "✓ locked: outline=42.00x67.05mm, NPTH=4x Ø2.20mm, ports=J5..J8"],
        ["ok",  "✓ movable: [D6, D7, R55, R40, R41, Q1, R7] (7 parts)"],
        ["warn","! policy: digital-review only · NO auto-order / NO auto-publish"]
      ]
    },
    {
      id: "S1",
      phase: "Guard",
      name: "基线盘点与安全备份",
      short: "备份守卫",
      x: 158, y: 120,
      inputs: "工程目录 (.eprj3)、规则、配套脚本、上版交付",
      outputs: "带时间戳备份目录、SHA256SUMS、只读基线快照",
      tools: "lceda-pro doctor · session list · lceda_session_guard.py",
      gates: ["确认未抢占用户 GUI 窗口", "备份文件数与 SHA-256 校验通过", "所有编辑仅在隔离副本打开"],
      fail: "ABORT_NO_MUTATION：任一冲突或备份失败直接终止，源工程零写入。",
      caseNote: "V4.3.8 改前创建 backups/438_20261227_141640 并通过 244 项 SHA-256 复核；V4 改前保留 307 项 V3 完整回退点。",
      logs: [
        ["cmd", "$ lceda-pro doctor && lceda-pro session list"],
        ["ok",  "✓ JLCEDA Pro 4.1.140.8cc86230 ready · 0 active user conflicts"],
        ["cmd", "$ python3 scripts/lceda_session_guard.py backup --src projects --dst backups --tag v439"],
        ["ok",  "✓ backup verified: 244/244 SHA-256 matched · isolated copy opened"]
      ]
    },
    {
      id: "S2",
      phase: "Plan",
      name: "约束与方案建模",
      short: "约束建模",
      x: 274, y: 120,
      inputs: "基线快照、器件数据手册、机械/射频包络",
      outputs: "高速 SI 约束表、移件方案、净空预算",
      tools: "数据手册 · 包络几何脚本",
      gates: ["安装孔/板框/天线窗无硬冲突", "插头直径与模型误差假设显式写出"],
      fail: "HOLD_CONFLICT_REPORT：发现硬冲突即停机报告（如 V4.3.5 预检拦下会切断焊盘的移孔方案）。",
      caseNote: "V4.3.5 缩短底板预检发现移孔方案会切断贴片焊盘且 J6–J8 落到板外，立即停机输出冲突报告，避免盲改。",
      logs: [
        ["cmd", "$ pcb-copilot check-constraints --preset bottom-5mm"],
        ["warn","! candidate MH3/MH4 shift rejected: intersects SMD pads & J6-J8 PTH"],
        ["ok",  "✓ accepted constraint: keep NPTH (7.10/42.90, 3.05/42.90), trim +Y end only"],
        ["ok",  "✓ MCX envelope sensitivity: Ø6.50 -> 1.42mm, Ø7.50 -> 0.42mm, Ø8.00 -> -0.08mm"]
      ]
    },
    {
      id: "S3",
      phase: "Build",
      name: "原理图与库件同步",
      short: "原理图同步",
      x: 390, y: 120,
      inputs: "方案变更、.esch2 源数据、选型器件库",
      outputs: "通过格式校验的原理图、逐脚网表基线",
      tools: "lceda-pro format validate · waitForAllDocsConsistent",
      gates: ["format validate 零错误/零警告", "补齐 TEXT.strikeout 等必填字段", "导出双网表并保留空网快照"],
      fail: "回流 S3 修复缺失字段或属性差异，禁止跳过直接强推 PCB。",
      caseNote: "V4 将 Bottom 拆为 3 页清晰功能图，ERC 警告 710 → 6；V4.3.4 同步更新 LM66100 / TPS2553 与 ESP32-C5-Zero 引脚映射。",
      logs: [
        ["cmd", "$ lceda-pro format validate --file Bottom_IO/P1.esch2"],
        ["ok",  "✓ schema valid · TEXT.strikeout verified · 0 errors / 0 warnings"],
        ["cmd", "$ pcb-copilot snapshot-netlist --boards Top,Mid,Bottom"],
        ["ok",  "✓ 827 pins captured (Top 107 · Mid 215 · Bottom 505) incl. NC nets"]
      ]
    },
    {
      id: "S4",
      phase: "Build",
      name: "布局与器件调整",
      short: "布局调整",
      x: 506, y: 120,
      inputs: "网表基线、移件计划、丝印对齐要求",
      outputs: "新器件坐标/角度、极性旋转变更日志",
      tools: "pcb_PrimitiveComponent.modify · get() 强制回读",
      gates: ["每次 modify 后必须按 ID 重新 get() 校验", "极性件旋转同步标记 PickAndPlace 复核"],
      fail: "坐标偏移或碰撞时回退至 S2 重新分配走廊。",
      caseNote: "V4.3.9 共移 7 颗器件，D6/D7 从 0° 旋转至 180°，全部经过 modify + get() 二次核对。",
      logs: [
        ["cmd", "$ lceda-pro invoke --fn eda.pcb_PrimitiveComponent.modify --refs D6,D7,R55"],
        ["ok",  "✓ applied dy=-0.83mm, D6/D7 rot 0° -> 180°"],
        ["cmd", "$ lceda-pro invoke --fn eda.pcb_PrimitiveComponent.get --verify"],
        ["ok",  "✓ readback exact match: 7/7 coords, layers & pad nets confirmed"]
      ]
    },
    {
      id: "S5",
      phase: "Build",
      name: "布线、圆弧与铺铜",
      short: "布线圆弧",
      x: 622, y: 120,
      inputs: "更新后布局、高速 SI 与回流约束表",
      outputs: "已重铺并落盘的 .epcb2 工程",
      tools: "PCB_PrimitiveArc.create · rebuildAllCopperRegions · save",
      gates: ["逐网核验 L1/L15/L16/L2 防层互换", "圆弧满足 t=R·tan(θ/2) 退距约束", "保存前全板重铺并核对文件哈希"],
      fail: "间距不足或布线拥堵时回退 S4 微调无源件位置。",
      caseNote: "V4.1 底板全改原生相切圆弧，U22 时钟底板段 95.3 → 35.7 mm；V4.3.9 修复回环中将 ESP_5V_EN 拐点左移 0.18 mm。",
      logs: [
        ["cmd", "$ lceda-pro invoke --fn eda.pcb_PrimitiveArc.audit"],
        ["ok",  "✓ layer stack verified: L1/GTL · L15/G1 · L16/G2 · L2/GBL (no L2↔L16 swap)"],
        ["cmd", "$ lceda-pro invoke --fn eda.pcb_PrimitivePour.rebuildAllCopperRegions"],
        ["ok",  "✓ copper rebuilt · saved · disk sha256 updated"]
      ]
    },
    {
      id: "S6",
      phase: "Verify",
      name: "多维自动核验与修复回环",
      short: "多维核验",
      x: 738, y: 120,
      inputs: "关闭重开后的工程会话、实导 Gerber 包",
      outputs: "DRC 报告、cam_audit.json、丝印净空 JSON、线长对比",
      tools: "PCB_Drc.check · gerber_continuity_summary.py · 丝印求交",
      gates: ["SCH↔PCB 逐脚差异 = 0", "跨板 100/100 同网", "原生 DRC = 0 且飞线 = 0", "Gerber 开/短/漏 = 0", "丝印压开窗面积 = 0"],
      fail: "携精确坐标/网名自动回流 S4/S5 修复（上限 5 轮），严禁删规则。",
      caseNote: "V4.3.9 首轮 DRC=0 但实铜扫描捕获 ESP_5V_EN 距 +5V_SYS 焊盘 0.119866 mm；回环移拐点 0.18 mm 后复验达 0.120563 mm。",
      logs: [
        ["cmd", "$ lceda-pro invoke --fn eda.pcb_Drc.check --args '[true,false,true]'"],
        ["ok",  "✓ native DRC=0 · rats=0 · pin_diff=0/505 · mating=100/100"],
        ["cmd", "$ python3 scripts/gerber_continuity_summary.py --audit cam_audit.json --min-gap 0.12"],
        ["err", "✗ round-1 FAIL: GTL ESP_5V_EN ↔ +5V_SYS = 0.119866 mm (< 0.120) -> loop S5"],
        ["ok",  "✓ round-2 PASS: GTL 0.120563 | G1 0.202361 | G2 0.124688 | GBL 0.125673 mm"]
      ]
    },
    {
      id: "S7",
      phase: "Deliver",
      name: "3D 装配与离线交付导出",
      short: "3D 与导出",
      x: 854, y: 120,
      inputs: "通过实铜验证的 Gerber、BOM、STEP 模型",
      outputs: "单板/整机 STEP、Gerber ZIP、PickAndPlace、对照图、离线 HTML",
      tools: "STEP 布尔求交 · 插拔包络脚本 · HTML 总览生成器",
      gates: ["跨组求交无新增干涉", "插拔包络无碰撞", "BOM 与贴片坐标同步本版", "同尺度改前/改后图齐备"],
      fail: "发生新增机械干涉时回退 S4 调整布局。",
      caseNote: "V4.3.9 完成 1,191 个 STEP 实体、15 组跨组求交与 43 项插拔包络核查，并导出 8.1 MB 离线 HTML 总览。",
      logs: [
        ["cmd", "$ pcb-copilot audit-assembly --step RP2350B_V4.3.9_Side_HOLD.step"],
        ["ok",  "✓ 1,191 solids · 15 cross-group tests (only 3 expected mating pairs)"],
        ["ok",  "✓ 43/43 insertion envelopes clear (Ø6.50 mm MCX model assumption)"],
        ["ok",  "✓ exported Gerber_HOLD.zip, BOM, PickAndPlace, compare PNGs & HTML"]
      ]
    },
    {
      id: "S8",
      phase: "Release",
      name: "归档、关会话与 HOLD 评审",
      short: "归档/HOLD",
      x: 970, y: 120,
      inputs: "全套交付物、验证 JSON、Git 工作区",
      outputs: "SHA256SUMS、四分类评审报告、远端 Commit",
      tools: "shasum -a 256 · session close --destroy · gh api",
      gates: ["全部 CLI 会话销毁且 session list 为空", "SHA256SUMS 全量通过", "诚实标注已验证 / 估算 / 退步 / HOLD"],
      fail: "任一核验未闭环均保持 HOLD 标识。",
      caseNote: "Lab2350 V4.3.9 已推送 109/109 文件至 GitHub commit af73b4e，所有临时 EDA 会话清空，物理状态保持 HOLD。",
      logs: [
        ["cmd", "$ python3 scripts/lceda_session_guard.py close-cli-sessions"],
        ["ok",  "✓ all CLI sessions destroyed · residual processes: 0"],
        ["cmd", "$ shasum -a 256 -c SHA256SUMS"],
        ["ok",  "✓ integrity verified · final state: HOLD_DIGITAL_VERIFIED_PENDING_PHYSICAL"]
      ]
    }
  ],

  versions: [
    { version: "V3", drc: 65, title: "初版三板可布通基线", date: "2026-12-26", detail: "50 mm 板宽，存在 23 处方折 U 形蛇形、710 条 ERC 警告与 65 条原生 DRC。" },
    { version: "V4", drc: 64, title: "原理图重排与撤蛇形", date: "2026-12-26", detail: "Bottom 拆为 3 页清晰功能图，ERC 710→6；撤掉 23 处方折蛇形，非焊盘直角 Mid 100 / Bottom 136 归零，LA CH0 177.4→78.0 mm；诚实记录 ADC2 与时钟极差略有放大。" },
    { version: "V4.1", drc: 63, title: "原生相切圆弧布线", date: "2026-12-26", detail: "全面采用原生 PCB_PrimitiveArc；U22 时钟底板段从 95.3 缩至 35.7 mm，过孔 7→4。" },
    { version: "V4.2", drc: 48, title: "缩窄至 42 mm + 9 对测试点", date: "2026-12-26", detail: "三板宽度 50→42 mm（缩 16%），底板背面新增 18 个测试/地探位。" },
    { version: "V4.3", drc: 3, title: "侧向操作件与焊盘重排", date: "2026-12-26", detail: "编码器/按键改为侧向操作并均衡焊盘间距，三板 DRC 骤降至仅 3 条导入变更提示。" },
    { version: "V4.3.4", drc: 0, title: "C5-Zero + 理想二极管升级", date: "2026-12-27", detail: "顶板换微雪 ESP32-C5-Zero，SS14→LM66100、U3→TPS2553；三板原生 DRC 全部归零，207 命名网络实铜零开短路。" },
    { version: "V4.3.5", drc: 0, title: "底板接口端缩短 5.00 mm", date: "2026-12-27", detail: "底板 42.00×72.05→67.05 mm，预检拦下冲突移孔方案，保住三板共轴孔与模拟前端。" },
    { version: "V4.3.8", drc: 0, title: "四口 90° 侧插 + MCX 拉宽", date: "2026-12-27", detail: "MCX 中心距 7.30→7.92 mm，地脚阻焊从 -0.0416 mm 连窗改善至 +0.5784 mm 独立开窗。" },
    { version: "V4.3.9", drc: 0, title: "外露灯位与丝印居中对齐", date: "2026-12-27", detail: "D6/D7/R55 下移 0.83 mm 并旋转 180°，1,191 STEP 实体 / 43 项包络无新增干涉，109 文件已推送 GitHub。" }
  ],

  lengthSpread: [
    { group: "ADC1 数据", v3: 26.622, v4: 17.192 },
    { group: "ADC2 数据", v3: 40.894, v4: 43.880 },
    { group: "ADC 双路时钟", v3: 63.212, v4: 63.486 },
    { group: "DAC 含 CLK", v3: 45.593, v4: 43.242 },
    { group: "LA 输入", v3: 67.471, v4: 30.743 },
    { group: "LA 输出", v3: 34.585, v4: 28.713 }
  ],

  layerGaps: [
    { layer: "GTL (L1 顶层)", gap: 0.120563 },
    { layer: "G1 (L15 地参考)", gap: 0.202361 },
    { layer: "G2 (L16 内信号)", gap: 0.124688 },
    { layer: "GBL (L2 底层)", gap: 0.125673 }
  ],

  bomPlans: [
    { name: "方案 A（瑞盟替代 + 淘宝 SW1）", cost: 207.50, note: "MS9280 / MS9708 降本" },
    { name: "方案 B（瑞盟替代 + 立创直采）", cost: 232.71, note: "SW1 改为立创商城" },
    { name: "方案 C（全原厂 ADI + 立创）", cost: 362.83, note: "AD9280 + AD9708 原厂" }
  ],

  matrix: {
    passed: [
      "三板 827 引脚 SCH↔PCB 逐脚零差异（保留空网）",
      "板间 100/100 对插触点按镜像最近焊盘同网映射",
      "底板原生 DRC 0、飞线 0（V4.3.9 重开回读）",
      "底板 120 命名网络 Gerber 实铜开路/短路/漏焊盘为 0",
      "18 个测试点实铜连通核验全部通过",
      "正背面丝印压阻焊开窗及字线交叠面积均为 0",
      "1,191 个 STEP 实体总装布尔检查无新增干涉",
      "43 项接口插拔包络无碰撞（Ø6.50 mm 假设）"
    ],
    estimated: [
      "四个 90° 侧插座采用简化 STEP 包络模型",
      "ESP32-C5-Zero P4 位置按背面照片仿射拟合（残差约 0.075 mm）",
      "BOM 成本按 5 套裸板均摊与公开参考价估算",
      "RP USB 与接口壳体 Y 向投影余量仅 0.16 mm"
    ],
    hold: [
      "MCX 实物插头与包胶（Ø7.50 / Ø8.00 mm）及线缆试插",
      "板厂四层压合叠层、GTL 0.120563 mm 与丝印距孔边 0.00915 mm DFM",
      "D6 / D7 旋转 180° 后的贴片料带极性人工首件复核",
      "4.75 V 输入下 +5V_ESP 压降、限流、温升与防反灌实测",
      "ESP32-C5 双频射频与 ADC / DAC / LA 高速时序实板波形"
    ]
  },

  experiences: [
    { cat: "EDA CLI", sev: "高危", title: "invoke 返回 ok:true ≠ 工程落盘", problem: "调用 API 返回 ok:true 或 save() 返回 true，但重开工程后修改可能未持久化。", fix: "强制四步：modify() → get() 逐字段回读 → rebuildAllCopperRegions()+save() → session close 后重开回读并导 Gerber。", code: "eda.pcb_PrimitiveComponent.modify(id, patch)\nconst check = await eda.pcb_PrimitiveComponent.get(id)" },
    { cat: "EDA CLI", sev: "高危", title: "会话泄漏与用户窗口并发写冲突", problem: "异常退出留下隐藏 CLI 会话，或与用户 GUI 并行打开同 ID 工程互相覆盖。", fix: "操作前查 session list 区分 origin: cli/user；只在隔离副本工作；收尾自动 close --destroy。", code: "python3 scripts/lceda_session_guard.py close-cli-sessions\nlceda-pro session list" },
    { cat: "布线与圆弧", sev: "高危", title: "ULTRA_FAST 自动布线互换 L2 ↔ L16", problem: "四层板自动布线后底层与内信号层发生互换；复杂底板易提前退出。", fix: "严禁全局盲换层号；逐网核验物理层映射（GTL/G1/G2/GBL）与过孔起止层；复杂板注入 softLimitSeconds。", code: "layers = ['GTL(L1)', 'G1(L15)', 'G2(L16)', 'GBL(L2)']\nassert_via_span_matches_stack(net_segments)" },
    { cat: "原理图与格式", sev: "中危", title: "sch_PrimitiveText.create 缺 strikeout 字段", problem: "直接生成 .esch2 的 TEXT 记录缺少必填字段 strikeout: false，导致 format validate 失败。", fix: "写入源数据后必须执行 lceda-pro format validate，自动补齐必填字段后再打开保存。", code: "lceda-pro format validate --file Bottom_IO/P1.esch2" },
    { cat: "原理图与格式", sev: "高危", title: "netlistComparison 不能作唯一仲裁", problem: "传入文档 ID 时 PCB 侧曾返回空，文件参数调用失败。", fix: "独立导出 SCH/PCB 网表与焊盘回读数据，先按位号+脚号比对，统一 UID 后二次复核并保留空网。", code: "diff_by_ref_pin(sch_nets, pcb_pads, keep_nc=True)" },
    { cat: "布线与圆弧", sev: "中危", title: "先撤无依据方折蛇形再谈等长", problem: "V3 含 23 处 8 mil 方折蛇形，制造连续直角与平行耦合且未绑定真实时序。", fix: "V4 全撤重整，非焊盘直角 Mid 100 / Bottom 136 归零；LA CH0 总长 177.4 → 78.0 mm。", code: "# 退距校验: t = R * tan(theta / 2)\nassert t1 + t2 <= seg_len - quant_margin" },
    { cat: "布线与圆弧", sev: "中危", title: "圆弧计长禁止按弦长估算", problem: "R=1 mm 的 90° 圆弧若按弦长 1.4142 mm 计长，每拐角低估 0.1566 mm。", fix: "重开读取 LINE+ARC，使用解析弧长 s = R|φ|，临界间距以 0.0001 mm 弓高复算。", code: "arc_len = R * abs(sweep_rad)  # R=1,90° => 1.5708 mm" },
    { cat: "Gerber 实铜", sev: "高危", title: "DRC=0 仍可能在实铜里撞线", problem: "V4.3.9 初版底板 DRC=0，但实铜审计发现 ESP_5V_EN 距 +5V_SYS 焊盘仅 0.119866 mm。", fix: "将四层 Gerber 实铜建图与异铜岛间距设为必过门禁；左移拐点 0.18 mm 后达 0.120563 mm。", code: "python3 scripts/gerber_continuity_summary.py \\\n  --audit cam_audit.json --min-gap 0.12" },
    { cat: "丝印与装配", sev: "高危", title: "相邻 MCX 阻焊连窗风险", problem: "V4.3.7 中心距 7.30 mm 时相邻地脚开窗为 -0.0416 mm（连窗）。", fix: "拉开至 7.92 mm 后，阻焊开窗恢复为 +0.5784 mm，地焊盘铜间距增至 0.68 mm。", code: "GTS/GBS mask_bridge: -0.0416 mm -> +0.5784 mm" },
    { cat: "丝印与装配", sev: "高危", title: "LED 旋转 180° 的贴片极性风险", problem: "V4.3.9 将 D6/D7 下移 0.83 mm 的同时旋转 0° → 180°，沿用旧坐标会反贴。", fix: "交付头醒目标注本版 PickAndPlace.csv 与料带 1 脚极性核对要求。", code: "D6,D7: rot 0° -> 180° (L=pin2 anode, R=pin1 cathode)" },
    { cat: "丝印与装配", sev: "中危", title: "丝印不能只靠肉眼，要算真实面积交集", problem: "高密度板丝印易压阻焊开窗或贴近裸露过孔。", fix: "量化丝印压开窗/越界/字线交叠（均要求 0 mm²），并显式标注距过孔 0.00915 mm 待 DFM。", code: "assert text_mask_overlap_mm2 == 0.0\nassert ink_past_outline_mm2 == 0.0" },
    { cat: "工程门禁", sev: "关键", title: "诚实的 HOLD 胜过虚假的 100% 合格", problem: "零飞线不等于可量产；隐瞒简化模型假设或退步项会放大实物翻车概率。", fix: "统一采用四分类汇报：已数字验证 / 模型估算 / 退步项 / 实物 HOLD，附 SHA256SUMS。", code: "status: HOLD_DIGITAL_VERIFIED_PENDING_PHYSICAL" }
  ],

  skillFiles: [
    {
      path: "skills/pcb-copilot-lceda/SKILL.md",
      content: `---
name: pcb-copilot-lceda
description: 基于嘉立创 EDA 专业版 CLI（lceda-pro）的 AI 全流程硬件设计与自动化验证技能。
---

# PCB Copilot · 嘉立创 EDA 全流程硬件设计技能

沉淀自 Lab2350（RP2350B-MINI-A 三板四层测量仪器）V3 → V4.3.9 共 11 轮实战。

## 9 阶段闭环工作流
S0 需求解析与边界锁定
S1 基线盘点与 SHA-256 备份
S2 约束与方案建模（冲突即停机）
S3 原理图与库件同步（format validate）
S4 布局与器件调整（modify + get 回读）
S5 布线、圆弧与铺铜（防 L2↔L16 互换）
S6 多维自动核验与修复回环（≤5 轮）
S7 3D 装配与离线交付导出
S8 归档、关会话与 HOLD 评审

## 硬性红线
- 绝不在原工程直接写入；改前必须校验 SHA-256 备份
- 绝不把 invoke ok:true 当成落盘成功
- 绝不删除规则或隐藏退步项凑零 DRC
- 每次结束必须执行 session close --destroy`
    },
    {
      path: "skills/pcb-copilot-lceda/workflows/pcb-wish-loop.workflow.json",
      content: `{
  "schema_version": "1.0",
  "id": "pcb-wish-loop",
  "eda_runtime": { "cli": "lceda-pro", "verified_version": "4.1.140.8cc86230" },
  "stages": [
    "S0 需求解析与边界锁定",
    "S1 基线盘点与安全备份 -> fail: ABORT_NO_MUTATION",
    "S2 约束与方案建模 -> fail: HOLD_CONFLICT_REPORT",
    "S3 原理图与库件同步 (format validate)",
    "S4 布局与器件调整 (modify + get 回读)",
    "S5 布线、圆弧与铺铜 (rebuildAllCopperRegions)",
    "S6 多维自动核验 (DRC / Gerber / 丝印) -> loop S4/S5",
    "S7 3D 装配与离线交付导出 (STEP / 包络 / HTML)",
    "S8 归档、关会话与 HOLD 评审"
  ],
  "exit_states": [
    "ABORT_NO_MUTATION",
    "HOLD_CONFLICT_REPORT",
    "HOLD_DIGITAL_VERIFIED_PENDING_PHYSICAL"
  ]
}`
    },
    {
      path: "skills/pcb-copilot-lceda/references/lceda-cli.md",
      content: `# 嘉立创 EDA Pro CLI 实战要点

1. modify() 后必须按 ID 重新 get() 校验坐标、层、角度和网络。
2. ULTRA_FAST 自动布线曾出现 L2 ↔ L16 互换，必须逐网复核物理层。
3. sch_PrimitiveText.create 缺 strikeout:false，写盘前跑 format validate。
4. sys_Tool.netlistComparison 曾返回空 PCB 侧，须独立导双网表+焊盘比对。
5. save() 返回 true 只代表调用无异常，必须重开工程并导出 Gerber 验证。
6. 收尾执行 lceda-pro session close --session '<sid>' --destroy。`
    },
    {
      path: "skills/pcb-copilot-lceda/references/arc-geometry.md",
      content: `# 原生相切圆弧几何验收

t = R * tan(θ / 2)   // 两侧切点退距
s = R * θ            // 真实解析弧长
ΔL = s - 2t          // 相比尖角缩短量

核算基准例 (R=1 mm, 90°):
- 退距 t = 1.0000 mm
- 弧长 s = 1.5708 mm（若误按弦长 1.4142 会低估 0.1566 mm）
- 双弯共享直段 1.5 mm 时需要 2.0 mm，不成立！

临界铜间距扫描弓高：max_arc_sagitta_mm = 0.0001（每象限 80 段）。`
    },
    {
      path: "skills/pcb-copilot-lceda/references/bom-cost-dfm.md",
      content: `# BOM、丝印与实铜门禁

Lab2350 Bottom_IO 四层 Gerber 实铜（V4.3.9）：
- 命名网络 120 个：opens=0, shorts=0, missing_pads=0
- 测试点 TP1–TP18 全部连通通过
- GTL 0.120563 mm | G1 0.202361 mm | G2 0.124688 mm | GBL 0.125673 mm

丝印检查（正背面）：
- 压阻焊开窗面积 = 0 mm²
- 字线交叠面积 = 0 mm²
- 正面距过孔孔边约 0.00915 mm（待板厂 DFM 确认）

BOM（58 行 / 166 件）：
- 方案 A ¥207.50 | 方案 B ¥232.71 | 方案 C ¥362.83`
    },
    {
      path: "scripts/lceda_session_guard.py",
      content: `#!/usr/bin/env python3
# 1) 创建带时间戳备份并生成 SHA256SUMS
python3 scripts/lceda_session_guard.py backup --src projects --dst backups --tag v439

# 2) 复核备份哈希清单
python3 scripts/lceda_session_guard.py verify-manifest --manifest backups/.../SHA256SUMS

# 3) 仅关闭 origin=="cli" 的会话，绝不误关用户 GUI 窗口
python3 scripts/lceda_session_guard.py close-cli-sessions`
    }
  ],

  submissionSections: [
    {
      title: "1. 场景与痛点",
      body: `面向嵌入式硬件与多层/多板 PCB 迭代环节。从需求拆解、器件选型、原理图同步、布局布线，到 DRC、Gerber 实铜核验、3D 装配检查及生产资料导出，链路长且高度依赖经验。高密度多板堆叠中，哪怕只把底板缩短 5 mm 或调整一个接口位置，都会引发器件干涉、丝印压窗、阻焊连窗、层间回流断裂与贴片极性风险；传统人工改板易漏检且返工周期长。同时，直接让大模型操作 EDA 容易出现“返回成功但未落盘”“自动布线层互换”“放宽规则凑零 DRC”等工程事故。`
    },
    {
      title: "2. 核心功能",
      body: `交付一套面向嘉立创 EDA 专业版的 AI Agent Skill（pcb-copilot-lceda）与 9 阶段闭环 Workflow（Wish → Backup → Constraint → SCH Sync → Layout → Route/Arc → Multi-Verify Repair Loop → 3D/Export → Archive/HOLD）：
（1）自然语言需求转约束：把“缩窄板宽”“四口改 90° 侧插”“外露灯位与丝印居中对齐”等口语需求拆解为固定孔位、可移器件清单与净空硬约束；
（2）受控改板与圆弧优化：原子移件并强制回读，支持原生相切圆弧走线与退距检查，撤除无依据方折蛇形；
（3）多维自动验证与修复回环：串联原理图/PCB 逐脚网表、跨板触点映射、原生 DRC/飞线、四层 Gerber 实铜连通与异铜岛间距、正背面丝印净空检查，失败自动带坐标回流修复；
（4）多板 3D 装配与离线交付：自动完成 STEP 跨组求交、接口插拔包络分析、BOM 多方案成本对比、同尺度前后对照图与交互式 HTML 总览；
差异点：不同于单纯“生成脚本/画草图”的 AI 工具，本方案内建“改前 SHA-256 备份 + 禁止删规则 + 重开回读 + 实铜复核 + 诚实标注 HOLD/退步项”的工程级安全门禁。`
    },
    {
      title: "3. EDA 接入方案",
      body: `以嘉立创 EDA 专业版 CLI（lceda-pro V4.1.140）为统一执行底座，结合 Python/JS 几何计算脚本与可复用 Agent Skills（兼容 Codex、Claude Code、OpenCode、Antigravity）。通过 lceda-pro doctor/session 管理隔离副本会话，避免抢占用户窗口；写 .esch2/.epcb2 前先跑 format validate 校验必填字段（如补齐 TEXT.strikeout）；通过 invoke 调用 pcb_PrimitiveComponent.modify（强制 get 回读）、PCB_PrimitiveArc.create、rebuildAllCopperRegions 与 PCB_Drc.check 分组树，并以逐网分层校验防范自动布线 L2↔L16 层互换；收尾自动关闭并销毁会话，执行 SHA-256 全量校验。`
    },
    {
      title: "4. 预期交付与验证",
      body: `最终交付四类可运行成果：① 可安装的 pcb-copilot-lceda Skill 包与机器可读 Workflow JSON；② 通用备份/会话守卫、Gerber 门禁汇总与自检脚本；③ 面向评审的精美交互式前端工作台（含 Workflow 动态回放、许愿模拟器、演进图表、踩坑经验库与申报书一键复制）；④ 真实工程验证与复盘文档。
已以自主设计的 Lab2350（RP2350B + ESP32-C5，三板四层堆叠，含双路示波器/AWG/12 路逻辑分析）完成 V3→V4.3.9 共 11 轮迭代验证：
- 827 引脚 SCH↔PCB 逐脚零差异，100/100 跨板触点同网；
- 底板原生 DRC 65→0、飞线 0，ERC 警告 710→6（V4 阶段）；
- 120 个底板命名网络 Gerber 实铜开路/短路/漏焊盘均为 0（V4.3.4 三板共 207 网）；
- 1,191 个 STEP 实体装配检查无新增干涉，43 项插拔包络无碰撞；
- 正背面丝印压阻焊开窗面积均为 0，BOM 三方案覆盖 ¥207.50–¥362.83（58 行/166 件）。
后续维持 HOLD，拟通过实际打样、Ø7.50/8.00 mm 插头试插、板厂 DFM、4.75V 电源热/反灌及高速/射频实测完成物理闭环验证。`
    }
  ]
};
