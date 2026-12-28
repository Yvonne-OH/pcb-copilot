"""可配置工作流模板：任意硬件一键开发的 DAG 定义。

节点字段：id / title / kind（ai|gen|verify|export|gate）/ deps / est（秒）/
handler（构建器阶段名）/ desc / outputs。边由 deps 推导，前端按拓扑层布局绘制。
品类与接口会自动追加专属节点——这就是"任意硬件"都能跑同一套工作流的机制。
"""

from __future__ import annotations

from typing import Any

BASE_NODES: list[dict[str, Any]] = [
    {"id": "N1", "title": "需求解析与指标冻结", "kind": "ai", "deps": [], "est": 8, "handler": "requirements",
     "desc": "解析自然语言需求，冻结电气/结构/环境指标（AI 规划，未配 Key 时用确定性规则）",
     "outputs": ["spec/requirements.json"]},
    {"id": "N2", "title": "系统架构与器件选型", "kind": "ai", "deps": ["N1"], "est": 14, "handler": "architecture",
     "desc": "推导功能框图、跨块网络与候选器件（含 LCSC 候选料号与替代关系）",
     "outputs": ["arch/architecture.json"]},
    {"id": "N3", "title": "电源树与去耦设计", "kind": "gen", "deps": ["N2"], "est": 10, "handler": "architecture",
     "desc": "生成输入保护、LDO/DCDC 分级电源、磁珠分域与去耦电容配置",
     "outputs": ["power tree", "decoupling"]},
    {"id": "N4", "title": "原理图与网络生成", "kind": "gen", "deps": ["N2", "N3"], "est": 16, "handler": "schematic",
     "desc": "生成嘉立创 EDA Pro 真格式 .esch2（DEVICE/SYMBOL 库 + SCH_PAGE 实例与连线）",
     "outputs": ["sch/Schematic1/P1.esch2", "pcb/PCB1.epcb2"]},
    {"id": "N5", "title": "ERC 电气规则门禁", "kind": "verify", "deps": ["N4"], "est": 8, "handler": "erc",
     "desc": "上拉/去耦/差分对/位号唯一性/供电路径检查，输出错误与告警清单",
     "outputs": ["verification/erc_report.json"]},
    {"id": "N6", "title": "叠层规划与 PCB 布局", "kind": "gen", "deps": ["N5"], "est": 14, "handler": "place",
     "desc": "按功能块条带装箱、1mm 网格对齐，功率/模拟/接口分区与安装孔",
     "outputs": ["placement", "stackup"]},
    {"id": "N7", "title": "双层布线与间距 DRC", "kind": "verify", "deps": ["N6"], "est": 18, "handler": "route",
     "desc": "A* 网格布线（过孔换层/撕线重布），真实几何逐对复核开路/短路/最小间距",
     "outputs": ["verification/cam_audit.json"]},
    {"id": "N8", "title": "Gerber / BOM / 坐标导出", "kind": "export", "deps": ["N7"], "est": 10, "handler": "export",
     "desc": "输出 RS-274X 光绘（GKO/GTL/GBL/GTO）、BOM 成本与贴片坐标 CPL",
     "outputs": ["gerber/", "bom/BOM.csv", "cpl/PickAndPlace.csv"]},
    {"id": "N9", "title": "3D 装配与包络校验", "kind": "verify", "deps": ["N8"], "est": 8, "handler": "3d",
     "desc": "逐器件包络、连接器外伸与板框干涉检查，生成 3D 堆叠场景",
     "outputs": ["verification/assembly_collision.json", "verification/ports.json"]},
    {"id": "N10", "title": "生产资料打包与 SHA256", "kind": "export", "deps": ["N8", "N9"], "est": 6, "handler": "production",
     "desc": "制造说明、全包 SHA256SUMS 与开发报告归档",
     "outputs": ["production/", "report/REPORT.md"]},
    {"id": "N11", "title": "人工门禁 HOLD 复核", "kind": "gate", "deps": ["N5", "N7", "N9", "N10"], "est": 3, "handler": "gate",
     "desc": "汇总门禁结论；数字样机一律 HOLD，需人工复核料号/结构后再投板",
     "outputs": ["report/summary.json"]},
]

CATEGORY_NODES: dict[str, list[dict[str, Any]]] = {
    "sensor_hub": [
        {"id": "C1", "title": "传感前端与采样链路核对", "kind": "verify", "deps": ["N4"], "est": 6, "handler": "erc",
         "desc": "传感器供电/上拉/基准源/ADC 量程与信号调理链路一致性", "outputs": ["erc"]},
    ],
    "mcu_core": [
        {"id": "C1", "title": "启动模式与下载口核对", "kind": "verify", "deps": ["N4"], "est": 5, "handler": "erc",
         "desc": "BOOT/晶振/复位/ SWD 下载口与 USB 引导完整性", "outputs": ["erc"]},
    ],
    "power_board": [
        {"id": "C1", "title": "热设计与铜厚校核", "kind": "verify", "deps": ["N7"], "est": 8, "handler": "route",
         "desc": "按输出电流核算走线宽度、铜厚、温升与过孔载流", "outputs": ["cam_audit"]},
        {"id": "C2", "title": "纹波与环路补偿检查", "kind": "verify", "deps": ["N4"], "est": 6, "handler": "erc",
         "desc": "输入/输出电容、电感饱和电流、补偿网络与纹波指标", "outputs": ["erc"]},
    ],
    "motor_driver": [
        {"id": "C1", "title": "大电流铜厚与温升校核", "kind": "verify", "deps": ["N7"], "est": 8, "handler": "route",
         "desc": "相线/续流回路/采样电阻温升与爬电距离", "outputs": ["cam_audit"]},
        {"id": "C2", "title": "H 桥死区与保护核对", "kind": "verify", "deps": ["N4"], "est": 6, "handler": "erc",
         "desc": "死区、过流采样、TVS/续流与 MOS 驱动能力", "outputs": ["erc"]},
    ],
    "carrier": [
        {"id": "C1", "title": "跨板互联与压降核对", "kind": "verify", "deps": ["N7"], "est": 7, "handler": "route",
         "desc": "槽位同网映射、背板供电压降与连接器载流", "outputs": ["cam_audit"]},
    ],
    "hmi_board": [
        {"id": "C1", "title": "FPC / 背光与触摸核对", "kind": "verify", "deps": ["N4"], "est": 6, "handler": "erc",
         "desc": "FPC 引脚映射、背光限流、触摸中断上拉与 ESD", "outputs": ["erc"]},
    ],
    "wireless": [
        {"id": "C1", "title": "天线净空与 RF 匹配核对", "kind": "verify", "deps": ["N7"], "est": 8, "handler": "route",
         "desc": "天线净空区、50Ω 匹配网络、RF 走线参考地与外壳距离", "outputs": ["cam_audit"]},
    ],
    "daq": [
        {"id": "C1", "title": "隔离耐压与基准精度核对", "kind": "verify", "deps": ["N4"], "est": 7, "handler": "erc",
         "desc": "隔离电源耐压、基准温漂、输入保护与采样保持", "outputs": ["erc"]},
    ],
    "led_driver": [
        {"id": "C1", "title": "恒流精度与热降额核对", "kind": "verify", "deps": ["N7"], "est": 7, "handler": "route",
         "desc": "采样电阻精度、恒流环路、LED 热降额与铜皮散热", "outputs": ["cam_audit"]},
    ],
    "rpi_hat": [
        {"id": "C1", "title": "HAT 规范与 EEPROM 核对", "kind": "verify", "deps": ["N4"], "est": 6, "handler": "erc",
         "desc": "40-pin 映射、ID EEPROM、3.3V/5V 电源域与 HAT 机械规范", "outputs": ["erc"]},
    ],
    "arduino_shield": [
        {"id": "C1", "title": "Shield 引脚兼容性核对", "kind": "verify", "deps": ["N4"], "est": 6, "handler": "erc",
         "desc": "排针映射、5V 容忍、PWM/中断引脚与叠板高度", "outputs": ["erc"]},
    ],
    "som_carrier": [
        {"id": "C1", "title": "板对板互联与供电时序核对", "kind": "verify", "deps": ["N4"], "est": 7, "handler": "erc",
         "desc": "连接器载流、上电时序、复位与启动模式配置", "outputs": ["erc"]},
        {"id": "C2", "title": "高速接口阻抗与 EMI 核对", "kind": "verify", "deps": ["N7"], "est": 8, "handler": "route",
         "desc": "千兆网/USB 差分阻抗、参考平面连续性与连接器 EMI", "outputs": ["cam_audit"]},
    ],
    "custom": [
        {"id": "C1", "title": "自由需求符合性核对", "kind": "verify", "deps": ["N4"], "est": 6, "handler": "erc",
         "desc": "逐条比对自然语言需求与生成方案的覆盖情况", "outputs": ["erc"]},
    ],
}

INTERFACE_NODES: dict[str, dict[str, Any]] = {
    "USB": {"id": "I1", "title": "USB 差分阻抗与 ESD 核对", "kind": "verify", "deps": ["N7"], "est": 6, "handler": "route",
            "desc": "90Ω 差分、ESD 器件位置、CC 下拉与屏蔽接地", "outputs": ["cam_audit"]},
    "RS485": {"id": "I2", "title": "RS485 终端匹配与隔离核对", "kind": "verify", "deps": ["N4"], "est": 5, "handler": "erc",
              "desc": "120Ω 终端、偏置电阻、TVS 与隔离地", "outputs": ["erc"]},
    "CAN": {"id": "I3", "title": "CAN 终端电阻与保护核对", "kind": "verify", "deps": ["N4"], "est": 5, "handler": "erc",
            "desc": "终端 120Ω、共模电感、TVS 与收发器 standby", "outputs": ["erc"]},
    "以太网": {"id": "I4", "title": "网络变压器与 EMI 核对", "kind": "verify", "deps": ["N7"], "est": 7, "handler": "route",
              "desc": "变压器中心抽头、Bob-Smith 终端、RJ45 屏蔽与 EMI", "outputs": ["cam_audit"]},
    "模拟输入": {"id": "I5", "title": "模拟输入保护与量程核对", "kind": "verify", "deps": ["N4"], "est": 5, "handler": "erc",
                "desc": "输入保护、分压比、阻抗匹配与 ADC 量程覆盖", "outputs": ["erc"]},
}


def build_workflow(category_id: str, params: dict[str, Any] | None = None, wish: str = "") -> dict[str, Any]:
    """按品类 + 接口参数拼装 DAG 工作流（节点 + 由 deps 推导的边）。"""
    params = params or {}
    nodes = [dict(n) for n in BASE_NODES]
    ids = {n["id"] for n in nodes}
    for n in CATEGORY_NODES.get(category_id, []):
        if n["id"] not in ids:
            nodes.append(dict(n))
            ids.add(n["id"])
    for iface in (params.get("interfaces") or []):
        n = INTERFACE_NODES.get(str(iface))
        if n and n["id"] not in ids:
            node = dict(n)
            node["title"] = f"{iface} · {node['title']}"
            nodes.append(node)
            ids.add(n["id"])
    edges = [{"from": d, "to": n["id"]} for n in nodes for d in n["deps"] if d in ids]
    critical = _critical_path(nodes)
    return {
        "id": f"hw-dev-{category_id}",
        "name": f"任意硬件一键开发 · {category_id}",
        "description": "需求 → 架构选型 → 原理图 → ERC → 布局布线 → DRC → 生产资料 → 人工门禁",
        "nodes": nodes,
        "edges": edges,
        "node_count": len(nodes),
        "edge_count": len(edges),
        "estimated_seconds": sum(n["est"] for n in nodes),
        "critical_path": critical,
        "wish": wish,
    }


def _critical_path(nodes: list[dict[str, Any]]) -> list[str]:
    by_id = {n["id"]: n for n in nodes}
    depth: dict[str, int] = {}

    def d(node_id: str) -> int:
        if node_id in depth:
            return depth[node_id]
        node = by_id[node_id]
        depth[node_id] = 1 + max((d(dep) for dep in node["deps"] if dep in by_id), default=0)
        return depth[node_id]

    for nid in by_id:
        d(nid)
    deepest = max(depth.values())
    path: list[str] = []
    cur = [nid for nid, lv in depth.items() if lv == deepest][0]
    while True:
        path.append(cur)
        deps = [dep for dep in by_id[cur]["deps"] if dep in by_id]
        if not deps:
            break
        cur = max(deps, key=lambda x: depth[x])
    return list(reversed(path))


def workflow_templates() -> list[dict[str, Any]]:
    """模板清单（前端工作流模板选择器）。"""
    out = []
    seen: set[str] = set()
    from .hw_catalog import CATEGORIES  # 延迟导入避免循环
    for cat in CATEGORIES:
        wf = build_workflow(cat["id"], {"interfaces": ["USB", "I2C"]})
        out.append({
            "category_id": cat["id"],
            "name": cat["name"],
            "icon": cat["icon"],
            "node_count": wf["node_count"],
            "edge_count": wf["edge_count"],
            "estimated_seconds": wf["estimated_seconds"],
            "critical_path": wf["critical_path"],
            "workflow": wf,
        })
        seen.add(cat["id"])
    return out
