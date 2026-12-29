"""Universal hardware project scanner for ANY JLCEDA Pro / Gerber / STEP folder."""

from __future__ import annotations

import csv
import re
import json
import pathlib
from typing import Any

from .parsers import parse_epcb2_summary, parse_esch2_summary, parse_gerber_rs274x

SKIP_DIRS = {".git", "node_modules", "__pycache__", "backups", ".venv", "RAW_NATIVE_DO_NOT_PLACE"}
GERBER_EXTS = {".gtl", ".g1", ".g2", ".gbl", ".gko", ".gto", ".gbo", ".gts", ".gbs", ".gtp", ".gbp", ".drl"}


def _walk_files(root: pathlib.Path, max_files: int = 800) -> list[pathlib.Path]:
    found: list[pathlib.Path] = []
    if not root.exists():
        return found
    for p in sorted(root.rglob("*")):
        if len(found) >= max_files:
            break
        if any(part.startswith(".") or part in SKIP_DIRS for part in p.relative_to(root).parts):
            continue
        if p.is_file() and not p.is_symlink():
            found.append(p)
    return found


def _gerber_role(p: pathlib.Path) -> str:
    ext = p.suffix.lower()
    mapping = {
        ".gko": "outline",
        ".gtl": "top_copper",
        ".g1": "inner1",
        ".g2": "inner2",
        ".gbl": "bottom_copper",
        ".gto": "top_silk",
        ".gbo": "bottom_silk",
        ".gts": "top_mask",
        ".gbs": "bottom_mask",
        ".drl": "drill",
    }
    return mapping.get(ext, "other")


def _parse_bom(path: pathlib.Path) -> dict[str, Any]:
    rows: list[dict[str, str]] = []
    try:
        with path.open(encoding="utf-8-sig", errors="replace") as f:
            reader = csv.DictReader(f)
            headers = list(reader.fieldnames or [])
            for row in reader:
                if None in row:
                    raise ValueError(f"第 {reader.line_num} 行列数过多，请检查含逗号的位号或重新生成 BOM")
                rows.append({k: str(v or "") for k, v in row.items()})
        return {"file": str(path), "name": path.name, "headers": headers, "row_count": len(rows), "rows": rows}
    except Exception as exc:
        return {"file": str(path), "name": path.name, "error": str(exc), "rows": []}


def _cost_snapshot(path: pathlib.Path) -> dict[str, Any]:
    """Read the Lab2350 report's embedded JSON as data, never execute HTML."""
    try:
        html = path.read_text(encoding="utf-8")
        rows, _ = json.JSONDecoder().raw_decode(html.split(",rows=", 1)[1].lstrip())
        if not isinstance(rows, list) or not rows:
            raise ValueError("缺少报价行")
        for row in rows:
            if not isinstance(row, list) or len(row) != 17 or type(row[6]) is not int or row[6] < 1:
                raise ValueError("不支持的报价行")
            for col in (10, 12, 14):
                price = row[col]
                if price is None and row[col + 1] is None:
                    continue
                if type(price) is not int or price < 0 or price * row[6] != row[col + 1]:
                    raise ValueError("报价与小计不一致")
        return {"name": path.name, "kind": "lab2350", "rows": rows, "row_count": len(rows)}
    except (ValueError, IndexError, OSError) as exc:
        return {"name": path.name, "rows": [], "row_count": 0, "error": str(exc)}


def scan_project(project_dir: str | pathlib.Path) -> dict[str, Any]:
    root = pathlib.Path(project_dir).expanduser().resolve()
    if not root.exists() or not root.is_dir():
        return {"ok": False, "error": f"目录不存在: {root}"}

    files = _walk_files(root,801)
    if len(files)>800:
        return {"ok":False,"error":"文件超过 800 个，请选择单个工程子目录以免检查遗漏"}
    eprj3 = [p for p in files if p.suffix.lower() == ".eprj3"]
    esch2 = [p for p in files if p.suffix.lower() == ".esch2"]
    epcb2 = [p for p in files if p.suffix.lower() == ".epcb2"]
    gerbers = [p for p in files if p.suffix.lower() in GERBER_EXTS]
    steps = [p for p in files if p.suffix.lower() == ".step" or p.name.lower().endswith(".step.zip")]
    pdfs = [p for p in files if p.suffix.lower() == ".pdf"]
    images = [p for p in files if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".svg"}]
    boms = [p for p in files if "bom" in p.name.lower() and p.suffix.lower() == ".csv"]
    sha_files = [p for p in files if "sha256sums" in p.name.lower()]
    cam_audits = [p for p in files if p.name.lower() == "cam_audit.json"]
    collision_files = [p for p in files if p.name.lower() == "assembly_collision.json"]
    port_files = [p for p in files if p.name.lower() == "ports.json"]

    # Prefer non-evidence top-level gerbers if available
    primary_gerbers: dict[str, pathlib.Path] = {}
    for g in gerbers:
        role = _gerber_role(g)
        if role == "other":
            continue
        if role not in primary_gerbers or ("evidence" in str(primary_gerbers[role]) and "evidence" not in str(g)):
            primary_gerbers[role] = g

    boards = []
    if eprj3:
        for e in eprj3:
            bdir = e.parent
            boards.append({
                "name": e.stem,
                "eprj3": str(e),
                "rel": str(e.relative_to(root)),
                "sch_count": len(list(bdir.rglob("*.esch2"))),
                "pcb_count": len(list(bdir.rglob("*.epcb2"))),
            })
    else:
        boards.append({
            "name": root.name,
            "eprj3": None,
            "rel": ".",
            "sch_count": len(esch2),
            "pcb_count": len(epcb2),
        })

    # Parse schematic & PCB summaries (capped for speed)
    sch_summaries = [parse_esch2_summary(p) for p in esch2]
    pcb_summaries = [parse_epcb2_summary(p) for p in epcb2]

    # Parse latest cam_audit
    cam_data = None
    if cam_audits:
        try:
            cam_data = json.loads(cam_audits[0].read_text(encoding="utf-8", errors="replace"))
        except Exception:
            cam_data = None

    # Build 3D scene from real assembly_collision.json + ports.json, or fallback to GKO bbox
    scene_3d = _build_scene_3d(collision_files[0] if collision_files else None, port_files[0] if port_files else None, primary_gerbers.get("outline"), boards)

    reports = [p for p in files if p.name.endswith("_项目总览与BOM成本.html")]
    sources = []
    for path in reports + boms:
        if root not in path.resolve().parents:
            continue
        source = _cost_snapshot(path) if path in reports else _parse_bom(path)
        source["rel"] = str(path.relative_to(root))
        sources.append(source)
    bom_data = next((item for item in sources if item.get("rows")), None)

    def rel_item(p: pathlib.Path) -> dict[str, Any]:
        return {
            "name": p.name,
            "rel": str(p.relative_to(root)),
            "path": str(p),
            "size": p.stat().st_size,
        }

    def read_csv(name):
        path = root/name
        if path.is_file() and not path.is_symlink():
            with path.open(encoding="utf-8-sig",errors="replace") as stream:
                return list(csv.DictReader(stream))
        return []

    variants = []
    # Pick one coherent manufacturing directory per board. Never fill gaps from another board.
    for board in boards or [{"name":root.name}]:
        name = board["name"]
        def matches(path):
            return len(boards)<=1 or name in path.relative_to(root).parts
        matches_gerber = [g for g in gerbers if matches(g) and _gerber_role(g)!="other"]
        if not matches_gerber:
            continue
        directories = {g.parent for g in matches_gerber}
        selected = min(directories,key=lambda d: ("production_HOLD" not in d.parts,
                        -sum(g.parent==d for g in matches_gerber),str(d)))
        layers = {_gerber_role(g):g for g in matches_gerber if g.parent==selected}
        audit = next((a for a in cam_audits if matches(a) and a.parent==selected.parent),None)
        if not audit:
            audit = next((a for a in cam_audits if matches(a)),None)
        try:
            cam = json.loads(audit.read_text()) if audit else None
        except (ValueError,OSError):
            cam = None
        variants.append(dict(name=name, gerber_layers=[dict(role=r,**rel_item(g)) for r,g in sorted(layers.items())],
            cam_audit=cam,cam_audit_path=str(audit) if audit else None))
    hold=next((p for p in files if p.name.startswith("HOLD") and p.suffix==".md"),None)
    notice=hold.read_text(encoding="utf-8",errors="replace")[:4000] if hold else ""
    excluded=[]
    for tag,ref in re.findall(r"([A-Za-z0-9_-]+|顶板|底板|中板)\s+([A-Z]+\d+)\s*(?:必须)?(?:空装|DNP)",notice):
        prefix={"顶板":"top","中板":"mid","底板":"bottom"}.get(tag,tag.lower())
        candidates=[b["name"] for b in boards if b["name"].lower().split("_")[0]==prefix or b["name"]==tag]
        excluded.append((candidates[0] if len(candidates)==1 else tag,ref))
    dnp=[board+"."+ref for board,ref in excluded]
    for src in sources:
        src["dnp"]=dnp
        for row in src["rows"]:
            if not isinstance(row,dict):
                continue
            for board,ref in excluded:
                if row.get("板卡")==board or board in src["rel"].split("/") or len(boards)==1:
                    if ref in re.split(r"[,，;\s]+",row.get("位号") or row.get("Designator") or ""):
                        src["error"]=f"此表含空装 {board}.{ref}，请改选过滤后的 BOM。"
    internal = next((f for f in files if f.name=="erc_report.json"),None)
    try:
        checks = json.loads(internal.read_text()) if internal else {}
    except (OSError,ValueError):
        checks = {}
    return {
        "internal":checks,
        "variants": variants, "review": {"summary":read_csv("summary.csv"),"erc":read_csv("erc.csv"),
        "notice":notice,"dnp":dnp}, "generated":(root/"report/summary.json").is_file(),
        "ok": True,
        "name": root.name,
        "root": str(root),
        "boards": boards,
        "counts": {
            "eprj3": len(eprj3),
            "esch2": len(esch2),
            "epcb2": len(epcb2),
            "gerbers": len(gerbers),
            "steps": len(steps),
            "pdfs": len(pdfs),
            "images": len(images),
            "boms": len(boms),
        },
        "schematics": sch_summaries,
        "pcbs": pcb_summaries,
        "gerber_layers": [
            {"role": role, **rel_item(p)} for role, p in sorted(primary_gerbers.items())
        ],
        "pdfs": [rel_item(p) for p in pdfs[:20]],
        "images": [rel_item(p) for p in images[:40]],
        "steps": [rel_item(p) for p in steps[:12]],
        "sha_manifests": [rel_item(p) for p in sha_files[:6]],
        "cam_audit": cam_data,
        "cam_audit_path": str(cam_audits[0]) if cam_audits else None,
        "bom": bom_data,
        "bom_sources": sources,
        "scene_3d": scene_3d,
    }


def _build_scene_3d(
    collision_path: pathlib.Path | None,
    ports_path: pathlib.Path | None,
    outline_path: pathlib.Path | None,
    boards: list[dict[str, Any]],
) -> dict[str, Any]:
    boxes: list[dict[str, Any]] = []
    source = "未提供装配或板框数据"
    warnings = []
    meta: dict[str, Any] = {}

    if collision_path and collision_path.exists():
        try:
            col = json.loads(collision_path.read_text(encoding="utf-8", errors="replace"))
            source = str(collision_path.name)
            bboxes = col.get("bbox_mm") or {}
            z_levels = col.get("absolute_board_z_mm") or []
            palette = {
                "Bottom_IO": "#1f6f50",
                "Mid_Core": "#245c8f",
                "Top_RF_Display": "#3c4b7a",
            }
            for idx, (name, bb) in enumerate(bboxes.items()):
                if not (isinstance(bb, list) and len(bb) == 6):
                    continue
                x1, y1, z1, x2, y2, z2 = [float(v) for v in bb]
                z_base = float(z_levels[idx]) if idx < len(z_levels) else idx * 9.0
                # Main PCB slab (1.6 mm thick) + envelope ghost
                boxes.append({
                    "id": f"pcb_{name}",
                    "label": name,
                    "group": idx,
                    "kind": "pcb",
                    "color": palette.get(name, "#2d6a4f"),
                    "bounds": [x1, y1, z_base, x2, y2, z_base + 1.6],
                })
                if not col.get("components"):
                    boxes.append(dict(id=f"env_{name}", label=f"{name} 器件范围",group=idx,
                                      kind="envelope",color="#4f7cac",
                                      bounds=[x1,y1,z_base+1.6,x2,y2,z_base+max(1.7,z2)]))
            meta = {
                "groups": col.get("groups"),
                "intersections_count": len(col.get("intersections") or []),
                "clearance":col.get("clearance_check"),
                "boolean_cross_group_tests": col.get("boolean_cross_group_tests"),
            }
        except (OSError, ValueError, TypeError, AttributeError, KeyError):
            warnings.append("装配包络数据读取失败")

    # 逐器件 3D 包络（生成器写入的 assembly_collision.json.components）
    if collision_path and collision_path.exists():
        try:
            col = json.loads(collision_path.read_text(encoding="utf-8", errors="replace"))
            for ref, bb in (col.get("components") or {}).items():
                if isinstance(bb, list) and len(bb) == 6:
                    boxes.append({
                        "id": f"cmp_{ref}",
                        "label": ref,
                        "group": 0,
                        "kind": "component",
                        "color": "#3d4a5c",
                        "bounds": [float(v) for v in bb],
                    })
        except (OSError, ValueError, TypeError, AttributeError, KeyError):
            warnings.append("器件包络数据读取失败")

    if ports_path and ports_path.exists() and not any(b["kind"]=="component" for b in boxes):
        try:
            pd = json.loads(ports_path.read_text(encoding="utf-8", errors="replace"))
            for pname, info in (pd.get("ports") or {}).items():
                bb = info.get("bounds")
                if isinstance(bb, list) and len(bb) == 6:
                    boxes.append({
                        "id": f"port_{pname}",
                        "label": f"{pname} ({info.get('part', 'port')})",
                        "group": 0,
                        "kind": "port",
                        "color": "#d9a441" if pname in ("J6", "J7", "J8") else "#3a506b",
                        "bounds": [float(v) for v in bb],
                    })
        except (OSError, ValueError, TypeError, AttributeError, KeyError):
            warnings.append("接口包络数据读取失败")

        else:
            source = ports_path.name + " · 仅接口包络" if not collision_path else source

    if not boxes and outline_path:
        try:
            parsed = parse_gerber_rs274x(outline_path, max_primitives=1000)
            bx1, by1, bx2, by2 = parsed["bbox_mm"]
            if not parsed["segments"] or bx2 <= bx1 or by2 <= by1 or parsed["truncated"]:
                raise ValueError("Incomplete outline")
            source = f"gerber:{outline_path.name} · 仅外接框，厚度假设 1.6 mm"
            boxes.append({
                "id": "pcb_main", "label": boards[0]["name"] if boards else "Main PCB",
                "group": 0, "kind": "pcb", "color": "#1f6f50",
                "bounds": [bx1, by1, 0.0, bx2, by2, 1.6],
            })
        except (OSError, ValueError, TypeError, KeyError):
            warnings.append("板框数据缺失或不完整")
    if not boxes:
        source = "无有效三维包络"
    return {"source": source, "boxes": boxes, "meta": meta, "warnings": warnings}
