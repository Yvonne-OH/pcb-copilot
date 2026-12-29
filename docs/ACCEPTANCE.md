# 仓库内验收范围

依据 docs/SUBMISSION.md、docs/WORKFLOW.md、Skill 工作流 JSON 和 scripts/verify_bundle.py。仓库未提供独立官方评分表。历史案例指标不能替代当前测试结果。

| 条目 | 实现与验证 | 状态 |
| --- | --- | --- |
| 独立工作台、样例及 Agent Skill | run-local.sh、标准库服务、示例完整文件夹、Skill 与九阶段 JSON、申报正文长度检查 | scripts/verify_bundle.py |
| 自然语言与 AI | 规则回填，聊天、巡检显式开启，6 个审阅角色 | scripts/verify_runtime.py 六角色用 OpenAI 兼容及 Ollama 本地模拟，另模拟 Anthropic 和 Gemini 协议 |
| 工程巡检 | S0–S8 解析、可选备份、格式、层清单、已有 CAM、视图数据及清单核对 | scripts/browser.cjs。S4 不编辑，S5 未实测内层互换 |
| 一键生成 | 13 个品类，11 个核心节点和按模板附加的人工复核节点 | scripts/check_catalog.py、smoke_oneclick.py |
| 可编辑交付 | .eprj3、.esch2、.epcb2、双层铜、过孔钻孔、OBJ、BOM、CPL、报告、ZIP | server/readback.py 检查引脚、焊盘、线段、孔径、中心、金额、清单 |
| 交互与失败 | 导航、实时进度、终止和重试、中断恢复、动态绘图、导出回读 | scripts/browser.cjs，使用临时端口和独立状态 |
| 安全与负例 | 原生嵌套失败、缺字段、错误孔径、网络篡改、空审计、跨源请求、越界路径、密钥 | scripts/test_release.py、verify_runtime.py |
| 原生实验 | lceda-pro 4.1.140，在临时目录生成 Orchid-Logger 100×90 mm 采集板，打开、关闭、复开，按网络、层、宽度及线段覆盖比较 | 3.4.3 默认采集板 53 件、744 段线、121 过孔。同步实验检查真实改网、保存与复开。ATTRMATCHCODE、网表比较及改网后残留铜线待解决，脚本非零，HOLD |
| 生产及扩展目标 | 编辑器原生同步与保存的完整性（可用 --sync 做隔离实验）、内层电气一致性、完整厂商封装和生产层、STEP 实体、物理样机 | 未验收，禁止放行 |

标准库运行时无第三方 Python 依赖。浏览器开发测试依赖 playwright-core（Apache-2.0），仅锁定版本和校验值，不分发依赖或浏览器。EDA 客户端由使用方另行安装和授权。项目源代码沿用 MIT，历史硬件图片、演示配乐和第三方标志的独立再许可范围未核实，提交或另行传播前请核对。当前源码包不包含旧版视频和报价目录 assets/lab2350/tools，保留知识库所需图片。
