"""Zero-dependency HTTP server for PCB Copilot Workbench (REST + SSE + safe file serving)."""

from __future__ import annotations

import json
import logging
import re
import shutil
import tempfile
from . import studio
import mimetypes
import os
import pathlib
import queue
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from . import __version__, ai_client, eda_bridge, hw_catalog, parsers, project_scanner, workflow_defs
from .workflow_engine import RUNS_DIR as HW_RUNS_DIR, HardwareDevRun
from .workflow_runner import RUNS_DIR, WorkflowRun

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
WEB_ROOT = REPO_ROOT / "web"
SAMPLE_DIR = REPO_ROOT / "samples" / "demo-sensor-board"
CONFIG_PATH = HW_RUNS_DIR.parent/"config.json"

STATE: dict[str, Any] = {
    "active_project": str(SAMPLE_DIR),
    "allowed_roots": [str(SAMPLE_DIR)],
    "runs": {},
    "hw_runs": {},
    "scan_cache": None,
}
STATE_LOCK = threading.Lock()


def _detect_default_projects() -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    if SAMPLE_DIR.exists():
        items.append({"label": "Demo Sensor Board（内置通用示例）", "path": str(SAMPLE_DIR)})
    return items


def _load_saved_config() -> dict[str, Any]:
    if CONFIG_PATH.exists():
        try:
            cfg=json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if not isinstance(cfg,dict):
                raise ValueError("Invalid config")
            ai_client.resolve_config(cfg)
            return cfg
        except (OSError, ValueError, TypeError):
            logging.warning("无法加载模型配置，已禁用该配置")
    return {"provider": "deepseek", "base_url": ai_client.PRESETS["deepseek"]["base_url"], "model": ai_client.PRESETS["deepseek"]["model"], "has_saved_key": False}


def _safe_under(target: pathlib.Path, roots: list[str]) -> bool:
    rt = target.resolve()
    if rt == CONFIG_PATH.resolve() or rt.name.startswith(".") or ".git" in rt.parts:
        return False
    for r in roots:
        try:
            relative = rt.relative_to(pathlib.Path(r).resolve())
            if not any(part.startswith(".") for part in relative.parts):
                return True
        except ValueError:
            continue
    return False


def _register_project(path: str) -> dict[str, Any]:
    root = pathlib.Path(path).expanduser().resolve()
    store = HW_RUNS_DIR.parent.resolve()
    if root == root.parent or root == pathlib.Path.home().resolve() or store.is_relative_to(root) or (
        root.is_relative_to(store) and not root.is_relative_to(store/"projects")):
        return {"ok":False,"error":"请选择独立硬件工程目录"}
    scan = project_scanner.scan_project(path)
    if scan.get("ok") and not any(scan["counts"].values()):
        return {"ok":False,"error":"目录未包含可识别的工程文件"}
    if scan.get("ok"):
        with STATE_LOCK:
            STATE["active_project"] = scan["root"]
            STATE["scan_cache"] = scan
            # Revoke the last imported directory. Past exports remain accessible for review.
            exports=[p for p in STATE["allowed_roots"] if pathlib.Path(p).is_relative_to(store/"projects")]
            STATE["allowed_roots"]=list(dict.fromkeys(exports+[scan["root"]]))
            HW_RUNS_DIR.parent.mkdir(parents=True,exist_ok=True)
            (HW_RUNS_DIR.parent/"active.txt").write_text(scan["root"])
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
        if length > 1024*1024:
            self.close_connection=True
            raise ValueError("request too large")
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        value = json.loads(raw.decode("utf-8"))
        if not isinstance(value, dict):
            raise ValueError("Expected a JSON object")
        return value

    def _serve_file(self, path: pathlib.Path) -> None:
        if not path.is_file():
            self._send_json({"ok": False, "error": "file not found"}, 404)
            return
        ctype, _ = mimetypes.guess_type(str(path))
        if not ctype:
            ctype = "application/octet-stream"
        size = path.stat().st_size
        self.send_response(200)
        self.send_header("X-Content-Type-Options","nosniff")
        if ctype=="text/html":
            self.send_header("Content-Security-Policy","default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; object-src 'none'")
        if self.path.startswith("/api/asset"):
            self.send_header("Content-Security-Policy","sandbox; default-src 'none'")
            if path.suffix.lower() not in (".pdf",".jpg",".jpeg",".png",".webp"):
                self.send_header("Content-Disposition","attachment; filename*=UTF-8''"+urllib.parse.quote(path.name))
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            with path.open("rb") as stream:
                shutil.copyfileobj(stream,self.wfile,256*1024)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        self.dispatch(self.get_route)

    def do_POST(self):
        self.dispatch(self.post_route)

    def dispatch(self, route):
        host = self.headers.get("Host","")
        origin = self.headers.get("Origin")
        port = self.server.server_port
        allowed_hosts = {f"localhost:{port}", f"127.0.0.1:{port}"}
        if port == 80:
            allowed_hosts.update({"localhost", "127.0.0.1"})
        if (host not in allowed_hosts or len(self.headers.get_all("Host", [])) != 1
                or (origin and origin != "http://"+host)):
            self.close_connection=True
            return self._send_json({"error":"请从工作台本地地址访问"},403)
        if self.headers.get("Transfer-Encoding") or len(self.headers.get_all("Content-Length", [])) > 1:
            self.close_connection=True
            return self._send_json({"error":"请求长度无效"},400)
        if self.command=="POST" and self.headers.get_content_type()!="application/json":
            self.close_connection=True
            return self._send_json({"error":"需要 JSON 请求"},415)
        try:
            route()
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection=True
        except Exception as exc:
            self._send_json({"ok":False,"error":"请求失败 · "+type(exc).__name__},400)

    def get_route(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        route = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if route == "/api/health":
            with STATE_LOCK:
                active = STATE["active_project"]
            return self._send_json({
                "ok": True,
                "version": __version__,
                "pid":os.getpid(),"checkout":str(REPO_ROOT),"storage":str(HW_RUNS_DIR.parent.resolve()),
                "mode": "server",
                "active_project": active,
                "presets": ai_client.PRESETS,
                "known_projects": _detect_default_projects(),
                "saved_ai": _sanitize_config(_load_saved_config()),
                "eda": {"available":bool(shutil.which("lceda-pro")),"sessions":[],"message":"点击刷新获取 EDA 状态"},
            })

        if route == "/api/drawing":
            path = pathlib.Path(qs.get("file",[""])[0])
            if path.suffix not in (".esch2",".epcb2") or not _safe_under(path,STATE["allowed_roots"]):
                return self._send_json({"error":"文件未授权"},403)
            return self._send_json(studio.drawing(path))

        if route == "/api/scan":
            target = (qs.get("path") or [STATE["active_project"]])[0]
            if target not in STATE["allowed_roots"]:
                return self._send_json({"error":"请先选择目标工程"},403)
            return self._send_json(project_scanner.scan_project(target))

        if route == "/api/eda/doctor":
            return self._send_json(eda_bridge.doctor())

        if route == "/api/gerber":
            fpath = (qs.get("file") or [""])[0]
            p = pathlib.Path(fpath)
            if p.suffix.lower() not in project_scanner.GERBER_EXTS or not p.is_file() or not _safe_under(p, STATE["allowed_roots"]):
                return self._send_json({"ok": False, "error": "非法或不存在的 Gerber 路径"}, 403)
            return self._send_json({"ok": True, **parsers.parse_gerber_rs274x(p)})

        if route == "/api/asset":
            fpath = (qs.get("file") or [""])[0]
            p = pathlib.Path(fpath)
            if not p.is_file() or not _safe_under(p, STATE["allowed_roots"]):
                return self._send_json({"ok": False, "error": "文件不存在或无权限"}, 403)
            if p.suffix.lower() not in {".eprj3",".json",".png",".jpeg",".jpg",".webp",".pdf",".step",".zip",".obj",".csv",".md",".xlsx",".esch2",".epcb2",".drl",".gko",".gtl",".gbl",".gto"}:
                return self._send_json({"error":"文件类型未经允许"},403)
            return self._serve_file(p)

        if route == "/api/runs":
            with STATE_LOCK:
                mem_runs = [r.snapshot() for r in STATE["runs"].values()]
            mem_ids = {r["id"] for r in mem_runs}
            if RUNS_DIR.exists():
                for fp in sorted(RUNS_DIR.glob("*.json"),key=lambda p:p.stat().st_mtime, reverse=True)[:20]:
                    try:
                        data = json.loads(fp.read_text(encoding="utf-8"))
                        if not isinstance(data,dict) or not isinstance(data.get("created_at"),str):
                            raise ValueError("Invalid history")
                        if data.get("id")==fp.stem and fp.stem not in mem_ids:
                            mem_runs.append(data)
                    except (OSError,ValueError,AttributeError):
                        logging.warning("已跳过不可读取的历史记录")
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
                for fp in sorted(HW_RUNS_DIR.glob("*.json"),key=lambda p:p.stat().st_mtime, reverse=True)[:20]:
                    try:
                        data = json.loads(fp.read_text(encoding="utf-8"))
                        if not isinstance(data,dict) or not isinstance(data.get("created_at"),str):
                            raise ValueError("Invalid history")
                        if data.get("id")==fp.stem and fp.stem not in mem_ids:
                            mem_runs.append(data)
                    except (OSError,ValueError,AttributeError):
                        logging.warning("已跳过不可读取的历史记录")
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
            if not run and re.fullmatch("[0-9a-f]{10}",run_id):
                path=HW_RUNS_DIR/(run_id+".json")
                if path.exists():
                    return self._send_json({"ok":True,"run":json.loads(path.read_text())})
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

    def post_route(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        route = parsed.path
        try:
            body = self._read_json()
        except ValueError:
            self.close_connection=True
            return self._send_json({"ok": False, "error": "需要有效的 JSON 对象"}, 400)

        if route == "/api/interpret":
            return self._send_json(studio.interpret(str(body.get("wish",""))))
        if route.startswith("/api/runs/") and route.endswith("/cancel"):
            run=STATE["runs"].get(route.split("/")[3])
            if not run:
                return self._send_json({"error":"未找到巡检任务"},404)
            run.cancel()
            return self._send_json({"ok":True})
        if route == "/api/project/select":
            path = str(body.get("path") or "").strip()
            if not path:
                return self._send_json({"ok": False, "error": "路径不能为空"}, 400)
            scan=_register_project(path)
            return self._send_json(scan,200 if scan.get("ok") else 400)

        if route == "/api/config/ai":
            cfg = {
                "provider": str(body.get("provider") or "deepseek"),
                "protocol": str(body.get("protocol") or ""),
                "base_url": str(body.get("base_url") or ""),
                "model": str(body.get("model") or ""),
            }
            ai_client.resolve_config(cfg)
            save_key = body.get("persist_key") is True and not body.get("clear_key")
            if save_key and body.get("api_key"):
                cfg["api_key"] = str(body["api_key"]).strip()
            elif save_key:
                prev = _load_saved_config()
                if prev.get("api_key") and same_endpoint(prev,cfg):
                    cfg["api_key"] = prev["api_key"]
            CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode="w",dir=CONFIG_PATH.parent,delete=False) as tmp:
                json.dump(cfg,tmp)
            os.replace(tmp.name,CONFIG_PATH)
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
            requested = body.get("project_dir")
            scan = project_scanner.scan_project(requested) if requested and requested in STATE["allowed_roots"] else None
            summary = None
            if scan and scan.get("ok"):
                summary = {
                    "name": scan["name"],
                    "boards": [{"name":b["name"]} for b in scan["boards"]],
                    "counts": scan["counts"],
                    "cam_audit": (scan.get("cam_audit") or {}).get("named_net_count"),
                }
            skill_md = REPO_ROOT / "skills" / "pcb-copilot-lceda" / "SKILL.md"
            skill_txt = skill_md.read_text(encoding="utf-8") if skill_md.exists() else ""
            sys_prompt = ai_client.build_system_prompt(summary, skill_txt)
            rc = ai_client.resolve_config(cfg)
            if body.get("use_ai") is not True or (not rc["has_key"] and rc["protocol"] != "ollama"):
                wish = messages[-1].get("content", "")
                plan = ai_client.heuristic_wish_plan(wish, summary)
                text = (
                    "（离线规则模式 · 未启用模型或缺少凭据）\n\n"
                    f"已针对工程 **{plan['target_boards']}** 拆解需求：\n"
                    f"- **锁定边界**：{'、'.join(plan['locked_constraints'])}\n"
                    f"- **核验门禁**：{'、'.join(plan['verification_gates'])}\n\n"
                    "点击下方「按此许愿启动 9 阶段 Workflow」即可直接执行扫描、`.esch2` 格式检查、已有 CAM 记录复核与 3D 视图刷新。在「设置」页填入 OpenAI / DeepSeek / 通义千问 / Claude / Gemini / Ollama 即可切换真实大模型！"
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
            if project_dir not in STATE["allowed_roots"]:
                return self._send_json({"error":"请先加载目标工程"},400)
            if body.get("use_ai") is not True:
                cfg={"offline":True,"provider":"custom"}
            run = WorkflowRun(wish=wish, project_dir=project_dir, ai_cfg=cfg, create_backup=create_backup)
            with STATE_LOCK:
                STATE["runs"][run.id] = run
            threading.Thread(target=run.run, daemon=True).start()
            return self._send_json({"ok": True, "run_id": run.id, "run": run.snapshot()}, 201)

        if route == "/api/eda/validate":
            fpath = str(body.get("file") or "").strip()
            p = pathlib.Path(fpath)
            if p.suffix.lower() not in {".esch2",".epcb2"} or not p.is_file() or not _safe_under(p, STATE["allowed_roots"]):
                return self._send_json({"ok": False, "error": "非法或不存在的文件路径"}, 403)
            return self._send_json({"ok": True, **eda_bridge.validate_esch2(p)})

        # ---- 任意硬件一键开发 / 工作流 ----
        if route in ("/api/hw/plan","/api/hw/runs"):
            category_id = str(body.get("category_id") or "").strip()
            if category_id not in hw_catalog.CATEGORY_INDEX:
                return self._send_json({"ok": False, "error": f"未知品类: {category_id}"}, 400)
            params = body.get("params") or {}
            wish = str(body.get("wish") or "").strip()
            # Restrict parameters to the public catalog; never persist submitted credentials in run snapshots.
            specs = hw_catalog.CATEGORY_INDEX[category_id]["params"]+hw_catalog.COMMON_PARAMS
            params={f["key"]:params[f["key"]] for f in specs if f["key"] in params}
            for field in specs:
                key=field["key"]
                if key not in params: continue
                val=params[key]
                if field["type"]=="number":
                    if type(val) not in (int,float) or not field.get("min",-1e6)<=val<=field.get("max",1e6):
                        return self._send_json({"error":field["label"]+"超出范围"},400)
                    if key in ("channels","layers") and int(val)!=val:
                        return self._send_json({"error":"通道数及层数必须为整数"},400)
                elif field["type"]=="multi":
                    if not isinstance(val,list) or any(v not in field["options"] for v in val):
                        return self._send_json({"error":"接口选择无效"},400)
                elif type(val) not in (bool,str,int,float):
                    return self._send_json({"error":"参数格式无效"},400)
                elif field["type"]=="select" and str(val) not in [str(o) for o in field["options"]]:
                    return self._send_json({"error":"选项不在目录中"},400)
                elif field["type"]=="toggle" and type(val) is not bool:
                    return self._send_json({"error":"开关类型错误"},400)
                elif field["type"]=="text" and (not isinstance(val,str) or len(val)>80 or any(c in val for c in "/\\\r\n|")):
                    return self._send_json({"error":"工程名称不合法"},400)
            if len(wish)>4000:
                return self._send_json({"error":"需求文本太长"},400)

        if route == "/api/hw/plan":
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
            disabled = [str(x) for x in (body.get("disabled_nodes") or [])]
            if any(n.startswith("N") for n in disabled):
                return self._send_json({"error":"核心生成和检查节点不可禁用"},400)
            experts={}
            if body.get("use_ai") is True:
                for role, key in (body.get("routes") or {}).items():
                    if role not in {"architect","schematic","layout","router","cam","bom"}:
                        continue
                    if key=="current":
                        experts[role]=_merge_ai_cfg(body.get("ai"))
                    elif key:
                        provider,model=key.split("::",1)
                        if provider not in ai_client.PRESETS:
                            raise ValueError("provider")
                        experts[role]=_merge_ai_cfg({"provider":provider,"model":model,
                            "base_url":ai_client.PRESETS[provider]["base_url"],"protocol":ai_client.PRESETS[provider]["protocol"]})
            cfg={"experts":experts}
            run = HardwareDevRun(category_id, params, wish, cfg, disabled_nodes=disabled)
            with STATE_LOCK:
                STATE["hw_runs"][run.id] = run
                STATE["allowed_roots"].append(str(run.out_root))
            run.persist()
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


def same_endpoint(a,b):
    left,right=ai_client.resolve_config(a),ai_client.resolve_config(b)
    return all(left[k]==right[k] for k in ("provider","protocol","base_url"))


def _merge_ai_cfg(override):
    saved = _load_saved_config()
    if not override:
        return saved
    merged = dict(override)
    if same_endpoint(saved,merged) and not merged.get("api_key"):
        merged["api_key"]=saved.get("api_key","")
    return merged


def _sanitize_config(cfg: dict[str, Any]) -> dict[str, Any]:
    out = {k:cfg[k] for k in ("provider","protocol","base_url","model") if isinstance(cfg.get(k),str)}
    out["has_saved_key"] = bool(cfg.get("api_key"))
    return out


def create_server(host: str = "127.0.0.1", port: int = 8787, initial_project: str = "") -> ThreadingHTTPServer:
    if host not in ("127.0.0.1","localhost"):
        raise ValueError("本地单用户服务仅允许回环地址")
    server=ThreadingHTTPServer((host,port),CopilotHandler)
    last=HW_RUNS_DIR.parent/"active.txt"
    chosen = initial_project or (last.read_text() if last.exists() else str(SAMPLE_DIR))
    for folder in [HW_RUNS_DIR,RUNS_DIR]:
        for path in folder.glob("*.json"):
            try:
                data=json.loads(path.read_text())
                if data.get("status")=="running":
                    data.update(status="interrupted",error="服务中断，请重试。")
                    for node in data.get("nodes",data.get("stages",{})).values():
                        if node.get("status") in ("pending","running"):
                            node.update(status="interrupted",summary="服务中断")
                    temp=path.with_suffix(".tmp")
                    temp.write_text(json.dumps(data,ensure_ascii=False))
                    temp.replace(path)
                if folder==HW_RUNS_DIR and data.get("status")=="done":
                    directory=(data.get("result") or {}).get("project_dir")
                    if directory and _safe_under(pathlib.Path(directory),[folder.parent/"projects"]):
                        STATE["allowed_roots"].append(directory)
            except (OSError,ValueError,TypeError,AttributeError):
                logging.warning("无法恢复损坏的运行记录")
    if not _register_project(chosen).get("ok"):
        _register_project(str(SAMPLE_DIR))
    return server
