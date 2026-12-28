"""DAG 工作流执行引擎：按依赖并行调度节点、SSE 实时回报、支持禁用/取消/重跑。

节点处理器全部落到真实工作（生成器阶段 / AI 调用 / 门禁判定），
卡片上显示的每个数字都来自该节点实际产出的文件或度量。
"""

from __future__ import annotations

import datetime as dt
import json
import os
import pathlib
import queue
import threading
import uuid
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from typing import Any

from . import ai_client
from .hw_generator import ProjectBuilder
from .workflow_defs import build_workflow

RUNS_DIR = pathlib.Path(os.environ.get("PCB_COPILOT_HOME") or (pathlib.Path.home() / ".pcb-copilot")) / "hw-runs"


class HardwareDevRun:
    """一次「任意硬件一键开发」运行：DAG 节点状态机 + 并行调度 + 事件流。"""

    def __init__(self, category_id: str, params: dict[str, Any] | None = None, wish: str = "",
                 ai_cfg: dict[str, Any] | None = None, disabled_nodes: list[str] | None = None,
                 out_root: str | None = None) -> None:
        self.id = uuid.uuid4().hex[:10]
        self.category_id = category_id
        self.params = params or {}
        self.wish = wish
        self.ai_cfg = ai_cfg or {}
        self.disabled = set(disabled_nodes or [])
        self.out_root = out_root
        self.workflow = build_workflow(category_id, self.params, wish)
        self.created_at = dt.datetime.now().isoformat(timespec="seconds")
        self.status = "running"
        self.builder: ProjectBuilder | None = None
        self.plan: dict[str, Any] | None = None
        self.events: list[dict[str, Any]] = []
        self._listeners: list[queue.Queue[dict[str, Any]]] = []
        self._lock = threading.Lock()
        self._cancelled = False
        self.nodes: dict[str, dict[str, Any]] = {}
        for node in self.workflow["nodes"]:
            self.nodes[node["id"]] = {
                "id": node["id"], "title": node["title"], "kind": node["kind"],
                "deps": node["deps"], "est": node["est"], "desc": node.get("desc", ""),
                "handler": node.get("handler", ""), "outputs": node.get("outputs", []),
                "status": "skipped" if node["id"] in self.disabled else "pending",
                "summary": "", "logs": [], "metrics": {}, "artifacts": [],
                "started_at": None, "ended_at": None, "duration": None,
            }

    # ---------- 事件流 ----------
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
        q: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=400)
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

    def cancel(self) -> None:
        self._cancelled = True

    def snapshot(self) -> dict[str, Any]:
        done = sum(1 for n in self.nodes.values() if n["status"] in ("done", "skipped"))
        return {
            "id": self.id,
            "category_id": self.category_id,
            "wish": self.wish,
            "created_at": self.created_at,
            "status": self.status,
            "workflow": {"id": self.workflow["id"], "name": self.workflow["name"],
                         "edges": self.workflow["edges"], "critical_path": self.workflow["critical_path"]},
            "nodes": self.nodes,
            "progress": {"done": done, "total": len(self.nodes),
                         "percent": int(100 * done / max(1, len(self.nodes)))},
            "plan": self.plan,
            "result": self.builder.result() if self.builder else None,
        }

    # ---------- 调度 ----------
    def run(self) -> None:
        try:
            self._execute()
        except Exception as exc:
            self.status = "failed"
            self.emit("done", {"status": "failed", "error": str(exc)})
        finally:
            try:
                RUNS_DIR.mkdir(parents=True, exist_ok=True)
                (RUNS_DIR / f"{self.id}.json").write_text(
                    json.dumps(self.snapshot(), ensure_ascii=False, indent=2), encoding="utf-8")
            except Exception:
                pass

    def _execute(self) -> None:
        self.builder = ProjectBuilder(self.category_id, self.params, self.wish, self.out_root)
        self.emit("started", {"run_id": self.id, "workflow": self.workflow["name"],
                              "nodes": len(self.nodes), "project_dir": str(self.builder.out_dir)})
        deps = {nid: [d for d in node["deps"] if d in self.nodes] for nid, node in self.nodes.items()}
        pending = {nid for nid, node in self.nodes.items() if node["status"] != "skipped"}
        skipped = {nid for nid, node in self.nodes.items() if node["status"] == "skipped"}
        settled = set(skipped)
        running: dict[Any, str] = {}
        failed: set[str] = set()

        with ThreadPoolExecutor(max_workers=3) as pool:
            while pending or running:
                if self._cancelled:
                    for fut in running:
                        fut.cancel()
                    self.status = "cancelled"
                    self.emit("done", {"status": "cancelled"})
                    return
                for nid in sorted(pending):
                    if all(d in settled for d in deps[nid]):
                        if any(d in failed for d in deps[nid]):
                            self._set(nid, "skipped", "上游节点失败，自动跳过", f"! skipped: upstream failed")
                            pending.discard(nid)
                            settled.add(nid)
                            continue
                        self._set(nid, "running", "执行中…", f"▶ {self.nodes[nid]['title']}")
                        running[pool.submit(self._run_node, nid)] = nid
                        pending.discard(nid)
                if not running:
                    if pending:
                        for nid in sorted(pending):
                            self._set(nid, "failed", "依赖成环或缺失，无法调度", "✗ dependency deadlock")
                            failed.add(nid)
                            settled.add(nid)
                        pending.clear()
                    break
                done_futs, _ = wait(list(running), return_when=FIRST_COMPLETED)
                for fut in done_futs:
                    nid = running.pop(fut)
                    try:
                        ok = fut.result()
                    except Exception as exc:
                        ok = False
                        self._set(nid, "failed", f"节点异常：{exc}", f"✗ {exc}")
                    if ok:
                        settled.add(nid)
                    else:
                        failed.add(nid)
                        settled.add(nid)
                self.emit("progress", {"done": len(settled), "total": len(self.nodes)})

        self.status = "done" if not failed else "done_with_failures"
        result = self.builder.result() if self.builder else {}
        self.emit("done", {"status": self.status, "failed": sorted(failed), "result": result})

    # ---------- 节点执行 ----------
    def _run_node(self, nid: str) -> bool:
        node = self.nodes[nid]
        start = dt.datetime.now()
        try:
            handler = node["handler"]
            if handler == "requirements":
                payload = self._node_requirements()
            elif handler == "architecture":
                payload = self._node_architecture(nid)
            elif handler == "gate":
                payload = self.builder.stage_gate()
            elif hasattr(self.builder, f"stage_{handler}"):
                payload = getattr(self.builder, f"stage_{handler}")()
            else:
                payload = {"summary": f"处理器 {handler} 未注册", "metrics": {}}
        except Exception as exc:
            self._set(nid, "failed", f"失败：{exc}", f"✗ {exc}")
            node["started_at"] = start.isoformat(timespec="seconds")
            node["ended_at"] = dt.datetime.now().isoformat(timespec="seconds")
            return False
        node["started_at"] = start.isoformat(timespec="seconds")
        node["ended_at"] = dt.datetime.now().isoformat(timespec="seconds")
        node["duration"] = round((dt.datetime.now() - start).total_seconds(), 2)
        node["metrics"] = payload.get("metrics", {})
        node["artifacts"] = payload.get("artifacts", [])
        for log in payload.get("logs", []):
            node["logs"].append(log)
        self._set(nid, "done", payload.get("summary", "完成"), f"✓ {payload.get('summary', '完成')}")
        return True

    def _node_requirements(self) -> dict[str, Any]:
        """N1 需求解析：配置了 AI Key 就真调用大模型做规划，否则用确定性规则规划。"""
        base = self.builder.stage_requirements()
        rc = ai_client.resolve_config(self.ai_cfg)
        logs = []
        plan: dict[str, Any]
        if rc["has_key"] or rc["protocol"] == "ollama":
            try:
                sys_prompt = ("你是资深硬件架构师。请针对下述硬件需求输出简洁 JSON，字段："
                              "locked_constraints, key_metrics, risks, verification_gates。")
                res = ai_client.chat_completion(
                    [{"role": "user", "content": f"硬件品类：{self.category_id}\n需求：{self.wish or '（按品类默认）'}\n参数：{json.dumps(self.params, ensure_ascii=False)}"}],
                    sys_prompt, self.ai_cfg, timeout=40,
                )
                plan = {"mode": f"ai:{res['provider']}/{res['model']}", "text": res["text"], "wish": self.wish}
                logs.append(f"✓ AI 规划完成（{res['provider']}/{res['model']}）")
            except Exception as exc:
                plan = ai_client.heuristic_wish_plan(self.wish, {"name": self.builder.slug})
                plan["mode"] = "offline-rule"
                logs.append(f"! AI 调用失败，降级规则规划：{exc}")
        else:
            plan = ai_client.heuristic_wish_plan(self.wish, {"name": self.builder.slug})
            plan["mode"] = "offline-rule"
            logs.append("• 未配置外部 AI Key，使用确定性规则规划（可在设置页接入 DeepSeek/OpenAI/Claude/Gemini/Ollama）")
        self.plan = plan
        self.emit("plan", plan)
        base["logs"] = logs
        base["metrics"] = {**base.get("metrics", {}), "planner": plan.get("mode", "")}
        return base

    def _node_architecture(self, nid: str) -> dict[str, Any]:
        """N2/N3 架构与电源树：真实生成框图与电源拓扑，接入 AI 时附带选型建议。"""
        payload = self.builder.stage_architecture()
        if nid == "N3":
            design = self.builder.design
            power = [p for p in design["parts"] if p["kind"] in ("power", "passive") and p["block"] == "power"]
            payload["summary"] = (f"电源树：输入保护 + 分级稳压，功率网络 "
                                  f"{len([n for n in design['nets'] if n in ('VIN', 'VIN_F', 'VIN_P', '5V', '3V3', '1V8')])} 条，"
                                  f"电源域器件 {len(power)} 只，去耦按 IC:100nF 配置")
            payload["metrics"] = {**payload.get("metrics", {}), "power_parts": len(power)}
        if nid == "N2":
            rc = ai_client.resolve_config(self.ai_cfg)
            if rc["has_key"] or rc["protocol"] == "ollama":
                try:
                    res = ai_client.chat_completion(
                        [{"role": "user", "content": f"请为该硬件方案给出 5 条器件选型与风险提示：{json.dumps(self.builder.design['category'], ensure_ascii=False)}"}],
                        "你是硬件选型专家，简短分条回答。", self.ai_cfg, timeout=35,
                    )
                    payload.setdefault("logs", []).append(f"AI 选型建议：{res['text'][:400]}")
                    payload["metrics"]["ai_advice"] = res["text"][:800]
                except Exception as exc:
                    payload.setdefault("logs", []).append(f"! AI 选型建议获取失败：{exc}")
            parts = self.builder.design["parts"]
            payload["metrics"]["candidates"] = [
                {"ref": p["ref"], "value": p["value"], "lcsc": p["lcsc"], "confidence": p["confidence"]}
                for p in parts if p["kind"] in ("mcu", "sensor", "power", "driver", "radio", "analog")
            ][:12]
        return payload

    def _set(self, nid: str, status: str, summary: str = "", log: str | None = None) -> None:
        node = self.nodes[nid]
        node["status"] = status
        if summary:
            node["summary"] = summary
        if log:
            node["logs"].append(log)
        self.emit("node", {"id": nid, "status": status, "summary": node["summary"], "log": log,
                           "kind": node["kind"], "metrics": node.get("metrics", {}),
                           "duration": node.get("duration")})
