#!/usr/bin/env python3
"""一键开发 + 工作流引擎端到端冒烟测试（纯标准库，零依赖）。

覆盖：品类目录 → DAG 模板 → 分阶段生成 → ERC/CAM 门禁 → HTTP API → SSE 事件流。
"""

from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import threading
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    errors: list[str] = []
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="pcb-copilot-smoke-"))
    import os
    os.environ["PCB_COPILOT_HOME"] = str(tmp)

    from server import hw_catalog, hw_generator, workflow_defs
    from server.workflow_engine import HardwareDevRun

    # 1) 品类目录与 DAG 模板
    cats = hw_catalog.get_categories()
    if len(cats) < 8:
        errors.append(f"品类数量不足: {len(cats)}")
    wf = workflow_defs.build_workflow("sensor_hub", {"interfaces": ["USB", "I2C"]})
    node_ids = {n["id"] for n in wf["nodes"]}
    for e in wf["edges"]:
        if e["from"] not in node_ids or e["to"] not in node_ids:
            errors.append(f"边引用了不存在的节点: {e}")
    if len(wf["critical_path"]) < 5:
        errors.append("关键路径异常")

    # 2) 两个品类的完整生成与门禁
    for cid, name in (("sensor_hub", "Smoke-Sensor"), ("power_board", "Smoke-Power")):
        res = hw_generator.generate_project(cid, {"name": name}, wish="冒烟测试")
        gates = res["gates"]
        if not all(gates.values()):
            errors.append(f"{cid} 门禁未全通过: {gates}")
        proj = pathlib.Path(res["project_dir"])
        for rel in ("sch/Schematic1/P1.esch2", "pcb/PCB1.epcb2", "gerber/Gerber_TopLayer.GTL",
                    "bom/BOM.csv", "cpl/PickAndPlace.csv", "verification/cam_audit.json",
                    "verification/erc_report.json", "verification/assembly_collision.json",
                    "production/SHA256SUMS", "report/REPORT.md"):
            if not (proj / rel).is_file():
                errors.append(f"{cid} 缺少产物: {rel}")
        sch_text = (proj / "sch/Schematic1/P1.esch2").read_text(encoding="utf-8")
        if '"docType":"SCH_PAGE"' not in sch_text:
            errors.append(f"{cid} 原理图不是 SCH_PAGE 真格式")
        if '"strikeout":false' not in sch_text:
            errors.append(f"{cid} TEXT 记录缺少 strikeout:false")

    # 3) 工作流引擎（含节点禁用与并行调度）
    run = HardwareDevRun("motor_driver", {"name": "Smoke-Motor", "interfaces": ["CAN"]},
                         wish="冒烟：两相步进驱动", disabled_nodes=["I3"])
    run.run()
    snap = run.snapshot()
    if snap["status"] != "done":
        errors.append(f"工作流状态异常: {snap['status']}")
    if snap["nodes"]["I3"]["status"] != "skipped":
        errors.append("禁用节点未被跳过")
    if not snap["result"] or not all(snap["result"]["gates"].values()):
        errors.append(f"工作流门禁未通过: {(snap['result'] or {}).get('gates')}")

    # 4) HTTP API + SSE
    from server.app import create_server
    server = create_server(host="127.0.0.1", port=0)
    th = threading.Thread(target=server.serve_forever, daemon=True)
    th.start()
    time.sleep(0.4)

    def get(path: str) -> dict:
        with urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}{path}", timeout=15) as r:
            return json.loads(r.read().decode("utf-8"))

    def post(path: str, payload: dict) -> dict:
        req = urllib.request.Request(f"http://127.0.0.1:{server.server_port}{path}", data=json.dumps(payload).encode("utf-8"),
                                     headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode("utf-8"))

    cat = get("/api/hw/catalog")
    if not cat.get("ok") or len(cat["categories"]) < 8:
        errors.append("GET /api/hw/catalog 异常")
    tpl = get("/api/hw/templates")
    if not tpl.get("ok") or len(tpl["templates"]) < 8:
        errors.append("GET /api/hw/templates 异常")
    plan = post("/api/hw/plan", {"category_id": "daq", "params": {"name": "Smoke-DAQ"}, "wish": "8 通道隔离采集"})
    if not plan.get("ok") or plan["workflow"]["node_count"] < 11:
        errors.append("POST /api/hw/plan 异常")
    if not plan["preview"].get("risks"):
        errors.append("方案预览缺少风险清单")

    created = post("/api/hw/runs", {"category_id": "hmi_board", "params": {"name": "Smoke-HMI"}, "wish": "1.54 寸屏"})
    run_id = created.get("run_id")
    if not run_id:
        errors.append("POST /api/hw/runs 未返回 run_id")
    else:
        events = []
        with urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}/api/hw/runs/{run_id}/events", timeout=120) as r:
            for raw in r:
                line = raw.decode("utf-8").strip()
                if line.startswith("data: "):
                    ev = json.loads(line[6:])
                    events.append(ev["type"])
                    if ev["type"] == "done":
                        break
        if "node" not in events or "done" not in events:
            errors.append(f"SSE 事件不完整: {sorted(set(events))}")
        final = get(f"/api/hw/runs/{run_id}")["run"]
        if final["progress"]["percent"] != 100:
            errors.append(f"运行未完成: {final['progress']}")
        result = final.get("result") or {}
        if not result.get("project_dir") or not pathlib.Path(result["project_dir"]).is_dir():
            errors.append("运行未产出工程目录")
    server.shutdown()

    print(json.dumps({
        "ok": not errors,
        "categories": len(cats),
        "workflow_nodes": wf["node_count"],
        "engine_status": snap["status"],
        "api_run": run_id,
        "sse_events": sorted(set(events)) if run_id else [],
        "errors": errors,
    }, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
