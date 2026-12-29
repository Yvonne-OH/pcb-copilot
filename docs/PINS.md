# 3.4.3 引脚评审边界

默认 auto 仅在 sensor_hub、RP2350B、温湿度/气压/VOC、1–4 通道、5V 或 USB-5V、3.3V、USB + UART + I2C 时选择 pin-review。其他组合和其他模板按 concept 输出逻辑图。显式 pin-review 不兼容时拒绝。两者都保持 HOLD。板框最小 82 × 66 mm。3、4 通道分别将最小板宽增加到 78 和 90 mm，为排针和稳压器预留布线空间。检查 verification/pin_map.json 的 mode、逐位号编号和网络。空网络表示明确未用端子。概念图不能用于核对实体脚数或下单。

- [RP2350 数据手册](https://datasheets.raspberrypi.com/rp2350/rp2350-datasheet.pdf) 图 3 与 [C42415655](https://www.lcsc.com/product-detail/C42415655.html) 对照，QFN80 每侧 20 脚，中心接地记作 81。GPIO0/1、4/5 接 UART 和 I²C，其余 44 个 GPIO 不接。供电、内核、启动、调试、QSPI、晶体和 USB 参考 [硬件设计指南](https://datasheets.raspberrypi.com/rp2350/hardware-design-with-rp2350.pdf) 第 2–5 节。保留 3.3 µH、33 Ω 滤波、退耦、12 MHz 晶体及 USB 串阻。
- [BME680](https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bme680-ds001.pdf) 表 24、图 14，[ADS1115](https://www.ti.com/lit/ds/symlink/ads1115.pdf) VSSOP，[USBLC6-2](https://www.st.com/resource/en/datasheet/usblc6-2.pdf) 和 [C165948](https://www.lcsc.com/product-detail/C165948.html) 按端子建模。USB 供电与数据共用一个插座，合并触点按封装编号，四个外壳端子接地。
- server/candidates.json 按 LCSC 编号去重。可按 https://www.lcsc.com/product-detail/C2040.html 的格式替换编号核对。supplier_footprint 为供应商封装，footprint 为本地描述。价格为估值，历史冲突编号仅供追溯。无编号的器件需重新选型。[AON6410-VB](https://www.lcsc.com/product-detail/C29779253.html) 是 VBsemi 型号，不得视为其他厂商同名器件。
- 本地符号、焊盘、三维包络由代码构建。未绑定厂商库源。未解决 ATTRMATCHCODE、原生比较差异。端子数相等不能证明封装适用。USB 外壳槽孔、排针实物装配、阻焊、钢网、电源线宽、电流与温升、VREG 回路、晶体负载、阻抗、ESD 和真实装配未通过验证。禁止投产。
- 运行 README 中的 CI 和原生实验。open、edited、after-import、reopen 记录两侧直接网表、比较、线段及过孔，原生几何单位 mil。U2.77 从 UART_TX 改为 TX_PROBE，PCB 引脚必须先保持原值，导入后随原理图改变并在复开时保留。旧铜线不动，导入并未完成重新布线。任何比较差异、ERC 或 DRC 都保留非零退出。

## 3.4.3 目录复核

[Würth 61000418221 数据手册](https://www.we-online.com/components/products/datasheet/61000418221.pdf) 给出 2.54 mm 间距、交错端子和 7.62 mm 跨距。J2–J6 按 [C6095811 公共库](https://easyeda.com/api/products/C6095811/components?version=6.4.19.5) 顶视排列，评审铜面采用 1 × 2.2 mm、中心偏移 ±1.8 mm，与手册 3 mm 推荐焊盘长度存在差异，待工艺复核。未复制厂商图形或将本地焊盘标为原厂认证。目录还新增 2×5 排针、24P FPC、两种端子、两种电容、两种电阻、两种电感、32.768 kHz 晶体和绿灯候选。端子系列变更需重新选型验证。仅概念模板的候选不能据此推断焊盘数或安装方式。

未选项为板边 MMCX、带变压器 RJ45、星形 1W LED、SSD1306 OLED、ST7789 显示模组、ILI9341 显示模组及 FT6236 触摸模组。接口、针序、机械尺寸或公开料号证据不足。保留历史候选隔离字段。
