"""Real parsers for JLCEDA Pro `.esch2`/`.epcb2` (|| NDJSON) and RS-274X Gerber."""

from __future__ import annotations

import json
import math
import pathlib
import re
from collections import Counter
from typing import Any


def parse_esch2_summary(path: pathlib.Path) -> dict[str, Any]:
    """Parse a JLCEDA Pro `.esch2` schematic sheet and check common defects."""
    counts: Counter[str] = Counter()
    parts: list[dict[str, Any]] = []
    texts_missing_strikeout = 0
    invalid_lines = 0
    designators: list[str] = []
    nets: set[str] = set()
    doc_meta: dict[str, Any] = {}

    pin_count, symbol_refs, current = Counter(), [], ""
    for _lineno, raw in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        if "||" not in line:
            invalid_lines += 1
            continue
        head_s, body_s = line.split("||", 1)
        body_s = body_s.rstrip("|")
        try:
            head = json.loads(head_s)
            body = json.loads(body_s) if body_s else {}
        except Exception:
            invalid_lines += 1
            continue
        rtype = str(head.get("type") or "UNKNOWN")
        if rtype=="DOCHEAD":
            current=body.get("uuid","")
        if rtype=="PIN":
            pin_count[current]+=1
        if rtype=="ATTR" and body.get("key")=="Symbol" and body.get("value") in pin_count:
            symbol_refs.append(body["value"])
        counts[rtype] += 1
        if rtype == "DOCHEAD" and body.get("docType")=="SCH_PAGE":
            doc_meta = {"docType": body.get("docType"), "editVersion": body.get("editVersion"), "uuid": body.get("uuid")}
        elif rtype == "PART":
            parts.append({"id": head.get("id"), "title": body.get("title")})
        elif rtype == "TEXT":
            if "strikeout" not in body:
                texts_missing_strikeout += 1
        elif rtype == "ATTR":
            k = body.get("key")
            v = str(body.get("value") or "").strip()
            if k == "Designator" and v and v not in designators:
                designators.append(v)
            if k in ("NET","Net", "Net Name") and v:
                nets.add(v)
        elif rtype == "WIRE" and body.get("net"):
            nets.add(str(body.get("net")))

    return {
        "file": str(path),
        "name": path.name,
        "board_hint": path.parents[2].name if len(path.parents) >= 3 and path.parent.parent.name == "sch" else path.parent.name,
        "meta": doc_meta,
        "record_counts": dict(counts.most_common(16)),
        "total_records": sum(counts.values()),
        "parts_count": counts.get("COMPONENT", 0),
        "wires_count": counts.get("WIRE", 0),
        "pins_count": sum(pin_count[k] for k in symbol_refs) or counts.get("PIN", 0),
        "texts_count": counts.get("TEXT", 0),
        "texts_missing_strikeout": texts_missing_strikeout,
        "invalid_lines": invalid_lines,
        "sample_designators": designators[:24],
        "named_nets_count": len(nets),
        "sample_nets": sorted(nets)[:24],
        "schema_ok": bool(doc_meta) and invalid_lines == 0 and texts_missing_strikeout == 0,
    }


def parse_epcb2_summary(path: pathlib.Path) -> dict[str, Any]:
    """Parse a JLCEDA Pro `.epcb2` PCB source file."""
    counts: Counter[str] = Counter()
    nets: set[str] = set()
    layers: set[int] = set()
    invalid_lines = 0
    doc_meta: dict[str, Any] = {}

    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line:
            continue
        if "||" not in line:
            invalid_lines += 1
            continue
        head_s, body_s = line.split("||", 1)
        body_s = body_s.rstrip("|")
        try:
            head = json.loads(head_s)
            body = json.loads(body_s) if body_s else {}
        except Exception:
            invalid_lines += 1
            continue
        rtype = str(head.get("type") or "UNKNOWN")
        counts[rtype] += 1
        if rtype == "DOCHEAD" and body.get("docType")=="PCB":
            doc_meta = {"docType": body.get("docType"), "editVersion": body.get("editVersion"), "uuid": body.get("uuid")}
        if isinstance(body, dict):
            if body.get("netName"): nets.add(body["netName"])
            if body.get("net"):
                nets.add(str(body["net"]))
            if isinstance(body.get("layerId"), int):
                layers.add(body["layerId"])

    return {
        "file": str(path),
        "name": path.name,
        "board_hint": path.parent.parent.name,
        "meta": doc_meta,
        "record_counts": dict(counts.most_common(16)),
        "total_records": sum(counts.values()),
        "nets_count": len(nets),
        "layer_ids": sorted(layers)[:20],
        "invalid_lines": invalid_lines,
        "components_count": counts.get("COMPONENT", 0) or counts.get("PART", 0),
        "lines_count": counts.get("LINE", 0),
        "arcs_count": counts.get("ARC", 0),
        "vias_count": counts.get("VIA", 0),
        "pads_count": counts.get("PAD", 0),
    }


def parse_gerber_rs274x(path: pathlib.Path, max_primitives: int = 150000) -> dict[str, Any]:
    """Lightweight RS-274X Gerber parser returning strokes/arcs/flashes in mm."""
    text = path.read_text(encoding="utf-8", errors="replace")
    dec_x, dec_y = 5, 5
    unit_scale = 1.0  # mm
    m_fs = re.search(r"%FSLAX(\d)(\d)Y(\d)(\d)\*%", text)
    if m_fs:
        dec_x, dec_y = int(m_fs.group(2)), int(m_fs.group(4))
    if "%MOIN*%" in text:
        unit_scale = 25.4

    apertures: dict[str, dict[str, Any]] = {}
    for m in re.finditer(r"%ADD(\d+)([CRO]),([0-9.]+)(?:X([0-9.]+))?[^*]*\*%", text):
        code, shape, p1, p2 = m.group(1), m.group(2), float(m.group(3)) * unit_scale, m.group(4)
        apertures[f"D{code}"] = {"shape": shape, "w": p1, "h": float(p2) * unit_scale if p2 else p1}

    cur_x = cur_y = 0.0
    cur_ap = "D10"
    interp = "G01"
    segs: list[list[float]] = []  # [x1, y1, x2, y2, w]
    flashes: list[list[float]] = []  # [x, y, w, h, shapeCode(0=C,1=R)]
    min_x = min_y = float("inf")
    max_x = max_y = float("-inf")
    truncated = False

    def touch(x: float, y: float) -> None:
        nonlocal min_x, min_y, max_x, max_y
        if x < min_x:
            min_x = x
        if y < min_y:
            min_y = y
        if x > max_x:
            max_x = x
        if y > max_y:
            max_y = y

    in_region = False
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("G04") or line.startswith("%"):
            continue
        if "G36" in line:
            in_region = True
            continue
        if "G37" in line:
            in_region = False
            continue
        m_ap = re.match(r"^(?:G54)?(D\d+)\*$", line)
        if m_ap and m_ap.group(1) not in ("D01", "D02", "D03"):
            cur_ap = m_ap.group(1)
            continue
        if line.startswith("G01"):
            interp = "G01"
        elif line.startswith("G02"):
            interp = "G02"
        elif line.startswith("G03"):
            interp = "G03"

        mx = re.search(r"X(-?\d+)", line)
        my = re.search(r"Y(-?\d+)", line)
        mi = re.search(r"I(-?\d+)", line)
        mj = re.search(r"J(-?\d+)", line)
        md = re.search(r"(D0[123])\*", line)
        if not md:
            continue
        nx = (int(mx.group(1)) / (10 ** dec_x)) * unit_scale if mx else cur_x
        ny = (int(my.group(1)) / (10 ** dec_y)) * unit_scale if my else cur_y
        op = md.group(1)
        ap = apertures.get(cur_ap, {"shape": "C", "w": 0.2, "h": 0.2})

        if op == "D01":
            if len(segs) >= max_primitives:
                truncated = True
            elif interp == "G01" or not (mi or mj):
                segs.append([round(cur_x, 3), round(cur_y, 3), round(nx, 3), round(ny, 3), round(ap["w"], 3)])
                touch(cur_x, cur_y)
                touch(nx, ny)
            else:
                ci = (int(mi.group(1)) / (10 ** dec_x)) * unit_scale if mi else 0.0
                cj = (int(mj.group(1)) / (10 ** dec_y)) * unit_scale if mj else 0.0
                cx, cy = cur_x + ci, cur_y + cj
                r = math.hypot(cur_x - cx, cur_y - cy)
                a0 = math.atan2(cur_y - cy, cur_x - cx)
                a1 = math.atan2(ny - cy, nx - cx)
                da = a1 - a0
                if interp == "G02":
                    while da >= 0:
                        da -= 2 * math.pi
                else:
                    while da <= 0:
                        da += 2 * math.pi
                steps = max(4, min(20, int(abs(da) / 0.25) + 1))
                px, py = cur_x, cur_y
                for s in range(1, steps + 1):
                    ang = a0 + da * (s / steps)
                    qx, qy = cx + r * math.cos(ang), cy + r * math.sin(ang)
                    if len(segs) < max_primitives:
                        segs.append([round(px, 3), round(py, 3), round(qx, 3), round(qy, 3), round(ap["w"], 3)])
                    touch(qx, qy)
                    px, py = qx, qy
        elif op == "D03" and not in_region:
            if len(flashes) >= max_primitives:
                truncated = True
            else:
                flashes.append([round(nx, 3), round(ny, 3), round(ap["w"], 3), round(ap["h"], 3), 1 if ap["shape"] == "R" else 0])
                touch(nx, ny)
        cur_x, cur_y = nx, ny

    bbox = [round(min_x, 3), round(min_y, 3), round(max_x, 3), round(max_y, 3)] if min_x < float("inf") else None
    return {
        "file": path.name,
        "apertures_count": len(apertures),
        "segments_count": len(segs),
        "flashes_count": len(flashes),
        "truncated": truncated,
        "bbox_mm": bbox,
        "segments": segs,
        "flashes": flashes,
    }
