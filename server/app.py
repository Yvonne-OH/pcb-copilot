"""Zero-dependency HTTP server for PCB Copilot Workbench (REST + SSE + safe file serving)."""

from __future__ import annotations

import json
import mimetypes
import os
import pathlib
import queue
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from . import __version__, ai_client, eda_bridge, hw_catalog, hw_generator, parsers, project_scanner, workflow_defs
from .workflow_engine import RUNS_DIR as HW_RUNS_DIR, HardwareDevRun
from .workflow_runner import RUNS_DIR, WorkflowRun

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
WEB_ROOT = REPO_ROOT / "web"
SAMPLE_DIR = REPO_ROOT / "samples" / "demo-sensor-board"
CONFIG_PATH = pathlib.Path.home() / ".pcb-copilot" / "config.json"

STATE: dict[str, Any] = {
    "active_project": str(SAMPLE_DIR),
    "allowed_roots": [str(REPO_ROOT), str(SAMPLE_DIR)],
    "runs": {},
    "hw_runs": {},
    "scan_cache": None,
}
STATE_LOCK = threading.Lock()


def _detect_default_projects() -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    if SAMPLE_DIR.exists():
        items.append({"label": "Demo Sensor Board（内置通用示例）", "path": str(SAMPLE_DIR)})
    candidates = [
        pathlib.Path.home() / "Documents" / "硬件" / "RP2350B-MINI-A-Instrument" / "V4.3.9",
        pathlib.Path.home() / "Documents" / "硬件" / "RP2350B-MINI-A-Instrument" / "V4.3.4",
    ]
    for c in candidates:
        if c.exists():
            items.append({"label": f"Lab2350 {c.name}（本机已检测到）", "path": str(c)})
    return items


def _load_saved_config() -> dict[str, Any]:
    if CONFIG_PATH.exists():
        try:
            return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"provider": "deepseek", "base_url": ai_client.PRESETS["deepseek"]["base_url"], "model": ai_client.PRESETS["deepseek"]["model"], "has_saved_key": False}


def _safe_under(target: pathlib.Path, roots: list[str]) -> bool:
    rt = target.resolve()
    for r in roots:
        try:
            rt.relative_to(pathlib.Path(r).resolve())
            return True
        except ValueError:
            continue
    return False


def _register_project(path: str) -> dict[str, Any]:
    scan = project_scanner.scan_project(path)
    if scan.get("ok"):
        with STATE_LOCK:
            STATE["active_project"] = scan["root"]
            STATE["scan_cache"] = scan
            if scan["root"] not in STATE["allowed_roots"]:
                STATE["allowed_roots"].append(scan["root"])
    return scan


class CopilotHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_json(self, payload: Any, code: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def _serve_file(self, path: pathlib.Path) -> None:
        if not path.is_file():
            self._send_json({"ok": False, "error": "file not found"}, 404)
            return
        ctype, _ = mimetypes.guess_type(str(path))
        if not ctype:
            ctype = "application/octet-stream"
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        route = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if route == "/api/health":
            with STATE_LOCK:
                active = STATE["active_project"]
            return self._send_json({
                "ok": True,
                "version": __version__,
                "mode": "server",
                "active_project": active,
                "presets": ai_client.PRESETS,
                "known_projects": _detect_default_projects(),
                "saved_ai": _sanitize_config(_load_saved_config()),
                "eda": eda_bridge.doctor(),
            })

        if route == "/api/scan":
            target = (qs.get("path") or [STATE["active_project"]])[0]
            return self._send_json(_register_project(target))

        if route == "/api/eda/doctor":
            return self._send_json(eda_bridge.doctor())

        if route == "/api/gerber":
            fpath = (qs.get("file") or [""])[0]
            p = pathlib.Path(fpath)
            if not p.is_file() or not _safe_under(p, STATE["allowed_roots"]):
                return self._send_json({"ok": False, "error": "非法或不存在的 Gerber 路径"}, 403)
            return self._send_json({"ok": True, **parsers.parse_gerber_rs274x(p)})

        if route == "/api/asset":
            fpath = (qs.get("file") or [""])[0]
            p = pathlib.Path(fpath)
            if not p.is_file() or not _safe_under(p, STATE["allowed_roots"]):
                return self._send_json({"ok": False, "error": "文件不存在或无权限"}, 403)
            return self._serve_file(p)

        if route == "/api/runs":
            with STATE_LOCK:
                mem_runs = [r.snapshot() for r in STATE["runs"].values()]
            mem_ids = {r["id"] for r in mem_runs}
            if RUNS_DIR.exists():
                for fp in sorted(RUNS_DIR.glob("*.json"), reverse=True)[:20]:
                    try:
                        data = json.loads(fp.read_text(encoding="utf-8"))
                        if data.get("id") not in mem_ids:
                            mem_runs.append(data)
                    except Exception:
                        continue
            mem_runs.sort(key=lambda x: x.get("created_at", ""), reverse=True)
            return self._send_json({"ok": True, "runs": mem_runs[:25]})

        if route.startswith("/api/runs/") and route.endswith("/events"):
            run_id = route.split("/")[3]
            with STATE_LOCK:
                run = STATE["runs"].get(run_id)
            if not run:
                return self._send_json({"ok": False, "error": "run not found"}, 404)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            q = run.subscribe()
            try:
                while True:
                    try:
                        ev = q.get(timeout=15)
                        msg = f"data: {json.dumps(ev, ensure_ascii=False)}\n\n".encode("utf-8")
                        self.wfile.write(msg)
                        self.wfile.flush()
                        if ev.get("type") == "done":
                            break
                    except queue.Empty:
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass
            finally:
                run.unsubscribe(q)
            return

        # ---- 任意硬件一键开发 / 工作流 ----
        if route == "/api/hw/catalog":
            return self._send_json({"ok": True, "categories": hw_catalog.get_categories()})

        if route == "/api/hw/templates":
            return self._send_json({"ok": True, "templates": workflow_defs.workflow_templates()})

        if route == "/api/hw/runs":
            with STATE_LOCK:
                mem_runs = [r.snapshot() for r in STATE["hw_runs"].values()]
            mem_ids = {r["id"] for r in mem_runs}
            if HW_RUNS_DIR.exists():
                for fp in sorted(HW_RUNS_DIR.glob("*.json"), reverse=True)[:20]:
                    try:
                        data = json.loads(fp.read_text(encoding="utf-8"))
                        if data.get("id") not in mem_ids:
                            mem_runs.append(data)
                    except Exception:
                        continue
            mem_runs.sort(key=lambda x: x.get("created_at", ""), reverse=True)
            return self._send_json({"ok": True, "runs": mem_runs[:25]})

        if route.startswith("/api/hw/runs/") and route.endswith("/events"):
            run_id = route.split("/")[4]
            with STATE_LOCK:
                run = STATE["hw_runs"].get(run_id)
            if not run:
                return self._send_json({"ok": False, "error": "run not found"}, 404)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            q = run.subscribe()
            try:
                while True:
                    try:
                        ev = q.get(timeout=15)
                        self.wfile.write(f"data: {json.dumps(ev, ensure_ascii=False)}\n\n".encode("utf-8"))
                        self.wfile.flush()
                        if ev.get("type") == "done":
                            break
                    except queue.Empty:
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass
            finally:
                run.unsubscribe(q)
            return

        if route.startswith("/api/hw/runs/"):
            run_id = route.split("/")[4]
            with STATE_LOCK:
                run = STATE["hw_runs"].get(run_id)
            if not run:
                return self._send_json({"ok": False, "error": "run not found"}, 404)
            return self._send_json({"ok": True, "run": run.snapshot()})

        # Static assets
        if route in ("/", "/index.html", "/web", "/web/", "/web/index.html"):
            return self._serve_file(WEB_ROOT / "index.html")
        if route.startswith("/web/"):
            p = (WEB_ROOT / route[5:]).resolve()
            if _safe_under(p, [str(WEB_ROOT)]):
                return self._serve_file(p)
        if route.startswith("/assets/"):
            p = (REPO_ROOT / route[1:]).resolve()
            if _safe_under(p, [str(REPO_ROOT / "assets")]):
                return self._serve_file(p)
        p = (WEB_ROOT / route.lstrip("/")).resolve()
        if _safe_under(p, [str(WEB_ROOT)]) and p.is_file():
            return self._serve_file(p)
        return self._send_json({"ok": False, "error": f"not found: {route}"}, 404)

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        route = parsed.path
        try:
            body = self._read_json()
        except Exception as exc:
            return self._send_json({"ok": False, "error": f"Invalid JSON: {exc}"}, 400)

        if route == "/api/project/select":
            path = str(body.get("path") or "").strip()
            if not path:
                return self._send_json({"ok": False, "error": "路径不能为空"}, 400)
            return self._send_json(_register_project(path))

        if route == "/api/config/ai":
            cfg = {
                "provider": str(body.get("provider") or "deepseek"),
                "protocol": str(body.get("protocol") or ""),
                "base_url": str(body.get("base_url") or ""),
                "model": str(body.get("model") or ""),
            }
            save_key = bool(body.get("persist_key"))
            if save_key and body.get("api_key"):
                cfg["api_key"] = str(body["api_key"]).strip()
            elif not body.get("clear_key"):
                prev = _load_saved_config()
                if prev.get("api_key"):
                    cfg["api_key"] = prev["api_key"]
            CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
            CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
            try:
                os.chmod(CONFIG_PATH, 0o600)
            except Exception:
                pass
            return self._send_json({"ok": True, "saved_ai": _sanitize_config(cfg)})

        if route == "/api/ai/test":
            cfg = _merge_ai_cfg(body.get("ai"))
            try:
                res = ai_client.chat_completion(
                    [{"role": "user", "content": "请回复一句：PCB Copilot API 连接正常。"}],
                    "你是硬件工程助手，简短回复即可。",
                    cfg,
                    timeout=20,
                )
                return self._send_json(res)
            except Exception as exc:
                return self._send_json({"ok": False, "error": str(exc)}, 400)

        if route == "/api/ai/chat":
            messages = body.get("messages") or []
            if not messages:
                return self._send_json({"ok": False, "error": "messages 不能为空"}, 400)
            cfg = _merge_ai_cfg(body.get("ai"))
            with STATE_LOCK:
                scan = STATE.get("scan_cache")
            summary = None
            if scan and scan.get("ok"):
                summary = {
                    "name": scan["name"],
                    "boards": scan["boards"],
                    "counts": scan["counts"],
                    "cam_audit": (scan.get("cam_audit") or {}).get("named_net_count"),
                }
            skill_md = REPO_ROOT / "skills" / "pcb-copilot-lceda" / "SKILL.md"
            skill_txt = skill_md.read_text(encoding="utf-8") if skill_md.exists() else ""
            sys_prompt = ai_client.build_system_prompt(summary, skill_txt)
            rc = ai_client.resolve_config(cfg)
            if not rc["has_key"] and rc["protocol"] != "ollama":
                wish = messages[-1].get("content", "")
                plan = ai_client.heuristic_wish_plan(wish, summary)
                text = (
                    "（离线规则模式 · 未配置外部 AI API Key）\n\n"
                    f"已针对工程 **{plan['target_boards']}** 拆解需求：\n"
                    f"- **锁定边界**：{'、'.join(plan['locked_constraints'])}\n"
                    f"- **核验门禁**：{'、'.join(plan['verification_gates'])}\n\n"
                    "点击下方「按此许愿启动 9 阶段 Workflow」即可直接执行扫描、`.esch2` 格式检查、Gerber 实铜审计与 3D 视图刷新。在「设置」页填入 OpenAI / DeepSeek / 通义千问 / Claude / Gemini / Ollama 即可切换真实大模型！"
                )
                return self._send_json({"ok": True, "provider": "offline", "model": "rule-planner", "text": text})
            try:
                res = ai_client.chat_completion(messages, sys_prompt, cfg, timeout=50)
                return self._send_json(res)
            except Exception as exc:
                return self._send_json({"ok": False, "error": str(exc)}, 502)

        if route == "/api/runs":
            wish = str(body.get("wish") or "").strip() or "全工程巡检与格式/实铜/3D 核验"
            project_dir = str(body.get("project_dir") or STATE["active_project"]).strip()
            create_backup = bool(body.get("create_backup"))
            cfg = _merge_ai_cfg(body.get("ai"))
            _register_project(project_dir)
            run = WorkflowRun(wish=wish, project_dir=project_dir, ai_cfg=cfg, create_backup=create_backup)
            with STATE_LOCK:
                STATE["runs"][run.id] = run
            threading.Thread(target=run.run, daemon=True).start()
            return self._send_json({"ok": True, "run_id": run.id, "run": run.snapshot()}, 201)

        if route == "/api/eda/close-cli":
            return self._send_json(eda_bridge.close_cli_sessions())

        if route == "/api/eda/validate":
            fpath = str(body.get("file") or "").strip()
            p = pathlib.Path(fpath)
            if not p.is_file() or not _safe_under(p, STATE["allowed_roots"]):
                return self._send_json({"ok": False, "error": "非法或不存在的文件路径"}, 403)
            return self._send_json({"ok": True, **eda_bridge.validate_esch2(p)})

        # ---- 任意硬件一键开发 / 工作流 ----
        if route == "/api/hw/plan":
            category_id = str(body.get("category_id") or "").strip()
            if category_id not in hw_catalog.CATEGORY_INDEX:
                return self._send_json({"ok": False, "error": f"未知品类: {category_id}"}, 400)
            params = body.get("params") or {}
            wish = str(body.get("wish") or "").strip()
            wf = workflow_defs.build_workflow(category_id, params, wish)
            design = hw_catalog.build_design(category_id, params)
            rules = design["rules"]
            preview = {
                "category": design["category"],
                "board": design["board"],
                "params": design["params"],
                "parts_count": len(design["parts"]),
                "nets_count": len(design["nets"]),
                "blocks": design["blocks"],
                "parts": [{"ref": p["ref"], "value": p["value"], "footprint": p["footprint"],
                           "kind": p["kind"], "block": p["block"], "lcsc": p["lcsc"],
                           "confidence": p["confidence"], "note": p["note"],
                           "price": p["price"]} for p in design["parts"]],
                "rules": rules,
                "power_nets": sorted(n for n in design["nets"] if n in ("VIN", "VIN_F", "VIN_P", "5V", "3V3", "1V8", "GND")),
                "risks": _plan_risks(design),
            }
            return self._send_json({"ok": True, "workflow": wf, "preview": preview})

        if route == "/api/hw/runs":
            category_id = str(body.get("category_id") or "").strip()
            if category_id not in hw_catalog.CATEGORY_INDEX:
                return self._send_json({"ok": False, "error": f"未知品类: {category_id}"}, 400)
            params = body.get("params") or {}
            wish = str(body.get("wish") or "").strip()
            disabled = [str(x) for x in (body.get("disabled_nodes") or [])]
            cfg = _merge_ai_cfg(body.get("ai"))
            run = HardwareDevRun(category_id, params, wish, cfg, disabled_nodes=disabled)
            with STATE_LOCK:
                STATE["hw_runs"][run.id] = run
                if run.builder and run.builder.out_dir not in STATE["allowed_roots"]:
                    STATE["allowed_roots"].append(str(run.builder.out_dir))
            threading.Thread(target=run.run, daemon=True).start()
            return self._send_json({"ok": True, "run_id": run.id, "run": run.snapshot()}, 201)

        if route.startswith("/api/hw/runs/") and route.endswith("/cancel"):
            run_id = route.split("/")[4]
            with STATE_LOCK:
                run = STATE["hw_runs"].get(run_id)
            if not run:
                return self._send_json({"ok": False, "error": "run not found"}, 404)
            run.cancel()
            return self._send_json({"ok": True, "status": "cancelling"})

        return self._send_json({"ok": False, "error": f"not found: {route}"}, 404)


def _plan_risks(design: dict[str, Any]) -> list[str]:
    """从设计参数推导风险清单（供前端方案预览显示）。"""
    risks: list[str] = []
    rules = design["rules"]
    p = design["params"]
    if float(p.get("max_current", 1) or 1) >= 5:
        risks.append(f"整板电流 {p['max_current']} A：功率走线需 ≥{rules['power_trace_width_mm']} mm 且建议 {rules['copper_weight_oz']} oz 铜厚")
    if str(p.get("temp_grade", "")).startswith("车规"):
        risks.append("车规级温度范围：需复核器件温漂、MLCC 直流偏置与焊点疲劳")
    if p.get("impedance_control"):
        risks.append("阻抗控制：USB/以太网差分 90Ω 需按叠层核算线宽线距并在 Gerber 备注")
    if "以太网" in (p.get("interfaces") or []):
        risks.append("以太网：需网络变压器中心抽头与 Bob-Smith 终端，注意 RJ45 屏蔽接地")
    if design["category"]["id"] == "wireless":
        risks.append("射频：天线净空区禁止铺铜与走线，外壳与电池需留出净空")
    if design["category"]["id"] == "motor_driver":
        risks.append("电机驱动：续流回路面积与采样电阻温升需实测复核")
    if len(design["parts"]) > 30:
        risks.append(f"器件数量 {len(design['parts'])}：建议分功能区复查装配与测试点覆盖")
    risks.append("LCSC 料号为候选，投板前须逐项核对库存与封装")
    return risks


def _merge_ai_cfg(override: dict[str, Any] | None) -> dict[str, Any]:
    saved = _load_saved_config()
    merged = {**saved, **(override or {})}
    if override and not override.get("api_key") and saved.get("api_key"):
        merged["api_key"] = saved["api_key"]
    return merged


def _sanitize_config(cfg: dict[str, Any]) -> dict[str, Any]:
    out = {k: v for k, v in cfg.items() if k != "api_key"}
    out["has_saved_key"] = bool(cfg.get("api_key"))
    return out


def create_server(host: str = "127.0.0.1", port: int = 8787, initial_project: str = "") -> ThreadingHTTPServer:
    chosen = initial_project or str(SAMPLE_DIR)
    if pathlib.Path(chosen).exists():
        _register_project(chosen)
    return ThreadingHTTPServer((host, port), CopilotHandler)
