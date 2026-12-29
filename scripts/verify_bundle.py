#!/usr/bin/env python3
"""Self-check for the PCB Copilot competition bundle (stdlib only)."""

from __future__ import annotations

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]


def main() -> int:
    errors: list[str] = []

    required = [
        "README.md", "REVIEW.md", "scripts/test_review.py", "scripts/check_web.cjs",
        "LICENSE",
        ".gitignore",
        "start.sh", "run-local.sh", "web/studio.js", "web/bom.js", "server/studio.py",
        "scripts/repro_comparison.py","scripts/native_review.py","server/readback.py","scripts/verify_runtime.py","scripts/local_service.py",
        "server/__init__.py",
        "server/__main__.py",
        "server/app.py",
        "server/ai_client.py",
        "server/project_scanner.py",
        "server/parsers.py",
        "server/eda_bridge.py",
        "server/workflow_runner.py",
        "server/hw_catalog.py", "server/candidates.json", "server/sensor_pins.py",
        "server/sensor_layout.py", "scripts/test_pin_profile.py", "docs/PINS.md",
        "server/hw_generator.py",
        "server/workflow_defs.py",
        "server/workflow_engine.py",
        "scripts/smoke_oneclick.py",
        "samples/demo-sensor-board/Project.eprj3",
        "samples/demo-sensor-board/sch/Schematic1/P1.esch2",
        "samples/demo-sensor-board/gerber/Gerber_BoardOutlineLayer.GKO",
        "samples/demo-sensor-board/gerber/Gerber_TopLayer.GTL",
        "assets/lab2350/mcx-led-compare.png",
        "assets/lab2350/short-edge-top.png",
        "assets/lab2350/short-edge-front.png",
        "assets/lab2350/step-assembly.png",
        "assets/lab2350/step-exploded.png",
        "assets/lab2350/bottom-gerber-front.png",
        "assets/lab2350/esp32-c5-alignment.png",
        "assets/lab2350/j5-j8-compare.png",
        "docs/SUBMISSION.md",
        "docs/EXPERIENCE.md",
        "docs/WORKFLOW.md",
        "docs/ROADMAP.md",
        "skills/pcb-copilot-lceda/SKILL.md",
        "skills/pcb-copilot-lceda/agents/openai.yaml",
        "skills/pcb-copilot-lceda/references/lceda-cli.md",
        "skills/pcb-copilot-lceda/references/high-speed-si.md",
        "skills/pcb-copilot-lceda/references/arc-geometry.md",
        "skills/pcb-copilot-lceda/references/multi-board-3d.md",
        "skills/pcb-copilot-lceda/references/bom-cost-dfm.md",
        "skills/pcb-copilot-lceda/references/case-lab2350.md",
        "skills/pcb-copilot-lceda/workflows/pcb-wish-loop.workflow.json",
        "scripts/lceda_session_guard.py",
        "scripts/gerber_continuity_summary.py",
        "scripts/data/lab2350_metrics.json",
        "web/index.html",
        "web/styles.css",
        "web/data.js",
        "web/app.js",
    ]
    for rel in required:
        if not (ROOT / rel).is_file():
            errors.append(f"Missing required file: {rel}")

    wf_path = ROOT / "skills/pcb-copilot-lceda/workflows/pcb-wish-loop.workflow.json"
    if wf_path.is_file():
        wf = json.loads(wf_path.read_text(encoding="utf-8"))
        stages = wf.get("stages", [])
        if len(stages) != 9:
            errors.append(f"Expected 9 workflow stages, got {len(stages)}")
        ids = {s.get("id") for s in stages}
        for s in stages:
            for nxt in s.get("next", []):
                if nxt not in ids:
                    errors.append(f"Workflow next target missing: {s.get('id')} -> {nxt}")

    metrics_path = ROOT / "scripts/data/lab2350_metrics.json"
    if metrics_path.is_file():
        m = json.loads(metrics_path.read_text(encoding="utf-8"))
        if m["kpis"]["sch_pcb_pins_total"] != 827:
            errors.append("Unexpected KPI sch_pcb_pins_total")

    sub_path = ROOT / "docs/SUBMISSION.md"
    sub_chars = 0
    if sub_path.is_file():
        txt = sub_path.read_text(encoding="utf-8")
        marker = "<!-- SUBMISSION_BODY_START -->"
        end_marker = "<!-- SUBMISSION_BODY_END -->"
        if marker in txt and end_marker in txt:
            body = txt.split(marker, 1)[1].split(end_marker, 1)[0].strip()
            sub_chars = len(body)
            if sub_chars > 2000:
                errors.append(f"Submission body exceeds 2000 chars: {sub_chars}")
        else:
            errors.append("Missing SUBMISSION_BODY_START/END markers in docs/SUBMISSION.md")

    skill_path = ROOT / "skills/pcb-copilot-lceda/SKILL.md"
    if skill_path.is_file():
        st = skill_path.read_text(encoding="utf-8")
        if not (st.startswith("---") and "name: pcb-copilot-lceda" in st and "description:" in st):
            errors.append("SKILL.md missing valid YAML frontmatter")

    # DAG 工作流模板完整性：节点/边/无环/关键路径
    try:
        sys.path.insert(0, str(ROOT))
        from server import workflow_defs  # noqa: E402
        from server.hw_catalog import CATEGORY_INDEX
        for cid in CATEGORY_INDEX:
            wf = workflow_defs.build_workflow(cid, {"interfaces": ["USB", "I2C"]})
            ids = {n["id"] for n in wf["nodes"]}
            if len(wf["nodes"]) < 11:
                errors.append(f"workflow {cid}: 节点数不足 {len(wf['nodes'])}")
            for e in wf["edges"]:
                if e["from"] not in ids or e["to"] not in ids:
                    errors.append(f"workflow {cid}: 非法边 {e}")
            # 拓扑无环校验
            from graphlib import TopologicalSorter
            deps = {n["id"]:n["deps"] for n in wf["nodes"]}
            order = tuple(TopologicalSorter(deps).static_order())
            if set(order)!=ids or len(ids)!=len(wf["nodes"]):
                errors.append(f"workflow {cid}: dangling dependency or duplicate node")
            if not wf["critical_path"]:
                errors.append(f"workflow {cid}: 关键路径为空")
    except Exception as exc:  # pragma: no cover
        errors.append(f"workflow_defs 校验失败: {exc}")

    result = {
        "ok": not errors,
        "checked_files": len(required),
        "submission_body_chars": sub_chars,
        "errors": errors,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
