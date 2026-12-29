# PCB Copilot 3.4.4 审查记录

相对 3.4.3，按根因归并 18 项。严重 0，高 7，中 9，低 2。代码与文档整改 15 项，保留 3 项工程阻塞。等级反映结果可信度、用户数据和交付风险。未经第三方安全认证。所有生成包保持 **HOLD**。

| 编号 | 等级 | 位置 | 原行为及风险 | 本版行为与复核入口 |
|---|---|---|---|---|
| 01 | 高 | server/hw_generator.py | 默认 DAQ 的 VREF_3V3 从 U4 到 C7 开路 | 增加通用逆序布线尝试。check_catalog.py 逐模板重建并读回 |
| 02 | 高 | scripts/check_catalog.py | 只要求 HOLD，布线或 CAM 失败仍可成功退出 | 至少 13 个模板，八项齐全且所有值严格为真，同时保持 HOLD |
| 03 | 高 | scripts/gerber_continuity_summary.py | 0.16 mm 项目可按 0.12 mm 放行，缺层间距或字符串假值可通过 | 取更严门槛，要求各已有层有效数值和严格布尔值。test_review.py 覆盖 0.14 mm、空值和非有限值 |
| 04 | 高 | server/workflow_runner.py S8 | 只读首份摘要，坏行可能不计 | 所有清单逐条查验，空、重复、错行、越界计失败。test_review.py |
| 05 | 高 | server/app.py、web/app.js | 取消保存后同端点密钥可能留盘 | 显式同意且未选择清除才能保存，切换端点重置选择。test_release.py、verify_runtime.py |
| 06 | 中 | server/app.py HTTP 入口 | 来源端口、重复长度、非对象输入约束不足 | 限本地对应端口，拒绝歧义帧、非对象及非整数通道数，错误不回显原文 |
| 07 | 中 | server/ai_client.py、scripts/verify_runtime.py | 未知协议回退，响应长度未设限，模拟只判断授权头存在 | 协议白名单、地址检查、4 MiB 上限，本机替身核对授权值。未验证付费服务 |
| 08 | 中 | server/parsers.py、project_scanner.py | 空板框出现 40×40 mm 假模型，解析异常静默 | 缺几何不生成替代板框，提示缺证与解析异常。test_review.py |
| 09 | 中 | server/workflow_runner.py、app.py、web/app.js | 模型回退、缺三维证据、损坏配置及历史提示不足 | 节点告警或脱敏日志，历史文本转义，补充操作失败提示 |
| 10 | 中 | server/studio.py | OLED 命中 LED | 限定 LED 左边界，独立验证显示板和灯板 |
| 11 | 中 | server/hw_generator.py、samples | 规划温升易被误作实测，部分空门禁或零成本显示通过 | 区分规划与实物，收紧缺值判断，按成本显示，重建样例 |
| 12 | 中 | .github/workflows/ci.yml、scripts/ci.sh | Actions 标签可漂移，优化模式可移除断言 | 固定提交，禁用优化模式，新增 JS 语法、版本、锁文件与资源检查 |
| 13 | 中 | scripts/native_review.py | 受控实验变量依赖前次循环赋值 | 每次会话初始化，保留改网、复开及非零退出检查 |
| 14 | 低 | web/data.js、index.html、app.js | 未用静态数据、隐藏图集与嵌入副本可能漂移 | 移除无引用数据，历史案例独立展示，check_web.cjs 比对六个副本与八个图片路径 |
| 15 | 低 | server、scripts、README、docs/SUBMISSION.md | 无用变量、入口标识与封装及视频口径不清 | 清理未用绑定，标注引脚评审模型、CI 前置及 3.3.0 与当前数据差异 |
| 16 | 高，保留 | scripts/native_review.py、默认采集板 | 原生 ATTRMATCHCODE 53 个位号 | 自建符号无可验证的库匹配关系，保留属性、告警及失败退出 |
| 17 | 高，保留 | scripts/repro_comparison.py、native_review.py | 比较响应出现 PCB 空侧，改网后旧铜线有间距问题 | 独立网表、导入返回值均不替代比较和原生 DRC。需编辑器侧确认与重新布线 |
| 18 | 中，保留 | server/candidates.json、docs/PINS.md | 7 类目标器件未获得合适候选 | 保留待选，需核对实物、接口和封装，不能推断市场无货 |

## 复核和发布范围

按 README 在隔离目录执行 CI、浏览器回读与可选原生实验。执行 PYTHONOPTIMIZE=1 ./scripts/ci.sh 应非零。默认模板数字门禁与原生编辑器验收独立。未承诺任意自定义参数可布通。

运行时使用 Python 标准库及浏览器原生 API。唯一 npm 开发依赖 playwright-core 1.66.1（Apache-2.0）用于浏览器测试，按锁文件校验并禁用安装钩子。项目许可见 LICENSE。保留既有公开历史案例，原生库对照工程、器件原始记录、测试截图、用户目录和本地交付包不进入源码。源码 ZIP 通过 export-ignore 省略既有 tools 媒体目录。
