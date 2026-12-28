"""Universal hardware project scanner for ANY JLCEDA Pro / Gerber / STEP folder."""

from __future__ import annotations

import csv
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
        if any(part in SKIP_DIRS for part in p.parts):
            continue
        if p.is_file():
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

    files = _walk_files(root)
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
        for e in eprj3[:12]:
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
    sch_summaries = [parse_esch2_summary(p) for p in esch2[:12]]
    pcb_summaries = [parse_epcb2_summary(p) for p in epcb2[:6]]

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

    return {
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
    source = "synthetic_fallback"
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
                boxes.append({
                    "id": f"env_{name}",
                    "label": f"{name} 器件包络",
                    "group": idx,
                    "kind": "envelope",
                    "color": "#4f7cac",
                    "bounds": [x1 + 1.2, y1 + 1.2, z_base + 1.6, x2 - 1.2, y2 - 1.2, z_base + max(2.2, (z2 - z1) * 0.42)],
                })
            # Add 4 brass standoffs between boards
            if len(bboxes) >= 2:
                xs = [7.1, 42.9]
                ys = [3.05, 42.9]
                top_z = float(z_levels[-1]) if z_levels else (len(bboxes) - 1) * 9.0
                for sx in xs:
                    for sy in ys:
                        boxes.append({
                            "id": f"spacer_{sx}_{sy}",
                            "label": "M2 铜柱",
                            "group": 0,
                            "kind": "spacer",
                            "color": "#d4a359",
                            "bounds": [sx - 1.8, sy - 1.8, 1.6, sx + 1.8, sy + 1.8, top_z],
                        })
            # Add display module if Top board present
            if "Top_RF_Display" in bboxes:
                top_z = float(z_levels[-1]) if z_levels else 17.88
                boxes.append({
                    "id": "screen_st7789",
                    "label": "1.54″ ST7789 IPS",
                    "group": len(bboxes) - 1,
                    "kind": "screen",
                    "color": "#1c2541",
                    "bounds": [9.25, 6.15, top_z + 1.7, 40.75, 39.85, top_z + 4.9],
                })
            meta = {
                "groups": col.get("groups"),
                "intersections_count": len(col.get("intersections") or []),
                "boolean_cross_group_tests": col.get("boolean_cross_group_tests"),
            }
        except Exception:
            pass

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
        except Exception:
            pass

    if ports_path and ports_path.exists():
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
        except Exception:
            pass

    if not boxes:
        bx1, by1, bx2, by2 = 0.0, 0.0, 50.0, 40.0
        if outline_path and outline_path.exists():
            try:
                parsed = parse_gerber_rs274x(outline_path, max_primitives=1000)
                bx1, by1, bx2, by2 = parsed["bbox_mm"]
                source = f"gerber:{outline_path.name}"
            except Exception:
                pass
        boxes.append({
            "id": "pcb_main",
            "label": boards[0]["name"] if boards else "Main PCB",
            "group": 0,
            "kind": "pcb",
            "color": "#1f6f50",
            "bounds": [bx1, by1, 0.0, bx2, by2, 1.6],
        })
        boxes.append({
            "id": "mcu_pkg",
            "label": "主控模块",
            "group": 0,
            "kind": "component",
            "color": "#262b36",
            "bounds": [bx1 + (bx2 - bx1) * 0.35, by1 + (by2 - by1) * 0.35, 1.6, bx1 + (bx2 - bx1) * 0.65, by1 + (by2 - by1) * 0.65, 4.4],
        })

    return {"source": source, "boxes": boxes, "meta": meta}
