"""任意硬件品类目录 + 参数化器件库 / 设计规则（零依赖，供一键开发生成器使用）。

设计原则：
1. 「任意硬件」= 品类模板 × 参数组合 × 自由需求文本，全部本地确定性可推导，无需联网；
2. 器件库带 LCSC 候选料号与估算单价，但一律标注 confidence，最终以「物料可购性」门禁留给人确认；
3. 设计规则（线宽/铜厚/间距/阻抗/温升）按电流、层数、温度等级推导，输出到 design_rules.json。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

__all__ = ["CATEGORIES", "CATEGORY_INDEX", "get_categories", "merge_params", "build_design"]

# ---------------------------------------------------------------------------
# 通用参数（每个品类都会附加）
# ---------------------------------------------------------------------------
COMMON_PARAMS: list[dict[str, Any]] = [
    {"key": "mode", "label": "建模范围", "type": "select", "options": ["auto","concept","pin-review"], "default":"auto"},
    {"key": "name", "label": "项目代号", "type": "text", "default": "", "help": "留空则按品类自动生成，如 SensorHub-A1"},
    {"key": "board_length", "label": "板长", "type": "number", "default": 60, "unit": "mm", "min": 20, "max": 250},
    {"key": "board_width", "label": "板宽", "type": "number", "default": 42, "unit": "mm", "min": 15, "max": 250},
    {"key": "layers", "label": "铜层数", "type": "select", "default": 4, "options": [2, 4, 6]},
    {"key": "vin", "label": "输入供电", "type": "select", "default": "USB-5V",
     "options": ["USB-5V", "5V", "12V", "24V", "3.3V", "锂电池-4.2V"]},
    {"key": "vcore", "label": "逻辑电平", "type": "select", "default": "3.3V", "options": ["3.3V", "1.8V", "5V"]},
    {"key": "max_current", "label": "整板最大电流", "type": "number", "default": 1.0, "unit": "A", "min": 0.1, "max": 40},
    {"key": "interfaces", "label": "对外接口", "type": "multi", "default": ["USB", "UART", "I2C"],
     "options": ["USB", "UART", "I2C", "SPI", "SWD", "RS485", "CAN", "以太网", "SDIO", "模拟输入", "PWM"]},
    {"key": "mounting_holes", "label": "安装孔（M2.5）", "type": "toggle", "default": True},
    {"key": "impedance_control", "label": "阻抗控制（差分 90Ω）", "type": "toggle", "default": False},
    {"key": "temp_grade", "label": "温度等级", "type": "select", "default": "工业级 -40~85℃",
     "options": ["消费级 0~70℃", "工业级 -40~85℃", "车规级 -40~105℃"]},
]

# ---------------------------------------------------------------------------
# 器件库：value / footprint / 单价(¥) / 高度 / 占位 / LCSC 候选料号
# confidence: known=公开常见料号；candidate=候选需人工核对；none=需人工选型
# ---------------------------------------------------------------------------
LIB: dict[str, dict[str, Any]] = {
    "MCU_RP2350B": {"value": "RP2350B", "footprint": "QFN-80-EP 10x10", "price": 12.0, "h": 0.9, "w": 10.0, "d": 10.0, "kind": "mcu",
                    "confidence": "candidate", "note": "双核 Cortex-M33 + HAZ3，12 PIO"},
    "MCU_RP2040": {"value": "RP2040", "footprint": "QFN-56", "price": 6.5, "h": 0.9, "w": 7.0, "d": 7.0, "kind": "mcu",
                   "confidence": "candidate"},
    "MCU_ESP32S3": {"value": "ESP32-S3-WROOM-1-N8", "footprint": "MOD-SMD", "price": 16.0, "h": 3.1, "w": 18.0, "d": 25.5, "kind": "mcu",
                    "confidence": "candidate", "note": "带 PCB 天线净空区"},
    "MCU_STM32G0": {"value": "STM32G0B1CET6", "footprint": "LQFP-48", "price": 13.0, "h": 1.2, "w": 9.0, "d": 9.0, "kind": "mcu",
                    "historical_code": "C529319", "confidence": "candidate"},
    "MCU_CH32V303": {"value": "CH32V303VCT6", "footprint": "LQFP-100", "price": 9.0, "h": 1.2, "w": 14.0, "d": 14.0, "kind": "mcu",
                     "historical_code": "C921821", "confidence": "candidate"},
    "MCU_STM32F103": {"value": "STM32F103C8T6", "footprint": "LQFP-48", "price": 7.5, "h": 1.2, "w": 9.0, "d": 9.0, "kind": "mcu",
                      "confidence": "known", "note": "经典 Cortex-M3"},
    "MCU_STM32F407": {"value": "STM32F407VGT6", "footprint": "LQFP-100", "price": 32.0, "h": 1.2, "w": 14.0, "d": 14.0, "kind": "mcu",
                      "historical_code": "C18290", "confidence": "candidate", "note": "Cortex-M4 168MHz"},
    "MCU_ESP32C3": {"value": "ESP32-C3-WROOM-02-N4", "footprint": "MOD-SMD", "price": 9.5, "h": 3.1, "w": 18.0, "d": 20.0, "kind": "mcu",
                    "confidence": "candidate", "note": "RISC-V + Wi-Fi/BLE"},
    "MCU_ESP32C6": {"value": "ESP32-C6-WROOM-1-N4", "footprint": "MOD-SMD", "price": 13.0, "h": 2.4, "w": 13.2, "d": 16.6, "kind": "mcu",
                    "confidence": "candidate", "note": "Wi-Fi 6 / 802.15.4"},
    "MCU_CH32V203": {"value": "CH32V203C8T6", "footprint": "LQFP-48", "price": 4.5, "h": 1.2, "w": 9.0, "d": 9.0, "kind": "mcu",
                     "historical_code": "C855127", "confidence": "candidate", "note": "沁恒 RISC-V"},
    "MCU_GD32F303": {"value": "GD32F303CCT6", "footprint": "LQFP-48", "price": 10.0, "h": 1.2, "w": 9.0, "d": 9.0, "kind": "mcu",
                     "historical_code": "C108648", "confidence": "candidate", "note": "兆易 Cortex-M4"},
    "MCU_W801": {"value": "W801", "footprint": "QFN-68", "price": 8.0, "h": 0.9, "w": 8.0, "d": 8.0, "kind": "mcu",
                 "historical_code": "C726552", "confidence": "candidate", "note": "联盛德 Wi-Fi/BLE"},
    "MCU_RP2350A": {"value": "RP2350A", "footprint": "QFN-60", "price": 10.0, "h": 0.9, "w": 7.0, "d": 7.0, "kind": "mcu",
                    "confidence": "candidate", "note": "双核 M33 + HAZ3"},

    "LDO_3V3": {"value": "AMS1117-3.3", "footprint": "SOT-223", "price": 0.6, "h": 1.7, "w": 6.5, "d": 3.5, "kind": "power",
                "confidence": "known"},
    "LDO_1V8": {"value": "ME6217-1.8", "footprint": "SOT-23-5", "price": 0.5, "h": 1.1, "w": 3.0, "d": 3.0, "kind": "power",
                "historical_code": "C103483", "confidence": "candidate"},
    "BUCK_5V": {"value": "MP1584EN", "footprint": "SOIC-8", "price": 2.2, "h": 1.7, "w": 6.0, "d": 5.0, "kind": "power",
                "historical_code": "C92488", "confidence": "candidate"},
    "BUCK_12V": {"value": "LM2596S-ADJ", "footprint": "TO-263-5", "price": 3.8, "h": 4.5, "w": 10.0, "d": 8.5, "kind": "power",
                 "historical_code": "C347316", "confidence": "candidate"},
    "BUCK_24V": {"value": "XL4015", "footprint": "TO-263-5", "price": 3.2, "h": 4.5, "w": 10.0, "d": 8.5, "kind": "power",
                 "historical_code": "C746517", "confidence": "candidate"},
    "ISO_DCDC": {"value": "B0505S-1WR3", "footprint": "SIP-4", "price": 9.0, "h": 4.0, "w": 11.6, "d": 6.0, "kind": "power",
                 "historical_code": "C133474", "confidence": "candidate", "note": "1W 隔离"},

    "USBLC6": {"value": "USBLC6-2SC6", "footprint": "SOT-23-6", "price": 0.8, "h": 1.1, "w": 3.0, "d": 3.0, "kind": "protect",
               "confidence": "known"},
    "FUSE_PTC": {"value": "NSMD010", "footprint": "1812", "price": 0.5, "h": 1.3, "w": 4.5, "d": 3.2, "kind": "protect",
                 "historical_code": "C136813", "confidence": "candidate"},
    "TVS_5V": {"value": "SMBJ5.0A", "footprint": "DO-214AA", "price": 0.6, "h": 2.3, "w": 5.6, "d": 4.3, "kind": "protect",
               "historical_code": "C113058", "confidence": "candidate"},
    "DIODE_SS34": {"value": "SS34", "footprint": "SMA", "price": 0.4, "h": 2.3, "w": 5.3, "d": 4.3, "kind": "protect",
                   "historical_code": "C8678", "confidence": "known"},

    "XTAL_12M": {"value": "12MHz CL10pF", "footprint": "3225-4P", "price": 1.2, "h": 0.8, "w": 3.2, "d": 2.5, "kind": "clock",
                 "historical_code": "C114658", "confidence": "candidate"},
    "XTAL_32K": {"value": "32.768kHz", "footprint": "3215-2P", "price": 0.9, "h": 0.8, "w": 3.2, "d": 1.5, "kind": "clock",
                 "historical_code": "C32882", "confidence": "candidate"},
    "LDO_PWR_LED": {"value": "LED-GREEN", "footprint": "0603", "price": 0.1, "h": 0.6, "w": 1.6, "d": 0.8, "kind": "led",
                    "historical_code": "C2286", "confidence": "known"},

    "CONN_USB_C": {"value": "TYPE-C-31-M-12", "footprint": "USB-C-SMD", "price": 1.6, "h": 3.2, "w": 9.0, "d": 7.4, "kind": "conn",
                   "confidence": "candidate"},
    "CONN_HDR_2X5": {"value": "Header-2x5-1.27", "footprint": "HDR-2X5", "price": 1.1, "h": 5.0, "w": 8.9, "d": 3.2, "kind": "conn",
                     "historical_code": "C393645", "confidence": "candidate"},
    "CONN_HDR_1X4": {"value": "Header-1x4-2.54", "footprint": "HDR-1X4", "price": 0.4, "h": 8.5, "w": 10.2, "d": 2.5, "kind": "conn",
                     "historical_code": "C2327", "confidence": "known"},
    "CONN_SCREW_2P": {"value": "KF301-2P-5.08", "footprint": "TERM-2P", "price": 0.7, "h": 8.0, "w": 10.2, "d": 6.4, "kind": "conn",
                      "historical_code": "C474882", "confidence": "candidate"},
    "CONN_SCREW_4P": {"value": "KF301-4P-5.08", "footprint": "TERM-4P", "price": 1.3, "h": 8.0, "w": 20.3, "d": 6.4, "kind": "conn",
                      "historical_code": "C474886", "confidence": "candidate"},
    "CONN_MMCX": {"value": "MMCX-EDGE", "footprint": "MMCX-EDGE", "price": 3.5, "h": 3.2, "w": 6.0, "d": 6.0, "kind": "conn",
                  "historical_code": "C2847478", "confidence": "candidate", "note": "射频同轴"},
    "CONN_FPC_24": {"value": "FPC-24P-0.5", "footprint": "FPC-24", "price": 1.2, "h": 1.5, "w": 17.0, "d": 5.5, "kind": "conn",
                    "historical_code": "C3039723", "confidence": "candidate"},

    "SENSOR_BME680": {"value": "BME680", "footprint": "LGA-8", "price": 18.0, "h": 1.0, "w": 3.0, "d": 3.0, "kind": "sensor",
                      "historical_code": "C200823", "confidence": "candidate", "note": "温湿度/气压/VOC"},
    "SENSOR_SHT40": {"value": "SHT40-AD1B", "footprint": "DFN-4", "price": 8.0, "h": 0.9, "w": 1.5, "d": 1.5, "kind": "sensor",
                     "historical_code": "C2913828", "confidence": "candidate"},
    "SENSOR_ICM42688": {"value": "ICM-42688-P", "footprint": "LGA-14", "price": 12.0, "h": 0.9, "w": 2.5, "d": 2.5, "kind": "sensor",
                        "historical_code": "C2683330", "confidence": "candidate", "note": "6 轴 IMU"},
    "SENSOR_BH1750": {"value": "BH1750FVI", "footprint": "SOP-6", "price": 3.5, "h": 1.1, "w": 3.0, "d": 1.6, "kind": "sensor",
                      "historical_code": "C37516", "confidence": "candidate"},
    "SENSOR_BMP390": {"value": "BMP390", "footprint": "LGA-10", "price": 12.0, "h": 0.9, "w": 2.0, "d": 2.0, "kind": "sensor",
                      "historical_code": "C2683329", "confidence": "candidate"},
    "ADC_ADS1115": {"value": "ADS1115IDGSR", "footprint": "VSSOP-10", "price": 12.0, "h": 1.1, "w": 3.0, "d": 3.0, "kind": "analog",
                    "confidence": "candidate", "note": "16bit 860SPS"},
    "ADC_MCP3208": {"value": "MCP3208-CI/SL", "footprint": "SOIC-16", "price": 14.0, "h": 1.7, "w": 10.0, "d": 4.0, "kind": "analog",
                    "historical_code": "C86640", "confidence": "candidate"},

    "DRV_DRV8833": {"value": "DRV8833PWP", "footprint": "HTSSOP-16", "price": 8.0, "h": 1.2, "w": 6.5, "d": 5.0, "kind": "driver",
                    "historical_code": "C154112", "confidence": "candidate", "note": "双路 H 桥 1.5A"},
    "DRV_DRV8313": {"value": "DRV8313RHPR", "footprint": "HTSSOP-28", "price": 12.0, "h": 1.2, "w": 9.7, "d": 6.1, "kind": "driver",
                    "historical_code": "C154103", "confidence": "candidate", "note": "三相 BLDC"},
    "DRV_A4988": {"value": "A4988ET", "footprint": "QFN-28", "price": 7.5, "h": 1.0, "w": 5.0, "d": 5.0, "kind": "driver",
                  "historical_code": "C33316", "confidence": "candidate", "note": "步进 2A"},
    "MOS_AON6410": {"value": "AON6410", "footprint": "DFN-8", "price": 2.0, "h": 1.1, "w": 5.0, "d": 6.0, "kind": "driver",
                    "historical_code": "C32889", "confidence": "candidate", "note": "N-MOS 30V 20A"},
    "BUCK_LED": {"value": "PT4115", "footprint": "SOT-89-5", "price": 1.2, "h": 1.6, "w": 4.5, "d": 2.6, "kind": "driver",
                 "historical_code": "C48562", "confidence": "candidate", "note": "恒流 1.2A"},
    "LED_1W": {"value": "LED-1W-3000K", "footprint": "LED-STAR", "price": 1.5, "h": 2.2, "w": 20.0, "d": 20.0, "kind": "load",
               "historical_code": "C124378", "confidence": "candidate"},

    "RS485_SP3485": {"value": "SP3485EN", "footprint": "SOIC-8", "price": 3.0, "h": 1.7, "w": 6.0, "d": 5.0, "kind": "interface",
                     "historical_code": "C83872", "confidence": "candidate"},
    "CAN_TJA1051": {"value": "TJA1051T/3", "footprint": "SOIC-8", "price": 4.5, "h": 1.7, "w": 6.0, "d": 5.0, "kind": "interface",
                    "historical_code": "C132386", "confidence": "candidate"},
    "ETH_W5500": {"value": "W5500", "footprint": "LQFP-48", "price": 16.0, "h": 1.2, "w": 9.0, "d": 9.0, "kind": "interface",
                  "historical_code": "C2923639", "confidence": "candidate", "note": "硬协议栈"},
    "ETH_RJ45": {"value": "RJ45-16P-带变压器", "footprint": "RJ45-HRD", "price": 8.0, "h": 13.4, "w": 16.0, "d": 21.0, "kind": "conn",
                 "historical_code": "C132332", "confidence": "candidate"},
    "RADIO_LORA": {"value": "SX1262", "footprint": "QFN-28", "price": 18.0, "h": 0.9, "w": 5.0, "d": 5.0, "kind": "radio",
                   "historical_code": "C2683331", "confidence": "candidate", "note": "LoRa 868/915M"},
    "RADIO_ESP32C5": {"value": "ESP32-C5-MINI-1-N4-V1.2", "footprint": "MOD-SMD", "price": 19.0, "h": 2.4, "w": 13.2, "d": 16.6, "kind": "radio",
                      "confidence": "candidate", "note": "Wi-Fi6 / BLE5 / 802.15.4"},
    "DISPLAY_OLED096": {"value": "OLED-0.96-SSD1306", "footprint": "OLED-096", "price": 12.0, "h": 5.0, "w": 27.0, "d": 27.0, "kind": "display",
                        "historical_code": "C129816", "confidence": "candidate"},
    "DISPLAY_ST7789": {"value": "ST7789-1.54-IPS", "footprint": "LCD-154", "price": 22.0, "h": 5.2, "w": 31.5, "d": 35.0, "kind": "display",
                       "historical_code": "C2885808", "confidence": "candidate"},
    "DISPLAY_TFT28": {"value": "TFT-2.8-ILI9341", "footprint": "LCD-280", "price": 32.0, "h": 6.0, "w": 50.0, "d": 69.0, "kind": "display",
                      "historical_code": "C127509", "confidence": "candidate"},
    "TP_I2C": {"value": "触摸 FT6236", "footprint": "TP-FPC", "price": 6.0, "h": 1.0, "w": 12.0, "d": 8.0, "kind": "display",
               "historical_code": "C965392", "confidence": "candidate"},

    "OPAMP_MCP6002": {"value": "MCP6002-I/SN", "footprint": "SOIC-8", "price": 2.6, "h": 1.7, "w": 6.0, "d": 5.0, "kind": "analog",
                      "historical_code": "C112355", "confidence": "candidate"},
    "REF_REF3033": {"value": "REF3033AIDBZ", "footprint": "SOT-23-5", "price": 8.0, "h": 1.1, "w": 3.0, "d": 3.0, "kind": "analog",
                    "historical_code": "C124329", "confidence": "candidate", "note": "3.3V 基准 ±0.2%"},
    "ISO_ADUM1201": {"value": "ADuM1201BRZ", "footprint": "SOIC-8", "price": 12.0, "h": 1.7, "w": 6.0, "d": 5.0, "kind": "interface",
                     "historical_code": "C74743", "confidence": "candidate", "note": "数字隔离"},
    "CAP_100N": {"value": "100nF/16V X7R", "footprint": "0402", "price": 0.02, "h": 0.5, "w": 1.0, "d": 0.5, "kind": "passive",
                 "historical_code": "C1525", "confidence": "known"},
    "CAP_10U": {"value": "10µF/25V X5R", "footprint": "0805", "price": 0.15, "h": 1.3, "w": 2.0, "d": 1.25, "kind": "passive",
                "historical_code": "C15850", "confidence": "known"},
    "CAP_100U": {"value": "100µF/35V 电解", "footprint": "CAP-6X7", "price": 0.6, "h": 7.0, "w": 6.0, "d": 6.0, "kind": "passive",
                 "historical_code": "C43346", "confidence": "candidate"},
    "CAP_22P": {"value": "22pF/50V C0G", "footprint": "0402", "price": 0.03, "h": 0.5, "w": 1.0, "d": 0.5, "kind": "passive",
                "historical_code": "C1548", "confidence": "known"},
    "R_10K": {"value": "10kΩ 1%", "footprint": "0402", "price": 0.01, "h": 0.35, "w": 1.0, "d": 0.5, "kind": "passive",
              "historical_code": "C25744", "confidence": "known"},
    "R_1K": {"value": "1kΩ 1%", "footprint": "0402", "price": 0.01, "h": 0.35, "w": 1.0, "d": 0.5, "kind": "passive",
             "historical_code": "C21190", "confidence": "known"},
    "R_330": {"value": "330Ω 1%", "footprint": "0402", "price": 0.01, "h": 0.35, "w": 1.0, "d": 0.5, "kind": "passive",
              "historical_code": "C25076", "confidence": "known"},
    "R_5K1": {"value": "5.1kΩ 1%", "footprint": "0402", "price": 0.01, "h": 0.35, "w": 1.0, "d": 0.5, "kind": "passive",
              "historical_code": "C25900", "confidence": "known"},
    "R_SHUNT_0R1": {"value": "0.1Ω 1% 2W", "footprint": "2512", "price": 0.4, "h": 0.6, "w": 6.4, "d": 3.2, "kind": "passive",
                    "historical_code": "C2927231", "confidence": "candidate"},
    "L_22U": {"value": "22µH/3A 功率电感", "footprint": "IND-1265", "price": 1.4, "h": 6.5, "w": 12.0, "d": 12.0, "kind": "passive",
              "historical_code": "C184636", "confidence": "candidate"},
    "L_1U5": {"value": "1.5µH/1.2A", "footprint": "IND-4030", "price": 0.6, "h": 3.0, "w": 4.0, "d": 4.0, "kind": "passive",
              "historical_code": "C406074", "confidence": "candidate"},
    "FERRITE": {"value": "磁珠 600Ω@100MHz", "footprint": "0402", "price": 0.05, "h": 0.5, "w": 1.0, "d": 0.5, "kind": "passive",
                "historical_code": "C1802", "confidence": "known"},
}


CANDIDATES=json.loads(Path(__file__).with_name("candidates.json").read_text(encoding="utf-8"))
for _key,_meta in CANDIDATES.items():
    if _key in LIB:
        LIB[_key].update(_meta)
        if LIB[_key].get("historical_code")==_meta["lcsc"]:
            LIB[_key]["historical_code"]=""
        if _key not in {"FERRITE","XTAL_12M"} and not _key.startswith(("R_","CAP_")):
            LIB[_key]["value"]=_meta["mpn"]


def validate_library(catalog):
    codes = {}
    for key,spec in catalog.items():
        code=spec.get("lcsc")
        if not code:
            continue
        if code in codes:
            raise ValueError(f"供应商编号冲突 {code}: {codes[code]}, {key}")
        codes[code]=key


def _part(lib_key: str, block: str, pin_nets: list[tuple[str, str]], ref_hint: str) -> dict[str, Any]:
    spec = LIB[lib_key]
    return {
        "lib_key": lib_key,
        "ref_hint": ref_hint,
        "value": spec["value"],
        "footprint": spec["footprint"],
        "price": spec["price"],
        "height": spec["h"],
        "size": [spec["w"], spec["d"]],
        "kind": spec["kind"],
        "block": block,
        "lcsc": spec.get("lcsc", ""),
        "confidence": "candidate" if spec.get("lcsc") else "none",
        "historical_code": spec.get("historical_code",""),
        "note": spec.get("note", ""),
        "pins": [{"name": n, "net": net} for n, net in pin_nets],
    }


# ---------------------------------------------------------------------------
# 品类定义
# ---------------------------------------------------------------------------
def _cat_core_sensor(p: dict[str, Any]) -> list[dict[str, Any]]:
    parts: list[dict[str, Any]] = []
    stype = p.get("sensor_type", "温湿度/气压/VOC")
    sensor_map = {
        "温湿度/气压/VOC": "SENSOR_BME680",
        "高精度温湿度": "SENSOR_SHT40",
        "六轴 IMU": "SENSOR_ICM42688",
        "光照": "SENSOR_BH1750",
        "气压": "SENSOR_BMP390",
    }
    if stype in sensor_map:
        parts.append(_part(sensor_map[stype], "sense", [("VDD", "3V3"), ("GND", "GND"), ("SDA", "I2C_SDA"), ("SCL", "I2C_SCL")], "U"))
    nch = int(p.get("channels", 2))
    parts.append(_part("ADC_ADS1115", "analog",
                       [("VDD","3V3"), ("GND","GND"), ("SDA","I2C_SDA"), ("SCL","I2C_SCL"), ("ADDR","GND")]
                       + [(f"A{i}",f"AIN{i}") for i in range(nch)], "U"))
    for i in range(max(1, min(4, nch))):
        parts.append(_part("CONN_HDR_1X4", "io", [(f"P{j+1}", net) for j, net in enumerate(["AIN%d" % i, "GND", "3V3", "GND"])], "J"))
    return parts


def _cat_core_mcu(p: dict[str, Any]) -> list[dict[str, Any]]:
    mcu_key = {
        "RP2350B": "MCU_RP2350B", "RP2350A": "MCU_RP2350A", "RP2040": "MCU_RP2040",
        "ESP32-S3": "MCU_ESP32S3", "ESP32-C3": "MCU_ESP32C3", "ESP32-C6": "MCU_ESP32C6",
        "STM32G0": "MCU_STM32G0", "STM32F103": "MCU_STM32F103", "STM32F407": "MCU_STM32F407",
        "CH32V303": "MCU_CH32V303", "CH32V203": "MCU_CH32V203", "GD32F303": "MCU_GD32F303",
        "W801": "MCU_W801",
    }.get(str(p.get("mcu","RP2350B")))
    if not mcu_key:
        raise ValueError("未建模的主控器件，不能自动替代")
    return [
        _part(mcu_key, "core", [("VDD", "3V3"), ("GND", "GND"), ("USB_DP", "USB_DP"), ("USB_DN", "USB_DN"),
                                ("SWCLK", "SWD_CLK"), ("SWDIO", "SWD_IO"), ("TX", "UART_TX"), ("RX", "UART_RX"),
                                ("SDA", "I2C_SDA"), ("SCL", "I2C_SCL"), ("MOSI", "SPI_MOSI"), ("MISO", "SPI_MISO"),
                                ("XIN", "XTAL_IN"), ("XOUT", "XTAL_OUT")], "U"),
        _part("XTAL_12M", "core", [("X1", "XTAL_IN"), ("X2", "XTAL_OUT"), ("GND", "GND")], "Y"),
    ]


def _cat_core_power(p: dict[str, Any]) -> list[dict[str, Any]]:
    vin = str(p.get("vin", "USB-5V"))
    parts = [
        _part("CONN_SCREW_2P" if vin in ("12V", "24V") else "CONN_USB_C", "power",
              [("VIN", "VIN"), ("GND", "GND")], "J"),
        _part("FUSE_PTC", "power", [("IN", "VIN"), ("OUT", "VIN_F")], "F"),
        *([] if vin in ("12V","24V") else [_part("TVS_5V", "power", [("A","GND"),("K","VIN_F")], "D")]),
        _part("DIODE_SS34", "power", [("A", "VIN_F"), ("K", "VIN_P")], "D"),
    ]
    if vin in ("12V", "24V"):
        parts.append(_part("BUCK_12V" if vin == "12V" else "BUCK_24V", "power",
                           [("VIN", "VIN_P"), ("GND", "GND"), ("SW", "SW_NODE"), ("VOUT", "5V"), ("FB", "FB")], "U"))
        parts.append(_part("L_22U", "power", [("L1", "SW_NODE"), ("L2", "5V")], "L"))
        parts.append(_part("LDO_3V3", "power", [("VIN", "5V"), ("GND", "GND"), ("VOUT", "3V3")], "U"))
        parts.append(_part("CAP_100U", "power", [("+", "5V"), ("-", "GND")], "C"))
    else:
        parts.append(_part("LDO_3V3", "power", [("VIN", "VIN_P"), ("GND", "GND"), ("VOUT", "3V3")], "U"))
    if str(p.get("vcore", "3.3V")) == "1.8V":
        parts.append(_part("LDO_1V8", "power", [("VIN", "3V3"), ("GND", "GND"), ("VOUT", "1V8")], "U"))
    parts += [
        _part("CAP_100N", "power", [("1", "3V3"), ("2", "GND")], "C"),
        _part("CAP_100N", "power", [("1", "3V3"), ("2", "GND")], "C"),
        _part("CAP_10U", "power", [("1", "3V3"), ("2", "GND")], "C"),
        _part("CAP_100N", "power", [("1", "VIN_P"), ("2", "GND")], "C"),
        _part("FERRITE", "power", [("1", "3V3"), ("2", "3V3_A")], "FB"),
    ]
    return parts


def _cat_core_motor(p: dict[str, Any]) -> list[dict[str, Any]]:
    drv = {"单相直流": "DRV_DRV8833", "两相步进": "DRV_A4988", "三相 BLDC": "DRV_DRV8313"}.get(
        str(p.get("motor_type", "两相步进")), "DRV_A4988")
    parts = [
        _part(drv, "driver", [("VDD", "3V3"), ("VM", "VIN_P"), ("GND", "GND"), ("AIN1", "PWM_A"),
                              ("AIN2", "PWM_B"), ("AOUT1", "MOT_A"), ("AOUT2", "MOT_B"), ("BIN1", "PWM_C"), ("BIN2", "PWM_D")], "U"),
        _part("CONN_SCREW_4P", "io", [("P1", "MOT_A"), ("P2", "MOT_B"), ("P3", "MOT_C"), ("P4", "GND")], "J"),
        _part("R_SHUNT_0R1", "sense", [("1", "GND"), ("2", "ISENSE")], "R"),
        _part("OPAMP_MCP6002", "sense", [("VDD", "3V3"), ("GND", "GND"), ("IN+", "ISENSE"), ("OUT", "CUR_SNS")], "U"),
    ]
    for _ in range(2):
        parts.append(_part("MOS_AON6410", "driver", [("G", "PWM_A"), ("D", "VIN_P"), ("S", "SW_NODE")], "Q"))
        parts.append(_part("CAP_100U", "power", [("+", "VIN_P"), ("-", "GND")], "C"))
    return parts


def _cat_core_carrier(p: dict[str, Any]) -> list[dict[str, Any]]:
    parts = []
    for i in range(int(p.get("slots", 3))):
        parts.append(_part("CONN_HDR_2X5", "io",
                           [(f"P{j+1}", f"SLOT{i+1}_IO{j%4}") for j in range(6)] + [("VCC", "3V3"), ("GND", "GND")], "J"))
    parts.append(_part("RS485_SP3485", "interface", [("VCC", "3V3"), ("GND", "GND"), ("DI", "UART_TX"),
                                                      ("RO", "UART_RX"), ("A", "RS485_A"), ("B", "RS485_B")], "U"))
    parts.append(_part("CAN_TJA1051", "interface", [("VCC", "5V"), ("GND", "GND"), ("TXD", "UART_TX"),
                                                    ("RXD", "UART_RX"), ("CANH", "CAN_H"), ("CANL", "CAN_L")], "U"))
    return parts


def _cat_core_hmi(p: dict[str, Any]) -> list[dict[str, Any]]:
    disp = {"0.96\" OLED": "DISPLAY_OLED096", "1.54\" IPS": "DISPLAY_ST7789", "2.8\" TFT": "DISPLAY_TFT28"}.get(
        str(p.get("display", "1.54\" IPS")), "DISPLAY_ST7789")
    parts = [
        _part(disp, "display", [("VCC", "3V3"), ("GND", "GND"), ("SCK", "SPI_SCK"), ("SDA", "SPI_MOSI"),
                                ("CS", "LCD_CS"), ("DC", "LCD_DC"), ("BL", "LCD_BL")], "U"),
    ]
    if p.get("touch", True):
        parts.append(_part("TP_I2C", "display", [("VDD", "3V3"), ("GND", "GND"), ("SDA", "I2C_SDA"),
                                                  ("SCL", "I2C_SCL"), ("INT", "TP_INT")], "U"))
    parts += [
        _part("CONN_FPC_24", "display", [("P1", "3V3"), ("P2", "GND"), ("P3", "SPI_SCK"), ("P4", "SPI_MOSI")], "J"),
        _part("R_10K", "display", [("1", "TP_INT"), ("2", "3V3")], "R"),
    ]
    return parts


def _cat_core_wireless(p: dict[str, Any]) -> list[dict[str, Any]]:
    radio = {"Wi-Fi/BLE（ESP32-C5）": "RADIO_ESP32C5", "LoRa SX1262": "RADIO_LORA"}.get(
        str(p.get("radio", "Wi-Fi/BLE（ESP32-C5）")), "RADIO_ESP32C5")
    parts = [
        _part(radio, "rf", [("VDD", "3V3"), ("GND", "GND"), ("ANT", "RF_ANT"), ("TX", "UART_TX"),
                            ("RX", "UART_RX"), ("SCK", "SPI_SCK"), ("MOSI", "SPI_MOSI"), ("MISO", "SPI_MISO")], "U"),
        _part("CONN_MMCX", "rf", [("PIN", "RF_ANT"), ("GND", "GND")], "J"),
        _part("L_1U5", "rf", [("1", "RF_ANT"), ("2", "RF_MATCH")], "L"),
        _part("CAP_22P", "rf", [("1", "RF_MATCH"), ("2", "GND")], "C"),
    ]
    if p.get("antenna", "PCB 天线（净空区）") == "PCB 天线（净空区）":
        parts.append(_part("CAP_22P", "rf", [("1", "RF_ANT"), ("2", "GND")], "C"))
    return parts


def _cat_core_daq(p: dict[str, Any]) -> list[dict[str, Any]]:
    ch = int(p.get("channels", 4))
    parts = [
        _part("ADC_MCP3208", "analog", [("VDD", "3V3"), ("GND", "GND"), ("CLK", "SPI_SCK"), ("DIN", "SPI_MOSI"),
                                        ("DOUT", "SPI_MISO"), ("CS", "ADC_CS")] + [(f"CH{i}", f"AIN{i}") for i in range(min(8, ch))], "U"),
        _part("REF_REF3033", "analog", [("VIN", "3V3"), ("GND", "GND"), ("VREF", "VREF_3V3")], "U"),
    ]
    if p.get("isolation", True):
        parts.append(_part("ISO_ADUM1201", "interface", [("VDD1", "3V3"), ("GND1", "GND"), ("VDD2", "5V"), ("GND2", "GND_ISO"),
                                                         ("IN", "SPI_MISO"), ("OUT", "ISO_OUT")], "U"))
        parts.append(_part("ISO_DCDC", "power", [("VIN", "5V"), ("GND", "GND"), ("VOUT", "5V_ISO"), ("GNDO", "GND_ISO")], "U"))
    for i in range(min(4, ch)):
        parts.append(_part("CONN_SCREW_2P", "io", [("P1", f"AIN{i}"), ("P2", "GND")], "J"))
    return parts


def _cat_core_led(p: dict[str, Any]) -> list[dict[str, Any]]:
    ch = int(p.get("channels", 3))
    parts = []
    for i in range(min(4, ch)):
        parts.append(_part("BUCK_LED", "driver", [("VIN", "VIN_P"), ("GND", "GND"), ("SW", f"LED_SW{i}"),
                                                   ("DIM", f"PWM_{i}"), ("FB", f"LED_FB{i}")], "U"))
        parts.append(_part("LED_1W", "load", [("A", f"LED_SW{i}"), ("K", f"LED_FB{i}")], "D"))
        parts.append(_part("R_SHUNT_0R1", "driver", [("1", f"LED_FB{i}"), ("2", "GND")], "R"))
    return parts


def _cat_core_custom(p: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        _part("CONN_HDR_2X5", "io", [("P1", "3V3"), ("P2", "GND"), ("P3", "UART_TX"), ("P4", "UART_RX")], "J"),
        _part("OPAMP_MCP6002", "analog", [("VDD", "3V3"), ("GND", "GND"), ("IN+", "AIN0"), ("OUT", "SIGNAL_OUT")], "U"),
    ]


def _cat_core_rpi_hat(p: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        _part("CONN_HDR_2X5", "io", [(f"P{j+1}", net) for j, net in enumerate(
            ["3V3", "5V", "GPIO2_SDA", "GPIO3_SCL", "GPIO17", "GND", "GPIO27", "GPIO22"])], "J"),
        _part("CONN_HDR_2X5", "io", [(f"P{j+1}", net) for j, net in enumerate(
            ["GPIO23", "3V3", "GPIO24", "GPIO10_MOSI", "GPIO9_MISO", "GND", "GPIO25", "GPIO11_SCLK"])], "J"),
        _part("MCU_RP2040", "core", [("VDD", "3V3"), ("GND", "GND"), ("SDA", "GPIO2_SDA"), ("SCL", "GPIO3_SCL"),
                                     ("MOSI", "GPIO10_MOSI"), ("MISO", "GPIO9_MISO"), ("SCK", "GPIO11_SCLK")], "U"),
        _part("R_10K", "io", [("1", "GPIO2_SDA"), ("2", "3V3")], "R"),
        _part("R_10K", "io", [("1", "GPIO3_SCL"), ("2", "3V3")], "R"),
        _part("CAP_100N", "power", [("1", "5V"), ("2", "GND")], "C"),
    ]


def _cat_core_arduino(p: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        _part("CONN_HDR_1X4", "io", [("P1", "A0"), ("P2", "A1"), ("P3", "A2"), ("P4", "A3")], "J"),
        _part("CONN_HDR_2X5", "io", [(f"P{j+1}", net) for j, net in enumerate(
            ["D2", "D3_PWM", "D4", "D5_PWM", "D6_PWM", "D7", "D8", "GND"])], "J"),
        _part("CONN_HDR_2X5", "io", [(f"P{j+1}", net) for j, net in enumerate(
            ["D9_PWM", "D10_PWM", "D11_MOSI", "D12_MISO", "D13_SCK", "GND", "5V", "VIN_ARD"])], "J"),
        _part("R_10K", "io", [("1", "D2"), ("2", "3V3")], "R"),
        _part("CAP_100N", "power", [("1", "5V"), ("2", "GND")], "C"),
        _part("CAP_10U", "power", [("1", "VIN_ARD"), ("2", "GND")], "C"),
    ]


def _cat_core_som(p: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        _part("CONN_HDR_2X5", "io", [(f"P{j+1}", net) for j, net in enumerate(
            ["SOM_3V3", "SOM_GND", "SOM_SDIO_CLK", "SOM_SDIO_CMD", "SOM_SDIO_D0", "SOM_SDIO_D1", "SOM_SDIO_D2", "SOM_SDIO_D3"])], "J"),
        _part("CONN_HDR_2X5", "io", [(f"P{j+1}", net) for j, net in enumerate(
            ["SOM_USB_DP", "SOM_USB_DN", "SOM_ETH_TXP", "SOM_ETH_TXN", "SOM_UART_TX", "SOM_UART_RX", "SOM_GND", "SOM_5V"])], "J"),
        _part("ETH_RJ45", "io", [("TXP", "SOM_ETH_TXP"), ("TXN", "SOM_ETH_TXN"), ("GND", "GND")], "J"),
        _part("USBLC6", "protect", [("VBUS", "5V"), ("GND", "GND"), ("IO1", "SOM_USB_DP"), ("IO2", "SOM_USB_DN")], "U"),
        _part("CAP_100U", "power", [("+", "5V"), ("-", "GND")], "C"),
        _part("CAP_100N", "power", [("1", "SOM_3V3"), ("2", "GND")], "C"),
        _part("LDO_3V3", "power", [("VIN", "VIN_P"), ("GND", "GND"), ("VOUT", "5V")], "U"),
    ]


CATEGORIES: list[dict[str, Any]] = [
    {
        "id": "sensor_hub", "name": "传感器采集板", "icon": "🌡️",
        "tagline": "多路传感 + ADC + 本地预处理，适合环境/工况/医疗监测",
        "params": [
            {"key": "sensor_type", "label": "主传感器", "type": "select", "default": "温湿度/气压/VOC",
             "options": ["温湿度/气压/VOC", "高精度温湿度", "六轴 IMU", "光照", "气压"]},
            {"key": "channels", "label": "模拟通道数", "type": "number", "default": 2, "min": 1, "max": 4},
            {"key": "mcu", "label": "主控", "type": "select", "default": "RP2350B",
             "options": ["RP2350B", "RP2350A", "RP2040", "ESP32-S3", "ESP32-C3", "ESP32-C6", "STM32G0", "STM32F103", "STM32F407", "CH32V303", "CH32V203", "GD32F303", "W801"]},
        ],
        "core": _cat_core_sensor, "mcu": _cat_core_mcu,
        "blocks": [("power", "电源树", "#e0a458"), ("core", "主控核心", "#4c956c"),
                   ("sense", "传感前端", "#5b8db8"), ("analog", "模拟调理", "#8a6fb5"), ("io", "对外接口", "#c06c5b")],
    },
    {
        "id": "mcu_core", "name": "主控核心板", "icon": "🧠",
        "tagline": "最小系统 + 引出全部 GPIO，可插拔核心",
        "params": [
            {"key": "mcu", "label": "主控", "type": "select", "default": "RP2350B",
             "options": ["RP2350B", "RP2350A", "RP2040", "ESP32-S3", "ESP32-C3", "ESP32-C6", "STM32G0", "STM32F103", "STM32F407", "CH32V303", "CH32V203", "GD32F303", "W801"]},
            {"key": "flash", "label": "外部 Flash", "type": "select", "default": "16MB QSPI", "options": ["无", "8MB QSPI", "16MB QSPI"]},
        ],
        "core": lambda p: [], "mcu": _cat_core_mcu,
        "blocks": [("power", "电源树", "#e0a458"), ("core", "主控核心", "#4c956c"), ("io", "GPIO 引出", "#c06c5b")],
    },
    {
        "id": "power_board", "name": "电源板（DCDC/LDO）", "icon": "🔋",
        "tagline": "宽压输入、多路输出、纹波与热设计优先",
        "params": [
            {"key": "topology", "label": "拓扑", "type": "select", "default": "Buck 降压",
             "options": ["Buck 降压", "LDO 线性", "Boost 升压", "隔离 DC-DC"]},
            {"key": "vout", "label": "主输出电压", "type": "select", "default": "5V", "options": ["1.8V", "3.3V", "5V", "12V", "24V"]},
            {"key": "iout", "label": "主输出电流", "type": "number", "default": 2.0, "unit": "A", "min": 0.3, "max": 20},
        ],
        "core": lambda p: ([_part("ISO_DCDC", "power", [("VIN", "VIN_P"), ("GND", "GND"), ("VOUT", "5V_ISO"), ("GNDO", "GND_ISO")], "U")]
                           if p.get("topology") == "隔离 DC-DC" else
                           [_part("CAP_100U", "power", [("+", "VIN_P"), ("-", "GND")], "C"),
                            _part("L_22U", "power", [("L1", "SW_NODE"), ("L2", "5V")], "L")]),
        "mcu": lambda p: [],
        "blocks": [("power", "输入与保护", "#e0a458"), ("driver", "变换级", "#c06c5b"), ("io", "输出端子", "#5b8db8")],
    },
    {
        "id": "motor_driver", "name": "电机驱动板", "icon": "⚙️",
        "tagline": "H 桥/步进/BLDC 驱动，大电流铜厚与温升校核",
        "params": [
            {"key": "motor_type", "label": "电机类型", "type": "select", "default": "两相步进",
             "options": ["单相直流", "两相步进", "三相 BLDC"]},
            {"key": "motor_current", "label": "相电流", "type": "number", "default": 2.0, "unit": "A", "min": 0.5, "max": 20},
        ],
        "core": _cat_core_motor, "mcu": _cat_core_mcu,
        "blocks": [("power", "电源树", "#e0a458"), ("core", "主控核心", "#4c956c"), ("driver", "功率级", "#c06c5b"),
                   ("sense", "电流采样", "#8a6fb5"), ("io", "对外接口", "#5b8db8")],
    },
    {
        "id": "carrier", "name": "接口载板 / 底板", "icon": "🔌",
        "tagline": "多槽位互联、RS485/CAN、结构安装与背板供电",
        "params": [
            {"key": "slots", "label": "槽位数", "type": "number", "default": 3, "min": 1, "max": 8},
            {"key": "connector_type", "label": "互联连接器", "type": "select", "default": "2×5 1.27mm", "options": ["2×5 1.27mm", "2×10 2.0mm", "金手指"]},
        ],
        "core": _cat_core_carrier, "mcu": lambda p: [],
        "blocks": [("power", "电源树", "#e0a458"), ("io", "槽位互联", "#5b8db8"), ("interface", "总线接口", "#8a6fb5")],
    },
    {
        "id": "hmi_board", "name": "显示与人机板", "icon": "🖥️",
        "tagline": "屏幕 + 触摸 + 按键/旋钮，FPC 与背光驱动",
        "params": [
            {"key": "display", "label": "显示模组", "type": "select", "default": "1.54\" IPS",
             "options": ["0.96\" OLED", "1.54\" IPS", "2.8\" TFT"]},
            {"key": "touch", "label": "电容触摸", "type": "toggle", "default": True},
        ],
        "core": _cat_core_hmi, "mcu": _cat_core_mcu,
        "blocks": [("power", "电源树", "#e0a458"), ("core", "主控核心", "#4c956c"), ("display", "显示模组", "#5b8db8"), ("io", "对外接口", "#c06c5b")],
    },
    {
        "id": "wireless", "name": "无线通信板", "icon": "📡",
        "tagline": "Wi-Fi/BLE/LoRa + 天线净空与 RF 匹配网络",
        "params": [
            {"key": "radio", "label": "射频方案", "type": "select", "default": "Wi-Fi/BLE（ESP32-C5）",
             "options": ["Wi-Fi/BLE（ESP32-C5）", "LoRa SX1262"]},
            {"key": "antenna", "label": "天线", "type": "select", "default": "PCB 天线（净空区）",
             "options": ["PCB 天线（净空区）", "IPEX 座外接", "棒状天线 SMA"]},
        ],
        "core": _cat_core_wireless, "mcu": _cat_core_mcu,
        "blocks": [("power", "电源树", "#e0a458"), ("core", "主控核心", "#4c956c"), ("rf", "RF 前端", "#c06c5b"), ("io", "对外接口", "#5b8db8")],
    },
    {
        "id": "daq", "name": "数据采集 / 仪器板", "icon": "📈",
        "tagline": "多通道 ADC + 基准 + 隔离，面向测量与仪器",
        "params": [
            {"key": "channels", "label": "采集通道", "type": "number", "default": 4, "min": 1, "max": 8},
            {"key": "sample_rate", "label": "采样率", "type": "select", "default": "1 kSPS", "options": ["100 SPS", "1 kSPS", "10 kSPS", "100 kSPS"]},
            {"key": "isolation", "label": "电气隔离", "type": "toggle", "default": True},
        ],
        "core": _cat_core_daq, "mcu": _cat_core_mcu,
        "blocks": [("power", "电源树", "#e0a458"), ("core", "主控核心", "#4c956c"), ("analog", "采集前端", "#8a6fb5"),
                   ("interface", "隔离与总线", "#5b8db8"), ("io", "对外接口", "#c06c5b")],
    },
    {
        "id": "led_driver", "name": "LED 恒流驱动板", "icon": "💡",
        "tagline": "多路恒流 + PWM 调光，热与铜厚校核",
        "params": [
            {"key": "channels", "label": "驱动通道", "type": "number", "default": 3, "min": 1, "max": 4},
            {"key": "led_current", "label": "每路恒流", "type": "number", "default": 0.7, "unit": "A", "min": 0.1, "max": 1.5},
        ],
        "core": _cat_core_led, "mcu": _cat_core_mcu,
        "blocks": [("power", "电源树", "#e0a458"), ("core", "主控核心", "#4c956c"), ("driver", "恒流驱动", "#c06c5b"),
                   ("load", "LED 负载", "#e0a458"), ("io", "对外接口", "#5b8db8")],
    },
    {
        "id": "rpi_hat", "name": "\u6811\u8393\u6d3e\u6269\u5c55\u677f (HAT)", "icon": "R",
        "tagline": "40-pin GPIO \u6269\u5c55\u3001EEPROM \u8bc6\u522b\u3001HAT \u6807\u51c6\u7535\u6e90\u4e0e\u5916\u8bbe",
        "params": [
            {"key": "hat_type", "label": "\u6269\u5c55\u7c7b\u578b", "type": "select", "default": "\u4f20\u611f\u5668/IO \u6269\u5c55",
             "options": ["\u4f20\u611f\u5668/IO \u6269\u5c55", "\u663e\u793a/\u89e6\u6478", "\u7535\u673a/\u529f\u7387", "\u901a\u4fe1/\u7f51\u5173"]},
        ],
        "core": _cat_core_rpi_hat, "mcu": lambda p: [],
        "blocks": [("power", "\u7535\u6e90\u4e0e EEPROM", "#e0a458"), ("io", "40-pin GPIO", "#5b8db8"), ("core", "\u677f\u8f7d MCU", "#4c956c")],
    },
    {
        "id": "arduino_shield", "name": "Arduino \u6269\u5c55\u677f (Shield)", "icon": "A",
        "tagline": "\u6807\u51c6 Shield \u6392\u9488\u6620\u5c04\u30015V/3.3V \u7535\u6e90\u57df\u3001ICSP \u517c\u5bb9",
        "params": [
            {"key": "shield_type", "label": "\u6269\u5c55\u7c7b\u578b", "type": "select", "default": "\u4f20\u611f\u5668 Shield",
             "options": ["\u4f20\u611f\u5668 Shield", "\u7535\u673a\u9a71\u52a8 Shield", "\u901a\u4fe1 Shield", "\u663e\u793a Shield"]},
        ],
        "core": _cat_core_arduino, "mcu": lambda p: [],
        "blocks": [("power", "\u7535\u6e90\u57df", "#e0a458"), ("io", "Shield \u6392\u9488", "#5b8db8"), ("analog", "\u529f\u80fd\u7535\u8def", "#8a6fb5")],
    },
    {
        "id": "som_carrier", "name": "SoM \u6838\u5fc3\u677f\u8f7d\u677f", "icon": "S",
        "tagline": "\u677f\u5bf9\u677f\u6247\u51fa\u3001\u5343\u5146\u7f51/USB/\u7535\u6e90\uff0c\u9762\u5411\u6838\u5fc3\u677f\u4e8c\u6b21\u5f00\u53d1",
        "params": [
            {"key": "som", "label": "\u6838\u5fc3\u677f", "type": "select", "default": "\u5168\u5fd7 T113-S3",
             "options": ["\u5168\u5fd7 T113-S3", "\u745e\u82af\u5fae RK3566", "TI AM62x", "NXP i.MX8M", "\u81ea\u7814 SoM"]},
            {"key": "carrier_io", "label": "\u6247\u51fa\u63a5\u53e3", "type": "multi", "default": ["\u4ee5\u592a\u7f51", "USB"],
             "options": ["\u4ee5\u592a\u7f51", "USB", "UART", "RS485", "CAN", "SDIO", "\u6a21\u62df\u8f93\u5165"]},
        ],
        "core": _cat_core_som, "mcu": lambda p: [],
        "blocks": [("power", "\u7535\u6e90\u8f93\u5165", "#e0a458"), ("io", "\u677f\u5bf9\u677f\u6247\u51fa", "#5b8db8"),
                   ("interface", "\u603b\u7ebf\u63a5\u53e3", "#8a6fb5"), ("protect", "\u9632\u62a4", "#c06c5b")],
    },
    {
        "id": "custom", "name": "自由定制硬件", "icon": "🧩",
        "tagline": "一句话描述需求，AI + 规则推导出整机方案",
        "params": [
            {"key": "brief", "label": "一句话需求", "type": "text", "default": "带一路模拟输入和一路继电器输出的控制板"},
            {"key": "mcu", "label": "主控", "type": "select", "default": "RP2350B",
             "options": ["RP2350B", "RP2350A", "RP2040", "ESP32-S3", "ESP32-C3", "ESP32-C6", "STM32G0", "STM32F103", "STM32F407", "CH32V303", "CH32V203", "GD32F303", "W801"]},
        ],
        "core": _cat_core_custom, "mcu": _cat_core_mcu,
        "blocks": [("power", "电源树", "#e0a458"), ("core", "主控核心", "#4c956c"), ("analog", "功能电路", "#8a6fb5"), ("io", "对外接口", "#c06c5b")],
    },
]

CATEGORY_INDEX = {c["id"]: c for c in CATEGORIES}


def get_categories() -> list[dict[str, Any]]:
    """返回品类清单（含参数 schema），供前端向导渲染。"""
    out = []
    for c in CATEGORIES:
        out.append({
            "id": c["id"],
            "name": c["name"],
            "icon": c["icon"],
            "tagline": c["tagline"],
            "params": c["params"] + COMMON_PARAMS,
            "blocks": [{"id": b[0], "name": b[1], "color": b[2]} for b in c["blocks"]],
        })
    return out


def merge_params(category_id: str, params: dict[str, Any] | None) -> dict[str, Any]:
    """把用户参数与默认值合并，缺失项取默认。"""
    cat = CATEGORY_INDEX.get(category_id) or CATEGORIES[-1]
    merged: dict[str, Any] = {}
    for spec in cat["params"] + COMMON_PARAMS:
        key = spec["key"]
        if params and key in params and params[key] not in (None, ""):
            merged[key] = params[key]
        else:
            merged[key] = spec["default"]
    if merged["mode"] not in ("auto","concept","pin-review"):
        raise ValueError("未提供生产验证模式")
    return merged


# ---------------------------------------------------------------------------
# 设计规则推导
# ---------------------------------------------------------------------------
def design_rules(p: dict[str, Any], cat: dict[str, Any]) -> dict[str, Any]:
    current = float(p.get("max_current", 1.0) or 1.0)
    layers = int(p.get("layers", 4) or 4)
    temp = str(p.get("temp_grade", "工业级 -40~85℃"))
    # IPC-2221 简化推导：电流越大线宽越宽，多层内层散热差再加 20%
    if current <= 0.5:
        power_w = 0.30
    elif current <= 1.0:
        power_w = 0.50
    elif current <= 2.0:
        power_w = 0.80
    elif current <= 5.0:
        power_w = 1.50
    else:
        power_w = 2.50
    if layers >= 4:
        power_w = round(power_w * 1.2, 2)
    clearance = 0.12 if temp.startswith("车规") else 0.15
    rules = {
        "min_trace_width_mm": 0.15,
        "power_trace_width_mm": power_w,
        "min_clearance_mm": clearance,
        "min_via_diameter_mm": 0.45,
        "min_via_drill_mm": 0.25,
        "edge_clearance_mm": 0.5,
        "hole_to_copper_mm": 0.25,
        "copper_weight_oz": 2 if current >= 5 else (1.5 if current >= 2 else 1),
        "stackup": _stackup(layers),
        "impedance": {
            "required": bool(p.get("impedance_control")),
            "diff_ohm": 90,
            "single_ohm": 50,
            "note": "差分 90Ω（USB/以太网）按 4 层叠层 JLC 7628 半固化片推算线宽/线距",
        },
        "thermal": {
            "max_current_a": current,
            "estimated_temp_rise_c": round(10 + current * 4.5, 1),
            "rule": f"≥{power_w} mm 功率走线 + 过孔阵列（每 1A 至少 2 个 0.3mm 孔）",
        },
        "min_gap_gate_mm": 0.12,
    }
    return rules


def _stackup(layers: int) -> list[dict[str, Any]]:
    if layers == 2:
        return [
            {"layer": "L1", "role": "Top 信号/功率", "cu_oz": 1},
            {"layer": "L2", "role": "Bottom 地平面", "cu_oz": 1},
        ]
    if layers == 6:
        return [
            {"layer": "L1", "role": "Top 信号", "cu_oz": 1},
            {"layer": "L2", "role": "GND 平面", "cu_oz": 1},
            {"layer": "L3", "role": "内层信号", "cu_oz": 0.5},
            {"layer": "L4", "role": "电源平面", "cu_oz": 0.5},
            {"layer": "L5", "role": "GND 平面", "cu_oz": 1},
            {"layer": "L6", "role": "Bottom 信号/功率", "cu_oz": 1},
        ]
    return [
        {"layer": "L1", "role": "Top 信号/器件", "cu_oz": 1},
        {"layer": "L2", "role": "GND 平面", "cu_oz": 1},
        {"layer": "L3", "role": "电源平面", "cu_oz": 1},
        {"layer": "L4", "role": "Bottom 信号/功率", "cu_oz": 1},
    ]


def build_design(category_id: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    """把「品类 + 参数」推导成完整设计输入：器件清单 / 网络 / 框图 / 板参数 / 设计规则。"""
    cat = CATEGORY_INDEX.get(category_id)
    if not cat:
        raise ValueError(f"未知硬件品类: {category_id}")
    p = merge_params(category_id, params)

    validate_library(LIB)
    validate_library(CANDIDATES)
    parts: list[dict[str, Any]] = []
    parts.extend(_cat_core_power(p))
    controller=cat["mcu"](p)
    if "USB" not in p.get("interfaces", []):
        for item in controller:
            item["pins"]=[pin for pin in item["pins"] if pin["net"] not in ("USB_DP","USB_DN")]
    parts.extend(controller)
    parts.extend(cat["core"](p))
    parts.extend(_status_and_mounting(p, cat))

    # 电源网络自动终结：仅 1 个引脚的电源网补 100nF 去耦到 GND（等价设计者的收尾动作）
    seen_nets: dict[str, int] = {}
    for part in parts:
        for pin in part["pins"]:
            seen_nets[pin["net"]] = seen_nets.get(pin["net"], 0) + 1
    for net, cnt in sorted(seen_nets.items()):
        if cnt < 2 and net in ("3V3", "5V", "1V8", "3V3_A", "VREF_3V3", "5V_ISO", "VIN_P", "VIN_F"):
            parts.append(_part("CAP_100N", "power", [("1", net), ("2", "GND")], "C"))
    # I2C 只要被用到就必须有上拉（无论用户是否显式勾选 I2C 接口）
    for net in ("I2C_SDA", "I2C_SCL"):
        if seen_nets.get(net, 0) >= 2 and not any(
                pin["net"] == net and part["kind"] == "passive" for part in parts for pin in part["pins"]):
            parts.append(_part("R_10K", "core", [("1", net), ("2", "3V3")], "R"))

    if cat["id"] == "sensor_hub":
        # Provide a physical debug/expansion header for unused MCU buses.
        spare=[n for n in ("SWD_CLK","SPI_MOSI","SPI_MISO") if seen_nets.get(n)==1]
        if spare:
            parts.append(_part("CONN_HDR_1X4","io",[(f"P{i+1}",n) for i,n in enumerate(spare+["GND"])],"J"))
    from .sensor_pins import accepts, populate
    mode="concept"
    if accepts(category_id,p):
        parts=populate(p,_part)
        mode="pin-review"
    elif p.get("mode")=="pin-review":
        raise ValueError("当前参数没有经过脚号建模的器件组合")
    if mode=="concept":
        # A single connector can supply and carry USB. Never bind an abbreviated
        # power-only symbol to the same 16-contact supplier model.
        usb=[part for part in parts if part["lib_key"]=="CONN_USB_C"]
        if usb:
            from .sensor_pins import usb_pins
            jack=usb[0]
            parts=[q for q in parts if q["lib_key"]!="CONN_USB_C" or q is jack]
            data="USB" in p["interfaces"]
            low_voltage=p["vin"] in ("5V","USB-5V")
            jack["pins"]=usb_pins("USB_DP" if data else "","USB_DN" if data else "",
                                  "VIN" if low_voltage else "USB_VBUS")
            if not data:
                parts.extend(_part("R_5K1","power",[("1",net),("2","GND")],"R")
                             for net in ("USB_CC1","USB_CC2"))
            for component in parts:
                if component["lib_key"]=="USBLC6":
                    component["pins"]=[{"name":name,"net":net} for name,net in zip(
                        ["IO1_A","GND","IO2_A","IO2_B","VBUS","IO1_B"],
                        ["USB_DP","GND","USB_DN","USB_DN","VIN" if low_voltage else "USB_VBUS","USB_DP"])]
    for item in parts:
        item.update(CANDIDATES.get(item["lib_key"],{}))
        item["confidence"]="candidate" if item.get("lcsc") else "none"
    # 位号分配
    counters: dict[str, int] = {}
    for part in parts:
        hint = part["ref_hint"]
        counters[hint] = counters.get(hint, 0) + 1
        part["ref"] = f"{hint}{counters[hint]}"

    # 网络汇总
    nets: dict[str, list[str]] = {}
    for part in parts:
        for pin in part["pins"]:
            if not pin["net"]:
                continue
            nets.setdefault(pin["net"], []).append(f"{part['ref']}.{pin['name']}")

    length = float(p.get("board_length", 60))
    width = float(p.get("board_width", 42))
    board = {
        "name": str(p.get("name") or "").strip() or f"{cat['id'].replace('_', '').title()}-A1",
        "length_mm": length,
        "width_mm": width,
        "layers": int(p.get("layers", 4)),
        "thickness_mm": 1.6,
        "mounting_holes": bool(p.get("mounting_holes", True)),
    }

    blocks = []
    for bid, bname, color in cat["blocks"]:
        blocks.append({"id": bid, "name": bname, "color": color})

    return {
        "category": {"id": cat["id"], "name": cat["name"], "tagline": cat["tagline"]},
        "params": p,
        "board": board,
        "mode": mode,
        "parts": parts,
        "nets": nets,
        "blocks": blocks,
        "rules": design_rules(p, cat),
    }


def _status_and_mounting(p: dict[str, Any], cat: dict[str, Any]) -> list[dict[str, Any]]:
    parts = [
        _part("LDO_PWR_LED", "io", [("A", "LED_PWR"), ("K", "GND")], "D"),
        _part("R_1K", "io", [("1", "3V3"), ("2", "LED_PWR")], "R"),
        _part("R_10K", "core", [("1", "SWD_IO"), ("2", "3V3")], "R"),
        _part("R_5K1", "power", [("1", "USB_CC1"), ("2", "GND")], "R"),
        _part("R_5K1", "power", [("1", "USB_CC2"), ("2", "GND")], "R"),
        _part("USBLC6", "power", [("VBUS", "VIN"), ("GND", "GND"), ("IO1", "USB_DP"), ("IO2", "USB_DN")], "U"),
    ]
    iface = list(p.get("interfaces") or [])
    if "USB" not in iface:
        parts=[item for item in parts if item["lib_key"] not in {"R_5K1","USBLC6"}]
    if "I2C" in iface:
        parts += [
            _part("R_10K", "core", [("1", "I2C_SDA"), ("2", "3V3")], "R"),
            _part("R_10K", "core", [("1", "I2C_SCL"), ("2", "3V3")], "R"),
        ]
    if "USB" in iface:
        parts.append(_part("CONN_USB_C", "io", [("VBUS", "VIN"), ("GND", "GND"), ("DP", "USB_DP"), ("DN", "USB_DN"), ("CC1","USB_CC1"), ("CC2","USB_CC2")], "J"))
    if "SWD" in iface:
        parts.append(_part("CONN_HDR_2X5", "io", [("P1", "3V3"), ("P2", "GND"), ("P3", "SWD_CLK"), ("P4", "SWD_IO"), ("P5", "NRST")], "J"))
    if "UART" in iface:
        parts.append(_part("CONN_HDR_1X4", "io", [("P1", "3V3"), ("P2", "GND"), ("P3", "UART_TX"), ("P4", "UART_RX")], "J"))
    if "RS485" in iface:
        parts += [
            _part("RS485_SP3485", "interface", [("VCC", "3V3"), ("GND", "GND"), ("DI", "UART_TX"), ("RO", "UART_RX"),
                                                ("A", "RS485_A"), ("B", "RS485_B")], "U"),
            _part("CONN_SCREW_2P", "io", [("P1", "RS485_A"), ("P2", "RS485_B")], "J"),
        ]
    if "CAN" in iface:
        parts += [
            _part("CAN_TJA1051", "interface", [("VCC", "5V"), ("GND", "GND"), ("TXD", "UART_TX"), ("RXD", "UART_RX"),
                                               ("CANH", "CAN_H"), ("CANL", "CAN_L")], "U"),
            _part("CONN_SCREW_2P", "io", [("P1", "CAN_H"), ("P2", "CAN_L")], "J"),
        ]
    if "以太网" in iface:
        parts += [
            _part("ETH_W5500", "interface", [("VDD", "3V3"), ("GND", "GND"), ("SCK", "SPI_SCK"), ("MOSI", "SPI_MOSI"),
                                             ("MISO", "SPI_MISO"), ("TXP", "ETH_TXP"), ("TXN", "ETH_TXN")], "U"),
            _part("ETH_RJ45", "io", [("TXP", "ETH_TXP"), ("TXN", "ETH_TXN"), ("GND", "GND")], "J"),
        ]
    if "PWM" in iface:
        for i in range(2):
            parts.append(_part("CONN_HDR_1X4", "io", [(f"P{j+1}", net) for j, net in enumerate([f"PWM_{i}", "GND", "3V3", "SIGNAL_OUT"])], "J"))
    return parts
