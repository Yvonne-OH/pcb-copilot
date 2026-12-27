"""Safe bridge to JLCEDA Pro CLI (`lceda-pro`) with graceful offline fallback."""

from __future__ import annotations

import json
import pathlib
import shutil
import subprocess
from typing import Any

from .parsers import parse_esch2_summary


def _run(args: list[str], timeout: int = 20) -> dict[str, Any]:
    cli = shutil.which("lceda-pro")
    if not cli:
        return {"ok": False, "available": False, "error": "lceda-pro CLI 未在 PATH 中找到"}
    try:
        proc = subprocess.run([cli, *args], capture_output=True, text=True, timeout=timeout)
        out = proc.stdout.strip()
        try:
            parsed = json.loads(out) if out else {}
        except Exception:
            parsed = {"raw": out[:1200]}
        return {
            "ok": proc.returncode == 0 and (parsed.get("ok", True) if isinstance(parsed, dict) else True),
            "available": True,
            "returncode": proc.returncode,
            "data": parsed,
            "stderr": proc.stderr.strip()[:500],
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "available": True, "error": f"命令超时（{timeout}s）: {' '.join(args)}"}
    except Exception as exc:
        return {"ok": False, "available": True, "error": str(exc)}


def doctor() -> dict[str, Any]:
    cli = shutil.which("lceda-pro")
    if not cli:
        return {
            "available": False,
            "connected": False,
            "cli_path": None,
            "version": None,
            "sessions": [],
            "message": "本机未检测到 lceda-pro CLI（仍可使用 AI 规划、文件校验、Gerber/原理图/3D 预览）",
        }
    doc = _run(["doctor"], timeout=10)
    ses = _run(["session", "list"], timeout=10)
    val = (doc.get("data") or {}).get("value") if isinstance(doc.get("data"), dict) else {}
    ses_val = (ses.get("data") or {}).get("value") if isinstance(ses.get("data"), dict) else []
    return {
        "available": True,
        "cli_path": cli,
        "connected": bool((val or {}).get("connected")),
        "endpoint": (val or {}).get("endpoint"),
        "bridgeVersion": (val or {}).get("bridgeVersion"),
        "sessions": ses_val if isinstance(ses_val, list) else [],
        "raw_doctor": doc.get("data"),
    }


def validate_esch2(path: pathlib.Path) -> dict[str, Any]:
    """Validate `.esch2`/`.epcb2` via lceda-pro if present, plus static schema inspection."""
    static = parse_esch2_summary(path)
    cli = shutil.which("lceda-pro")
    cli_result = None
    if cli:
        cli_result = _run(["format", "validate", "--file", str(path)], timeout=20)
    return {
        "file": str(path),
        "name": path.name,
        "static_check": static,
        "cli_available": bool(cli),
        "cli_result": cli_result,
        "passed": static["schema_ok"] and (cli_result["ok"] if cli_result else True),
    }


def close_cli_sessions() -> dict[str, Any]:
    ses = _run(["session", "list"], timeout=10)
    if not ses.get("available"):
        return {"ok": True, "available": False, "closed": []}
    sessions = (ses.get("data") or {}).get("value") or []
    closed = []
    for s in sessions:
        if isinstance(s, dict) and s.get("origin") == "cli":
            sid = s.get("sessionId") or s.get("id")
            if sid:
                _run(["session", "close", "--session", str(sid), "--destroy"], timeout=15)
                closed.append(sid)
    return {"ok": True, "available": True, "closed": closed}
