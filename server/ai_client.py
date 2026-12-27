"""Multi-provider AI API client (stdlib urllib only).

Supports:
- OpenAI-compatible (`/chat/completions`): OpenAI, DeepSeek, Qwen/DashScope, Zhipu GLM, Moonshot Kimi, vLLM, LM Studio, Ollama (/v1)
- Anthropic Messages API (`/v1/messages`)
- Google Gemini REST API (`generateContent`)
- Ollama native API (`/api/chat`)
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

PRESETS: dict[str, dict[str, Any]] = {
    "openai": {
        "label": "OpenAI / 兼容接口",
        "protocol": "openai",
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-4o-mini",
        "env_key": "OPENAI_API_KEY",
    },
    "deepseek": {
        "label": "DeepSeek",
        "protocol": "openai",
        "base_url": "https://api.deepseek.com/v1",
        "model": "deepseek-chat",
        "env_key": "DEEPSEEK_API_KEY",
    },
    "qwen": {
        "label": "通义千问 (DashScope)",
        "protocol": "openai",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "model": "qwen-plus",
        "env_key": "DASHSCOPE_API_KEY",
    },
    "zhipu": {
        "label": "智谱 GLM",
        "protocol": "openai",
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "model": "glm-4-flash",
        "env_key": "ZHIPU_API_KEY",
    },
    "moonshot": {
        "label": "Moonshot Kimi",
        "protocol": "openai",
        "base_url": "https://api.moonshot.cn/v1",
        "model": "moonshot-v1-8k",
        "env_key": "MOONSHOT_API_KEY",
    },
    "anthropic": {
        "label": "Anthropic Claude",
        "protocol": "anthropic",
        "base_url": "https://api.anthropic.com",
        "model": "claude-sonnet-4-20250514",
        "env_key": "ANTHROPIC_API_KEY",
    },
    "gemini": {
        "label": "Google Gemini",
        "protocol": "gemini",
        "base_url": "https://generativelanguage.googleapis.com/v1beta",
        "model": "gemini-2.5-flash",
        "env_key": "GEMINI_API_KEY",
    },
    "ollama": {
        "label": "Ollama (本地免费)",
        "protocol": "ollama",
        "base_url": "http://127.0.0.1:11434",
        "model": "qwen2.5:7b",
        "env_key": "",
    },
    "custom": {
        "label": "自定义 OpenAI 兼容端点",
        "protocol": "openai",
        "base_url": "http://127.0.0.1:8000/v1",
        "model": "default",
        "env_key": "LLM_API_KEY",
    },
}


def resolve_config(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = cfg or {}
    provider = str(cfg.get("provider") or "deepseek").lower()
    preset = PRESETS.get(provider, PRESETS["custom"])
    protocol = str(cfg.get("protocol") or preset["protocol"]).lower()
    base_url = str(cfg.get("base_url") or preset["base_url"]).rstrip("/")
    model = str(cfg.get("model") or preset["model"])
    api_key = str(cfg.get("api_key") or "").strip()
    if not api_key and preset.get("env_key"):
        api_key = os.environ.get(preset["env_key"], "").strip()
    return {
        "provider": provider,
        "protocol": protocol,
        "base_url": base_url,
        "model": model,
        "api_key": api_key,
        "has_key": bool(api_key),
    }


def _http_json(url: str, payload: dict[str, Any], headers: dict[str, str], timeout: int = 45) -> dict[str, Any]:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:500]
        raise RuntimeError(f"HTTP {exc.code}: {body}") from exc
    except Exception as exc:
        raise RuntimeError(str(exc)) from exc


def chat_completion(
    messages: list[dict[str, str]],
    system_prompt: str,
    cfg: dict[str, Any] | None = None,
    temperature: float = 0.2,
    timeout: int = 45,
) -> dict[str, Any]:
    rc = resolve_config(cfg)
    protocol = rc["protocol"]
    base = rc["base_url"]
    model = rc["model"]
    key = rc["api_key"]

    if protocol in ("openai", "ollama") and protocol == "openai":
        if not key and "127.0.0.1" not in base and "localhost" not in base:
            raise RuntimeError(f"未配置 API Key（{rc['provider']}），请在设置页填写或配置环境变量。")
        headers = {"Content-Type": "application/json"}
        if key:
            headers["Authorization"] = f"Bearer {key}"
        url = base if base.endswith("/chat/completions") else f"{base}/chat/completions"
        payload = {
            "model": model,
            "temperature": temperature,
            "messages": [{"role": "system", "content": system_prompt}, *messages],
        }
        raw = _http_json(url, payload, headers, timeout=timeout)
        text = raw["choices"][0]["message"]["content"]
        return {"ok": True, "provider": rc["provider"], "model": model, "text": text, "usage": raw.get("usage")}

    if protocol == "ollama":
        url = f"{base}/api/chat"
        payload = {
            "model": model,
            "stream": False,
            "messages": [{"role": "system", "content": system_prompt}, *messages],
        }
        raw = _http_json(url, payload, {"Content-Type": "application/json"}, timeout=timeout)
        text = (raw.get("message") or {}).get("content") or ""
        return {"ok": True, "provider": rc["provider"], "model": model, "text": text}

    if protocol == "anthropic":
        if not key:
            raise RuntimeError("未配置 Anthropic API Key。")
        url = f"{base}/v1/messages"
        headers = {
            "Content-Type": "application/json",
            "x-api-key": key,
            "anthropic-version": "2023-06-01",
        }
        payload = {
            "model": model,
            "max_tokens": 1500,
            "temperature": temperature,
            "system": system_prompt,
            "messages": [{"role": m["role"], "content": m["content"]} for m in messages if m["role"] in ("user", "assistant")],
        }
        raw = _http_json(url, payload, headers, timeout=timeout)
        blocks = raw.get("content") or []
        text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
        return {"ok": True, "provider": rc["provider"], "model": model, "text": text, "usage": raw.get("usage")}

    if protocol == "gemini":
        if not key:
            raise RuntimeError("未配置 Gemini API Key。")
        url = f"{base}/models/{model}:generateContent?key={key}"
        contents = [
            {
                "role": "model" if m["role"] == "assistant" else "user",
                "parts": [{"text": m["content"]}],
            }
            for m in messages
            if m["role"] in ("user", "assistant")
        ]
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": contents,
            "generationConfig": {"temperature": temperature},
        }
        raw = _http_json(url, payload, {"Content-Type": "application/json"}, timeout=timeout)
        cands = raw.get("candidates") or []
        parts = ((cands[0].get("content") or {}).get("parts") or []) if cands else []
        text = "".join(p.get("text", "") for p in parts)
        return {"ok": True, "provider": rc["provider"], "model": model, "text": text}

    raise RuntimeError(f"Unsupported AI protocol: {protocol}")


def build_system_prompt(project_summary: dict[str, Any] | None, skill_excerpt: str = "") -> str:
    ctx = json.dumps(project_summary or {}, ensure_ascii=False, indent=2)[:4000]
    return (
        "你是 PCB Copilot —— 基于嘉立创 EDA Pro CLI（lceda-pro）的 AI 硬件设计与自动化验证助手。\n"
        "核心工程纪律：\n"
        "1. 改前必须备份 + SHA-256 校验，严禁直接写源工程。\n"
        "2. 移件用 pcb_PrimitiveComponent.modify() 并强制 get() 回读；save() 后必须关闭重开与导 Gerber 验证。\n"
        "3. 防范自动布线 L2↔L16 层互换；直接写 .esch2/.epcb2 前必须 format validate（补齐 TEXT.strikeout）。\n"
        "4. 绝不删规则凑零 DRC；诚实区分已数字验证 / 模型估算 / 退步项 / 实物 HOLD。\n"
        "5. 回答简洁、结构化、中文输出；涉及坐标/间距/API 时给出可执行的检查步骤。\n\n"
        f"当前扫描到的工程上下文：\n{ctx}\n\n"
        f"{skill_excerpt[:1500]}"
    )


def heuristic_wish_plan(wish: str, project_summary: dict[str, Any] | None) -> dict[str, Any]:
    """Deterministic offline fallback when no AI API key is configured."""
    w = wish.strip()
    wl = w.lower()
    boards = [b["name"] for b in (project_summary or {}).get("boards", [])]
    movable: list[str] = []
    checks = ["SCH↔PCB 逐脚网表一致性", "原生 DRC / 飞线归零", "Gerber 实铜连通与异铜岛最小间距", "丝印压阻焊开窗检查"]
    locked = ["安装孔 NPTH 坐标", "非目标板卡原理图与规则", "未经授权禁止自动下单/发布"]
    steps = [
        "S1: 运行 lceda-pro doctor/session list 并创建带 SHA-256 的时间戳备份副本",
        "S2: 根据目标需求核对板框、安装孔与器件包络是否发生硬冲突",
        "S3: 校验 .esch2/.epcb2 格式并快照逐脚网表",
        "S4: 在副本上执行器件布局修改并逐个 get() 回读校验",
        "S5: 更新走线/原生圆弧并重铺铜（核对物理层序 L1/L15/L16/L2）",
        "S6: 重开回读，跑原生 DRC、Gerber 实铜连通及丝印净空，失败回流修复",
        "S7: 导出 STEP/Gerber/BOM/PickAndPlace 并刷新 2D/3D 预览",
        "S8: 生成 SHA256SUMS，销毁 CLI 会话并输出 HOLD 评审报告",
    ]
    if any(k in wl for k in ("led", "灯", "丝印", "对齐", "居中")):
        movable.append("外露指示灯及配套限流阻容（按实际位号锁定）")
        checks.append("LED 旋转角变更后的 PickAndPlace 极性复核")
    if any(k in wl for k in ("mcx", "接口", "侧插", "缩短", "5mm", "5 mm", "板框")):
        checks.append("接口插头包络敏感度（Ø6.50 / Ø7.50 / Ø8.00 mm）与阻焊开窗间距")
    if any(k in wl for k in ("esp", "c5", "天线", "射频", "wifi")):
        checks.append("天线四层净空铣窗交叠面积 = 0 mm²")
    return {
        "mode": "offline_rule_planner",
        "wish": w,
        "target_boards": boards or ["当前工程板卡"],
        "locked_constraints": locked,
        "movable_candidates": movable or ["待结合用户确认的具体位号清单"],
        "verification_gates": checks,
        "execution_steps": steps,
        "risk_note": "当前未配置外部 AI API，已使用本地规则规划器生成可执行计划；在「设置」中填入任意 AI API Key 后即可启用大模型深度规划与对话。",
        "hold_status": "HOLD_DIGITAL_VERIFIED_PENDING_PHYSICAL",
    }
