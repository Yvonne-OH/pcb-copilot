"""Real background 9-stage `pcb-wish-loop` workflow executor with SSE events."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import pathlib
import queue
import subprocess
import sys
import threading
import time
import uuid
from typing import Any

from . import ai_client, eda_bridge, project_scanner

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
RUNS_DIR = pathlib.Path(os.environ.get("PCB_COPILOT_HOME") or (pathlib.Path.home() / ".pcb-copilot")) / "runs"


def _sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_manifests(root, manifests):
    """Count malformed entries as failures, including empty manifests."""
    checked = bad = 0
    for mf in manifests:
        base = mf.parent.parent if mf.parent.name == "production" else mf.parent
        lines = mf.read_text(encoding="utf-8-sig").splitlines()
        seen = set()
        for raw in lines or [""]:
            checked += 1
            expected, sep, relative = raw.partition("  ")
            target = (base / relative).resolve()
            if (not sep or len(expected) != 64 or pathlib.Path(relative).is_absolute()
                    or not target.is_relative_to(root) or not target.is_file()
                    or target in seen or _sha256_file(target) != expected.lower()):
                bad += 1
            seen.add(target)
    return checked, bad


class WorkflowRun:
    def __init__(self, wish: str, project_dir: str, ai_cfg: dict[str, Any] | None, create_backup: bool) -> None:
        self.id = uuid.uuid4().hex[:10]
        self.wish = wish
        self.project_dir = str(pathlib.Path(project_dir).expanduser().resolve())
        self.ai_cfg = ai_cfg or {}
        self.create_backup = create_backup
        self.created_at = dt.datetime.now().isoformat(timespec="seconds")
        self.status = "running"
        self.stages: dict[str, dict[str, Any]] = {
            f"S{i}": {"status": "pending", "summary": "", "logs": []} for i in range(9)
        }
        self.plan: dict[str, Any] | None = None
        self.report: dict[str, Any] | None = None
        self.events: list[dict[str, Any]] = []
        self._listeners: list[queue.Queue[dict[str, Any]]] = []
        self._lock = threading.Lock()
        self._cancelled = False

    def emit(self, event_type: str, data: dict[str, Any]) -> None:
        ev = {"type": event_type, "ts": dt.datetime.now().strftime("%H:%M:%S"), "data": data}
        with self._lock:
            self.events.append(ev)
            for q in list(self._listeners):
                try:
                    q.put_nowait(ev)
                except queue.Full:
                    pass

    def subscribe(self) -> queue.Queue[dict[str, Any]]:
        q: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=200)
        with self._lock:
            for ev in self.events:
                try:
                    q.put_nowait(ev)
                except queue.Full:
                    break
            self._listeners.append(q)
        return q

    def unsubscribe(self, q: queue.Queue[dict[str, Any]]) -> None:
        with self._lock:
            if q in self._listeners:
                self._listeners.remove(q)

    def _set_stage(self, sid: str, status: str, summary: str = "", log: str | None = None) -> None:
        st = self.stages[sid]
        st["status"] = status
        if summary:
            st["summary"] = summary
        if log:
            st["logs"].append(log)
        self.persist()
        self.emit("stage", {"id": sid, "status": status, "summary": st["summary"], "log": log})

    def cancel(self) -> None:
        self._cancelled = True

    def snapshot(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "wish": self.wish,
            "project_dir": self.project_dir,
            "created_at": self.created_at,
            "status": self.status,
            "stages": self.stages,
            "plan": self.plan,
            "report": self.report,
        }

    def run(self) -> None:
        try:
            self._execute()
        except Exception as exc:
            self.status = "failed"
            self.emit("done", {"status": "failed", "error": type(exc).__name__})
        finally:
            self.ai_cfg.clear()
            self.persist()

    def persist(self):
        RUNS_DIR.mkdir(parents=True,exist_ok=True)
        temp=RUNS_DIR/(self.id+".tmp")
        temp.write_text(json.dumps(self.snapshot(),ensure_ascii=False))
        temp.replace(RUNS_DIR/(self.id+".json"))

    def _check_cancel(self) -> bool:
        if self._cancelled:
            self.status = "cancelled"
            self.emit("done", {"status": "cancelled"})
            return True
        return False

    def _execute(self) -> None:
        # Pre-scan for context
        scan = project_scanner.scan_project(self.project_dir)
        if not scan.get("ok"):
            self._set_stage("S0", "failed", scan.get("error", "工程扫描失败"), f"✗ {scan.get('error')}")
            self.status = "failed"
            self.emit("done", {"status": "failed", "error": scan.get("error")})
            return

        # S0: Wish parsing (real AI if key configured, else deterministic planner)
        self._set_stage("S0", "running", "解析自然语言需求…", f"$ wish: {self.wish}")
        rc = ai_client.resolve_config(self.ai_cfg)
        brief_ctx = {
            "name": scan["name"],
            "boards": [{"name":b["name"]} for b in scan["boards"]],
            "counts": scan["counts"],
            "cam_named_nets": (scan.get("cam_audit") or {}).get("named_net_count"),
        }
        if not self.ai_cfg.get("offline") and (rc["has_key"] or rc["protocol"] == "ollama"):
            try:
                sys_prompt = ai_client.build_system_prompt(brief_ctx) + "\n请严格输出简洁 JSON，字段包含 locked_constraints, movable_candidates, verification_gates, execution_steps, risk_note。"
                res = ai_client.chat_completion(
                    [{"role": "user", "content": f"硬件需求：{self.wish}"}],
                    sys_prompt,
                    self.ai_cfg,
                    timeout=35,
                )
                self.plan = {
                    "mode": f"ai:{res['provider']}/{res['model']}",
                    "wish": self.wish,
                    "raw_text": res["text"],
                }
                self._set_stage("S0", "done", f"AI 规划完成（{res['provider']}/{res['model']}）", f"✓ AI ({res['model']}) returned planning text")
            except Exception as exc:
                self.plan = ai_client.heuristic_wish_plan(self.wish, brief_ctx)
                self._set_stage("S0", "warn", "AI 调用失败，已降级本地规则规划", f"! AI fallback: {type(exc).__name__}")
        else:
            self.plan = ai_client.heuristic_wish_plan(self.wish, brief_ctx)
            self._set_stage("S0", "done", "离线规则规划完成（可填入 API Key 启用大模型）", "✓ offline rule planner generated change_spec")
        self.emit("plan", self.plan)
        if self._check_cancel():
            return
        time.sleep(0.2)

        # S1: EDA CLI doctor + optional timestamped SHA-256 backup
        self._set_stage("S1", "running", "探测 lceda-pro 与备份守卫…", "$ lceda-pro doctor && session list")
        doc = eda_bridge.doctor()
        if doc["available"]:
            self._set_stage("S1", "running", f"CLI 已检测到（connected={doc['connected']}）", f"✓ lceda-pro sessions={len(doc['sessions'])}")
        else:
            self._set_stage("S1", "running", "CLI 未安装，继续执行离线文件级核验", "! lceda-pro not found; offline file verification enabled")

        backup_info = None
        if self.create_backup:
            bk_root = RUNS_DIR.parent / "backups"
            guard = REPO_ROOT / "scripts" / "lceda_session_guard.py"
            proc = subprocess.run(
                [sys.executable, str(guard), "backup", "--src", self.project_dir, "--dst", str(bk_root), "--tag", f"run_{self.id}"],
                capture_output=True, text=True,
            )
            if proc.returncode == 0:
                backup_info = json.loads(proc.stdout)
                self._set_stage("S1", "done", f"已备份 {backup_info['files']} 个文件并通过 SHA-256", f"✓ backup -> {backup_info['backup_dir']}")
            else:
                self._set_stage("S1", "warn", "备份跳过（检查权限）", f"! backup failed: exit {proc.returncode}")
        else:
            self._set_stage("S1", "done", "只读演练模式（未写入原工程）", "✓ readonly guard active: zero mutation to source project")
        if self._check_cancel():
            return
        time.sleep(0.2)

        # S2: Constraints & project scan summary
        c = scan["counts"]
        self._set_stage(
            "S2", "done",
            f"识别 {len(scan['boards'])} 个工程板卡 / {c['esch2']} 原理图 / {c['epcb2']} PCB / {c['gerbers']} Gerber",
            f"✓ scanned {scan['name']}: eprj3={c['eprj3']} esch2={c['esch2']} epcb2={c['epcb2']} gerber={c['gerbers']} step={c['steps']}",
        )
        time.sleep(0.18)

        # S3: Real .esch2 format validation (CLI + static strikeout check!)
        self._set_stage("S3", "running", "校验原理图 .esch2 格式与必填字段…", "$ validate .esch2 (TEXT.strikeout & NDJSON)")
        sch_results = []
        sch_issues = 0
        for s in scan["schematics"]:
            if self._check_cancel():return
            res = eda_bridge.validate_esch2(pathlib.Path(s["file"]))
            sch_results.append({"name": res["name"], "passed": res["passed"], "missing_strikeout": res["static_check"]["texts_missing_strikeout"], "invalid_lines": res["static_check"]["invalid_lines"]})
            if not res["passed"]:
                sch_issues += 1
                self._set_stage("S3", "running", "", f"! {res['name']}: missing_strikeout={res['static_check']['texts_missing_strikeout']}, invalid={res['static_check']['invalid_lines']}")
            else:
                self._set_stage("S3", "running", "", f"✓ {res['name']}: schema OK ({res['static_check']['total_records']} records)")
        if not sch_results:
            self._set_stage("S3", "warn", "未发现 .esch2 文件（跳过源校验）", "• no .esch2 sheets found")
        elif sch_issues:
            self._set_stage("S3", "warn", f"检出 {sch_issues} 份原理图存在格式缺陷（需补齐必填字段）", f"⚠ {sch_issues}/{len(sch_results)} schematic(s) flagged")
        else:
            self._set_stage("S3", "done", f"{len(sch_results)}/{len(sch_results)} 份原理图格式通过", f"✓ all {len(sch_results)} sheets passed format check")
        if self._check_cancel():
            return
        time.sleep(0.18)

        # S4: Layout dry-run plan gate
        self._set_stage(
            "S4", "done",
            "只读巡检 · 未编辑 PCB，未运行原生 DRC",
            "只读检查，不写入工程",
        )
        time.sleep(0.18)

        # S5: Routing / Layer stack guard
        layer_roles = [g["role"] for g in scan["gerber_layers"]]
        self._set_stage(
            "S5", "done",
            f"已识别 Gerber 层：{', '.join(layer_roles) or '无'}（仅层清单，未验证内层网络）",
            f"✓ layer inventory: {layer_roles or ['none']}",
        )
        time.sleep(0.18)

        self._set_stage("S6","running","复核已有 CAM 记录")
        cam_eval = {}
        for group in scan.get("variants") or [dict(name=scan["name"],cam_audit_path=scan.get("cam_audit_path"))]:
            audit = group["cam_audit_path"]
            result = {}
            if audit:
                proc = subprocess.run([sys.executable,str(REPO_ROOT/"scripts/gerber_continuity_summary.py"),
                    "--audit",audit,"--min-gap","0.12"],capture_output=True,text=True,timeout=30)
                try:
                    result = json.loads(proc.stdout)
                except ValueError:
                    result = {"overall_pass":False,"error":"CAM 审计记录无法解析"}
            cam_eval[group["name"]] = result
        status = "done" if all(r.get("overall_pass") for r in cam_eval.values()) else "warn"
        msg = " · ".join(f"{k} {v.get('named_net_count','—')} 网 {'通过' if v.get('overall_pass') else '待核'}" for k,v in cam_eval.items())
        self._set_stage("S6",status,"已有记录 · "+msg,msg)
        if self._check_cancel():
            return

        # S7: 2D / 3D / Deliverables ready
        boxes_n = len((scan.get("scene_3d") or {}).get("boxes", []))
        self._set_stage(
            "S7", "done" if boxes_n and not scan["scene_3d"].get("warnings") else "warn",
            f"预览已刷新：{c['images']} 图片 · {c['pdfs']} PDF · {c['steps']} STEP · 3D 体素 {boxes_n} 个",
            f"预览数据统计，三维包络 {boxes_n} 个",
        )
        time.sleep(0.15)

        # S8: SHA256SUMS manifest verification & HOLD verdict
        manifests = [pathlib.Path(m["path"]) for m in scan.get("sha_manifests", [])]
        checked, bad = verify_manifests(pathlib.Path(self.project_dir), manifests)
        sha_status = f"{checked - bad}/{checked} ok" if checked else "未提供 SHA256 清单"
        state = "done" if checked and not bad else "warn"
        self._set_stage("S8",state,f"归档复核 · {sha_status} · 维持 HOLD",
                        f"manifest count={len(manifests)}: {sha_status} · state=HOLD")

        self.report = {
            "project": scan["name"],
            "sch_checks": sch_results,
            "sch_issues": sch_issues,
            "cam_eval": cam_eval,
            "backup": backup_info,
            "eda_available": doc["available"],
            "sha_status": sha_status,
            "hold_state": "HOLD",
        }
        self.status = "done"
        self.emit("done", {"status": "done", "report": self.report})
