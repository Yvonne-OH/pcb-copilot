"""任意硬件一键生成器：从「品类 + 参数 + 需求文本」生成完整可交付工程。

产物（全部为真实格式，可被 EDA / 板厂 / 本工作台直接读取）：
  spec/requirements.json      需求与指标冻结
  arch/architecture.json      系统框图（方块 + 跨块网络）
  sch/Schematic1/P1.esch2     JLCEDA Pro 原理图（`||` NDJSON，TEXT 带 strikeout）
  pcb/PCB1.epcb2              JLCEDA Pro PCB（布局 + 走线 + 过孔）
  gerber/*.GKO|GTL|GBL|GTO    真实 RS-274X（板框 / 顶层 / 底层 / 丝印）
  bom/BOM.csv + bom/cost.json 物料清单与成本（含 LCSC 候选料号）
  cpl/PickAndPlace.csv        贴片坐标文件
  verification/*.json         ERC / CAM 实铜审计 / 端口 / 3D 装配包络
  production/                 制造说明 + SHA256SUMS 归档
  report/summary.json + REPORT.md  一键开发报告
"""

from __future__ import annotations

import csv
import datetime as dt
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
import math
import os
import pathlib
from typing import Any

from .hw_catalog import build_design
from . import studio
import re

POWER_NETS = {"VIN", "VIN_F", "VIN_P", "5V", "3V3", "1V8", "5V_ISO", "GND_ISO", "VREF_3V3", "3V3_A"}
PLANE_NETS = {"GND"}

EPS = 1e-6


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------
def _coord(v: float) -> int:
    return int(round(v * 1e5))


def _sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _ndjson(head: dict[str, Any], body: dict[str, Any]) -> str:
    return json.dumps(head, ensure_ascii=False, separators=(",", ":")) + "||" + json.dumps(body, ensure_ascii=False, separators=(",", ":")) + "|"


def _seg_dist(ax1: float, ay1: float, ax2: float, ay2: float, bx1: float, by1: float, bx2: float, by2: float) -> float:
    """两条线段的最小距离（含相交=0）。"""

    def pt_seg(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
        dx, dy = x2 - x1, y2 - y1
        if abs(dx) < EPS and abs(dy) < EPS:
            return math.hypot(px - x1, py - y1)
        t = ((px - x1) * dx + (py - y1) * dy) / (dx * dx + dy * dy)
        t = max(0.0, min(1.0, t))
        return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))

    def ccw(x1: float, y1: float, x2: float, y2: float, x3: float, y3: float) -> float:
        return (x2 - x1) * (y3 - y1) - (y2 - y1) * (x3 - x1)

    d1 = ccw(ax1, ay1, ax2, ay2, bx1, by1)
    d2 = ccw(ax1, ay1, ax2, ay2, bx2, by2)
    d3 = ccw(bx1, by1, bx2, by2, ax1, ay1)
    d4 = ccw(bx1, by1, bx2, by2, ax2, ay2)
    if ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0)):
        return 0.0
    return min(
        pt_seg(ax1, ay1, bx1, by1, bx2, by2),
        pt_seg(ax2, ay2, bx1, by1, bx2, by2),
        pt_seg(bx1, by1, ax1, ay1, ax2, ay2),
        pt_seg(bx2, by2, ax1, ay1, ax2, ay2),
    )


# ---------------------------------------------------------------------------
# 布局：按功能块分条带，行式装箱
# ---------------------------------------------------------------------------
def _place_parts(design: dict[str, Any]) -> dict[str, dict[str, float]]:
    """功能块分条带 + 行式装箱。

    条带宽度 = 器件最小需求 + 按占面积分配的余量，且精确铺满可用板长（不越界）；
    器件尺寸/中心全部对齐 1mm 网格，引脚因此天然落在网格点上。
    """
    if design.get("mode")=="pin-review":
        from . import sensor_layout
        return sensor_layout.place(design)
    board = design["board"]
    L = float(board["length_mm"])
    W = float(board["width_mm"])
    parts = design["parts"]
    margin = 2.0

    def even(v: float) -> float:
        return max(2.0, math.ceil(v / 2.0) * 2.0)

    sizes: dict[str, tuple[float, float]] = {}
    for p in parts:
        n_side = max(1, (len(p["pins"]) + 1) // 2)
        w = even(float(p["size"][0]))
        d = even(max(float(p["size"][1]), (n_side - 1) * 2.0 + 2.0))
        sizes[p["ref"]] = (w, d)

    by_block: dict[str, list[dict[str, Any]]] = {}
    for p in parts:
        by_block.setdefault(p["block"], []).append(p)
    areas = {b: sum(sizes[q["ref"]][0] * sizes[q["ref"]][1] + 8.0 for q in items) for b, items in by_block.items()}
    total = sum(areas.values()) or 1.0

    mins = {b: max(sizes[q["ref"]][0] for q in items) + 2.0 for b, items in by_block.items()}
    usable = L - 2 * margin
    if sum(mins.values()) > usable:
        old_length=L
        L = math.ceil((sum(mins.values()) + 2 * margin) / 2.0) * 2.0
        board["length_mm"] = L
        board["auto_grown_mm"] = float(board.get("auto_grown_mm", 0.0)) + (L-old_length)
        usable = L - 2 * margin
    rest = max(0.0, usable - sum(mins.values()))
    band_w = {b: mins[b] + rest * (areas[b] / total) for b in by_block}

    def attempt(width: float) -> tuple[dict[str, dict[str, float]], bool]:
        x0 = margin
        placements: dict[str, dict[str, float]] = {}
        overflow = False
        for block_id, items in by_block.items():
            cx = x0 + 1.0
            cy = margin + 1.0
            row_h = 0.0
            for part in sorted(items, key=lambda q: (-sizes[q["ref"]][0] * sizes[q["ref"]][1], q["ref"])):
                w, d = sizes[part["ref"]]
                if cx + w + 1.0 > x0 + band_w[block_id] and cx > x0 + 1.0:
                    cx = x0 + 1.0
                    cy += row_h + 4.0
                    row_h = 0.0
                if cy + d + margin > width:
                    overflow = True
                px = float(math.ceil((cx + w / 2.0) - EPS))
                py = float(math.ceil((cy + d / 2.0) - EPS))
                placements[part["ref"]] = {"x": px, "y": py, "w": w, "d": d, "rot": 0.0, "block": block_id}
                cx += w + 4.0
                row_h = max(row_h, d)
            x0 += band_w[block_id]
        return placements, overflow

    width = W
    placements, overflow = attempt(width)
    for _ in range(8):
        if not overflow:
            break
        width += 10.0
        placements, overflow = attempt(width)
    if width != W:
        board["width_mm"] = width
        board["auto_grown_mm"] = float(board.get("auto_grown_mm", 0.0)) + (width - W)
    return placements


def _pin_positions(part: dict[str, Any], pl: dict[str, float]) -> dict[str, tuple[float, float]]:
    """引脚坐标落在 1mm 网格点：左右两侧、纵向 2mm 节距（焊盘间距由此天然 ≥2mm）。"""
    pins = part["pins"]
    out: dict[str, tuple[float, float]] = {}
    left = [pn for i, pn in enumerate(pins) if i % 2 == 0]
    right = [pn for i, pn in enumerate(pins) if i % 2 == 1]
    for group, sign in ((left, -1.0), (right, 1.0)):
        n = len(group)
        for i, pn in enumerate(group):
            x = pl["x"] + sign * pl["w"] / 2.0
            y = pl["y"] + (i - (n - 1) / 2.0) * 2.0
            out[pn["name"]] = (round(x, 3), round(y, 3))
    return out


# ---------------------------------------------------------------------------
# 网格布线器（A*，按层占格，几何上保证异网间距）
# ---------------------------------------------------------------------------
GRID_MM = 1.0


def _merge_tracks(tracks):
    """A* branches can revisit copper. Preserve each net/layer/width union once."""
    intervals = {}
    for s in tracks:
        vertical = s["x1"] == s["x2"]
        axis, fixed = ("y","x") if vertical else ("x","y")
        if s[fixed+"1"] != s[fixed+"2"]:
            raise ValueError("expected orthogonal track")
        key = (s["layer"],s["net"],s["w"],axis,fixed,s[fixed+"1"])
        intervals.setdefault(key,[]).append(sorted([s[axis+"1"],s[axis+"2"]]))
    merged = []
    for (layer,net,width,axis,fixed,value), ranges in intervals.items():
        spans = []
        for lo,hi in sorted(ranges):
            if spans and lo<=spans[-1][1]:
                spans[-1][1]=max(spans[-1][1],hi)
            elif lo<hi:
                spans.append([lo,hi])
        for lo,hi in spans:
            merged.append({"layer":layer,"net":net,"w":width,axis+"1":lo,axis+"2":hi,
                           fixed+"1":value,fixed+"2":value})
    return merged


def _route(design: dict[str, Any], placements: dict[str, dict[str, float]]) -> dict[str, Any]:
    """双层网格 A* 布线器：器件体禁行、焊盘占格、允许打孔换层，几何上保证异网间距。

    所有几何量均落在 1mm 网格上，因此异网最小间距由栅距决定（实测 ≥0.3mm），
    可被 cam_audit 用真实几何逐对复核，而不是"声明式通过"。
    """
    if design.get("mode")=="pin-review":
        from . import sensor_layout
        return sensor_layout.route(design, placements)
    import heapq

    board = design["board"]
    L, W = float(board["length_mm"]), float(board["width_mm"])
    signal_w = max(0.2, float(design["rules"]["min_trace_width_mm"]))
    power_w = float(design["rules"]["power_trace_width_mm"])
    step = GRID_MM
    nx, ny = int(L / step) + 1, int(W / step) + 1

    def cell_of(x: float, y: float) -> tuple[int, int]:
        return (int(round(x / step)), int(round(y / step)))

    def pos_of(c: tuple[int, int]) -> tuple[float, float]:
        return (round(c[0] * step, 3), round(c[1] * step, 3))

    # 1) 焊盘与测试点（全部落在网格点）
    pads: list[dict[str, Any]] = []
    pin_xy: dict[tuple[str, str], tuple[float, float]] = {}
    for part in design["parts"]:
        pl = placements[part["ref"]]
        pp = _pin_positions(part, pl)
        for index,pin in enumerate(part["pins"],1):
            xy = pp[pin["name"]]
            pin_xy[(part["ref"], pin["name"])] = xy
            pads.append({"ref": part["ref"], "pin": pin["name"], "number":pin.get("number",str(index)), "net": pin["net"],
                         "x": xy[0], "y": xy[1], "dia": 0.85, "layer": 1})
    tps = []
    for ref, net, x, y in (("TP1", "3V3", 3.0, 1.0), ("TP2", "GND", 5.0, 1.0)):
        if net not in design["nets"]:
            continue
        pads.append({"ref": ref, "pin": "1", "net": net, "x": x, "y": y, "dia": 1.0, "layer": 1})
        tps.append({"ref": ref, "net": net, "x": x, "y": y})

    # 2) 禁行区只针对焊盘本体与过孔落点（真实 PCB 允许走线从器件体下方穿过）
    blocked: set[tuple[int, int]] = set()
    for p in pads:
        ci, cj = cell_of(p["x"], p["y"])
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                blocked.add((ci + di, cj + dj))

    def make_occ() -> dict[int, dict[tuple[int, int], str]]:
        occ: dict[int, dict[tuple[int, int], str]] = {1: {}, 2: {}}
        for p in sorted(pads, key=lambda q: (q["net"], q["ref"])):
            occ[1].setdefault(cell_of(p["x"], p["y"]), p["net"])
        return occ

    pad_nets: dict[tuple[int, int], str] = {}
    for p in pads:
        pad_nets.setdefault((int(round(p["x"])), int(round(p["y"]))), p["net"])

    def _near_foreign_pad(c: tuple[int, int], net: str) -> bool:
        for dx, dy in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)):
            owner = pad_nets.get((c[0] + dx, c[1] + dy))
            if owner is not None and owner != net:
                return True
        return False

    def neighbours(c: tuple[int, int]) -> list[tuple[int, int]]:
        i, j = c
        out = []
        for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ni, nj = i + di, j + dj
            if 1 <= ni < nx-1 and 1 <= nj < ny-1:
                out.append((ni, nj))
        return out

    def astar3d(start: tuple[int, int], goal: tuple[int, int], net: str, prefer: int,
                occ: dict[int, dict[tuple[int, int], str]]) -> list[tuple[int, int, int]] | None:
        def passable(c: tuple[int, int], layer: int) -> bool:
            owner = occ[layer].get(c)
            return owner is None or owner == net

        def via_ok(c: tuple[int, int]) -> bool:
            # 过孔不得落在异网焊盘及其紧邻格（孔环会侵入焊盘）
            for di in (-1, 0, 1):
                for dj in (-1, 0, 1):
                    owner = pad_nets.get((c[0] + di, c[1] + dj))
                    if owner is not None and owner != net:
                        return False
            return passable(c, 1) and passable(c, 2)

        start_state = (start[0], start[1], 1)  # SMD 焊盘在顶层，进出都必须回到顶层
        goal_xy = goal

        def h(state: tuple[int, int, int]) -> int:
            return abs(state[0] - goal_xy[0]) + abs(state[1] - goal_xy[1])

        openh: list[tuple[int, int, tuple[int, int, int]]] = [(h(start_state), 0, start_state)]
        came: dict[tuple[int, int, int], tuple[int, int, int]] = {}
        gscore = {start_state: 0}
        seen: set[tuple[int, int, int]] = set()
        while openh:
            _, g, cur = heapq.heappop(openh)
            if cur in seen:
                continue
            seen.add(cur)
            if (cur[0], cur[1]) == goal_xy and cur[2] == 1:
                path = [cur]
                while cur in came:
                    cur = came[cur]
                    path.append(cur)
                return path[::-1]
            ci, cj, cl = cur
            for nb in neighbours((ci, cj)):
                if not passable(nb, cl):
                    continue
                state = (nb[0], nb[1], cl)
                ng = g + 1 + (2 if _near_foreign_pad(nb, net) else 0)
                if ng < gscore.get(state, 10**9):
                    gscore[state] = ng
                    came[state] = cur
                    heapq.heappush(openh, (ng + h(state), ng, state))
            if via_ok((ci, cj)):
                other = 2 if cl == 1 else 1
                state = (ci, cj, other)
                ng = g + 6
                if ng < gscore.get(state, 10**9):
                    gscore[state] = ng
                    came[state] = cur
                    heapq.heappush(openh, (ng + h(state), ng, state))
        return None

    def merge_pts(pts: list[tuple[float, float]]) -> list[tuple[float, float]]:
        if len(pts) < 3:
            return pts
        out = [pts[0]]
        for i in range(1, len(pts) - 1):
            x0, y0 = out[-1]
            x1, y1 = pts[i]
            x2, y2 = pts[i + 1]
            if abs((x1 - x0) * (y2 - y1) - (y1 - y0) * (x2 - x1)) > EPS:
                out.append(pts[i])
        out.append(pts[-1])
        return out

    def route_all(occ: dict[int, dict[tuple[int, int], str]], net_order: list[str]
                  ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[str]]:
        top: list[dict[str, Any]] = []
        bottom: list[dict[str, Any]] = []
        vias: list[dict[str, Any]] = []
        unrouted: list[str] = []
        for net in net_order:
            nodes = design["nets"][net]
            pts: list[tuple[float, float]] = []
            keys: list[tuple[str, str]] = []
            for nd in nodes:
                key = tuple(nd.split(".", 1))
                if key in pin_xy:
                    pts.append(pin_xy[key])
                    keys.append(key)
            if any(tp["net"] == net for tp in tps):
                for tp in tps:
                    if tp["net"] == net:
                        pts.append((tp["x"], tp["y"]))
                        keys.append((tp["ref"], "1"))
            if len(pts) < 2:
                continue
            is_power = net in POWER_NETS or net in PLANE_NETS
            width = 0.6 if net in PLANE_NETS else (power_w if is_power else signal_w)
            prefer = 2 if is_power else 1

            # 最近邻成链：总长最短、拥堵最小
            remaining = list(range(len(pts)))
            chain_idx = [remaining.pop(0)]
            while remaining:
                last = chain_idx[-1]
                nxt = min(remaining, key=lambda i: (pts[i][0] - pts[last][0]) ** 2 + (pts[i][1] - pts[last][1]) ** 2)
                remaining.remove(nxt)
                chain_idx.append(nxt)

            for a_i, b_i in zip(chain_idx, chain_idx[1:]):
                a, b = pts[a_i], pts[b_i]
                path = astar3d(cell_of(a[0], a[1]), cell_of(b[0], b[1]), net, prefer, occ)
                if not path:
                    unrouted.append(f"{net}:{keys[a_i][0]}->{keys[b_i][0]}")
                    continue
                run: list[tuple[int, int, int]] = [path[0]]
                occ[path[0][2]][(path[0][0], path[0][1])] = net
                for st in path[1:]:
                    if st[2] != run[-1][2]:
                        _flush_run(run, net, width, top, bottom, vias)
                        vias.append({"net": net, "x": pos_of((st[0], st[1]))[0], "y": pos_of((st[0], st[1]))[1],
                                     "dia": 0.6, "drill": 0.3})
                        run = [st]
                    else:
                        run.append(st)
                    occ[st[2]][(st[0], st[1])] = net
                _flush_run(run, net, width, top, bottom, vias)
        return top, bottom, vias, unrouted

    def _flush_run(run: list[tuple[int, int, int]], net: str, width: float,
                   top: list[dict[str, Any]], bottom: list[dict[str, Any]], vias: list[dict[str, Any]]) -> None:
        if len(run) < 2:
            return
        layer = run[0][2]
        pts = merge_pts([pos_of((c[0], c[1])) for c in run])
        layer_list = bottom if layer == 2 else top
        for j in range(len(pts) - 1):
            p1, p2 = pts[j], pts[j + 1]
            if abs(p1[0] - p2[0]) < EPS and abs(p1[1] - p2[1]) < EPS:
                continue
            layer_list.append({"net": net, "layer": layer,
                               "x1": p1[0], "y1": p1[1], "x2": p2[0], "y2": p2[1], "w": width})

    # 3) 多种布线顺序各布一遍，取最优；仍未通的再做"失败网优先"撕线重布
    all_nets = sorted(design["nets"])
    orders = [
        sorted(all_nets, key=lambda n: (len(design["nets"][n]), n)),   # 短网优先
        sorted(all_nets, key=lambda n: (-len(design["nets"][n]), n)),  # 长网优先
        all_nets,                                                       # 字典序
        list(reversed(all_nets)),  # 让靠后的网络也有机会优先逃线
    ]
    best: tuple[list, list, list, list] | None = None
    for order in orders:
        t, b, v, u = route_all(make_occ(), order)
        if best is None or len(u) < len(best[3]):
            best = (t, b, v, u)
        if not u:
            break
    assert best is not None
    if best[3]:
        failed_nets = sorted({x.split(":", 1)[0] for x in best[3]})
        order = failed_nets + [n for n in all_nets if n not in failed_nets]
        t, b, v, u = route_all(make_occ(), order)
        if len(u) < len(best[3]):
            best = (t, b, v, u)
    top, bottom, vias, unrouted = best
    top,bottom = _merge_tracks(top), _merge_tracks(bottom)
    vias=list({(v["net"],v["x"],v["y"]):v for v in vias}.values())

    return {"pads": pads, "top": top, "bottom": bottom, "vias": vias, "test_points": tps,
            "unrouted": unrouted,
            "pin_xy": {f"{k[0]}.{k[1]}": v for k, v in pin_xy.items()}}


# ---------------------------------------------------------------------------
# CAM 实铜审计（真实几何计算：开路 / 短路 / 层内最小间距）
# ---------------------------------------------------------------------------
def cam_audit(design: dict[str, Any], routed: dict[str, Any], board_name: str) -> dict[str, Any]:
    pads = routed["pads"]
    segs = routed["top"] + routed["bottom"]
    vias = routed["vias"]

    def objects(layer: int) -> list[dict[str, Any]]:
        out = []
        for p in pads:
            if p["layer"] == layer:
                if "width" in p:
                    out.append(dict(net=p["net"] or (p["ref"],p["pin"]),kind="rect",r=0,
                                    seg=(p["x"]-p["width"]/2,p["y"]-p["height"]/2,
                                         p["x"]+p["width"]/2,p["y"]+p["height"]/2)))
                    continue
                out.append({"net": p["net"], "kind": "pad", "x": p["x"], "y": p["y"], "r": p["dia"] / 2.0,
                            "seg": (p["x"], p["y"], p["x"], p["y"]), "w": p["dia"]})
        for s in segs:
            if s["layer"] == layer:
                out.append({"net": s["net"], "kind": "seg", "x": s["x1"], "y": s["y1"], "r": s["w"] / 2.0,
                            "seg": (s["x1"], s["y1"], s["x2"], s["y2"]), "w": s["w"]})
        for v in vias:
            out.append({"net": v["net"], "kind": "via", "x": v["x"], "y": v["y"], "r": v["dia"] / 2.0,
                        "seg": (v["x"], v["y"], v["x"], v["y"]), "w": v["dia"]})
        return out

    spacing: dict[str, Any] = {}
    shorts: dict[str, Any] = {}
    min_gap_all = 999.0
    for layer, tag in ((1, "GTL"), (2, "GBL")):
        objs = objects(layer)
        min_gap = 999.0
        below = 0
        for i in range(len(objs)):
            a = objs[i]
            for j in range(i + 1, len(objs)):
                b = objs[j]
                if a["net"] == b["net"]:
                    continue
                # Exact distance for axis-aligned rectangles, round caps and orthogonal tracks.
                ax,ay,bx,by=a["seg"]
                cx,cy,dx,dy=b["seg"]
                gx=max(0,min(ax,bx)-max(cx,dx),min(cx,dx)-max(ax,bx))
                gy=max(0,min(ay,by)-max(cy,dy),min(cy,dy)-max(ay,by))
                d = math.hypot(gx,gy) - a["r"] - b["r"]
                if d < min_gap:
                    min_gap = d
                if d < 0:
                    key = f"{tag}:{a['net']}/{b['net']}"
                    shorts[key] = shorts.get(key, 0) + 1
                elif d < 0.12:
                    below += 1
        if min_gap == 999.0:
            min_gap = 1.0
        min_gap_all = min(min_gap_all, min_gap)
        spacing[tag] = {"min_spacing_mm": round(min_gap, 4), "below_0p12": below, "islands": len(objs)}
        min_gap = min_gap

    # 开路检测：同网络几何连通性（距离 <= 线宽/2 之和 + 数值舍入容差）
    opens: dict[str, Any] = {}
    by_net: dict[str, list[dict[str, Any]]] = {}
    for p in pads:
        if not p["net"]:
            continue  # NC pads still participate in copper clearance above.
        by_net.setdefault(p["net"], []).append({"x": p["x"], "y": p["y"], "r": p["dia"] / 2.0, "layer": p["layer"], "kind": "pad"})
    for s in segs:
        by_net.setdefault(s["net"], []).append({"x": s["x1"], "y": s["y1"], "r": s["w"] / 2.0, "layer": s["layer"], "kind": "seg",
                                                "x2": s["x2"], "y2": s["y2"]})
    for v in vias:
        by_net.setdefault(v["net"], []).append({"x": v["x"], "y": v["y"], "r": v["dia"] / 2.0, "layer": 0, "kind": "via"})
    for net, items in by_net.items():
        n = len(items)
        parent = list(range(n))

        def find(i: int) -> int:
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        def union(i: int, j: int) -> None:
            ri, rj = find(i), find(j)
            if ri != rj:
                parent[ri] = rj

        for i in range(n):
            a = items[i]
            ax1, ay1, ax2, ay2 = a["x"], a["y"], a.get("x2", a["x"]), a.get("y2", a["y"])
            for j in range(i + 1, n):
                b = items[j]
                if a["layer"] and b["layer"] and a["layer"] != b["layer"] and a["kind"] != "via" and b["kind"] != "via":
                    continue
                bx1, by1, bx2, by2 = b["x"], b["y"], b.get("x2", b["x"]), b.get("y2", b["y"])
                if _seg_dist(ax1, ay1, ax2, ay2, bx1, by1, bx2, by2) <= a["r"] + b["r"] + 1e-8:
                    union(i, j)
        comps = len({find(i) for i in range(n)})
        if comps > 1:
            opens[net] = {"islands": comps, "pads": sum(1 for it in items if it["kind"] == "pad")}

    test_pads = []
    for tp in routed["test_points"]:
        net_exists = tp["net"] not in opens and any(p["net"]==tp["net"] and p["ref"]!=tp["ref"] for p in pads)
        test_pads.append({"ref": tp["ref"], "expected": tp["net"], "passed": bool(net_exists)})

    return {
        "board": board_name,
        "named_net_count": len(by_net),
        "opens": opens,
        "shorts": shorts,
        "missing_pads": sorted({(p["ref"],k["name"],k["net"]) for p in design["parts"] for k in p["pins"]}
                               - {(p["ref"],p["pin"],p["net"]) for p in pads}),
        "top_test_pads": test_pads,
        "inter_island_spacing": spacing,
        "geometry": {"pads": len(pads), "segments": len(segs), "vias": len(vias)},
        "min_gap_mm": round(min_gap_all, 4),
        "threshold_mm": 0.16 if design.get("mode")=="pin-review" else 0.12,
    }


# ---------------------------------------------------------------------------
# ERC 检查（基于真实网表）
# ---------------------------------------------------------------------------
def erc_check(design: dict[str, Any]) -> dict[str, Any]:
    nets = design["nets"]
    parts = design["parts"]
    issues: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    single = [n for n, nodes in nets.items() if len(nodes) < 2 and not n.startswith("SLOT")]
    for n in single:
        issues.append({"level": "warning", "code": "ERC001", "net": n, "msg": f"网络 {n} 仅 1 个引脚（悬空/未连接）"})

    def has_part(net: str, kind: str) -> bool:
        for p in parts:
            if p["kind"] == kind and any(pin["net"] == net for pin in p["pins"]):
                return True
        return False

    for net in ("I2C_SDA", "I2C_SCL"):
        if len(nets.get(net, [])) >= 2 and not has_part(net, "passive"):
            issues.append({"level": "error", "code": "ERC010", "net": net, "msg": f"{net} 缺少上拉电阻"})

    if "USB_DP" in nets and "USB_DN" in nets:
        if len(nets["USB_DP"]) < 2 or len(nets["USB_DN"]) < 2:
            issues.append({"level": "error", "code": "ERC020", "net": "USB_DP/DN", "msg": "USB 差分对存在未连接引脚"})
    elif "USB_DP" in nets or "USB_DN" in nets:
        issues.append({"level": "error", "code": "ERC021", "net": "USB", "msg": "USB 差分对不完整"})

    ics = [p for p in parts if p["kind"] in ("mcu", "sensor", "analog", "driver", "radio", "display", "interface")]
    caps = [p for p in parts if p["lib_key"] == "CAP_100N"]
    if len(caps) < len(ics):
        warnings.append({"level": "warning", "code": "ERC030", "msg": f"去耦电容 {len(caps)} 颗 < IC 数 {len(ics)}，建议每电源引脚配 100nF"})

    refs = [p["ref"] for p in parts]
    if len(refs) != len(set(refs)):
        issues.append({"level": "error", "code": "ERC040", "msg": "位号重复"})

    if not any(p["kind"] == "protect" for p in parts):
        warnings.append({"level": "warning", "code": "ERC050", "msg": "输入端缺少过流/过压保护器件"})

    power_nets = [n for n in nets if n in POWER_NETS]
    for n in power_nets:
        if len(nets[n]) < 2:
            issues.append({"level": "error", "code": "ERC060", "net": n, "msg": f"电源网络 {n} 未形成供电路径"})

    errors = [i for i in issues if i["level"] == "error"]
    return {
        "checked_nets": len(nets),
        "checked_parts": len(parts),
        "errors": errors,
        "warnings": warnings + [i for i in issues if i["level"] == "warning"],
        "pass": len(errors) == 0,
        "gates": {
            "no_dangling_error": len(errors) == 0,
            "pullups_present": not any(i["code"] == "ERC010" for i in issues),
            "usb_pair_complete": not any(i["code"] in ("ERC020", "ERC021") for i in issues),
            "unique_designators": not any(i["code"] == "ERC040" for i in issues),
        },
    }


# ---------------------------------------------------------------------------
# Gerber 输出
# ---------------------------------------------------------------------------
def _gerber_header(comment: str, apertures: list[tuple[int, str]]) -> list[str]:
    lines = [f"G04 Layer: {comment}*", "G04 HOLD - REVIEW ONLY - NOT FOR FABRICATION*", "%FSLAX45Y45*%", "%MOMM*%"]
    for dcode, spec in apertures:
        lines.append(f"%ADD{dcode}{spec}*%")
    lines.append("G01*")
    return lines


def write_gerbers(out_dir: pathlib.Path, design: dict[str, Any], routed: dict[str, Any]) -> list[dict[str, Any]]:
    gdir = out_dir / "gerber"
    gdir.mkdir(parents=True, exist_ok=True)
    board = design["board"]
    L, W = float(board["length_mm"]), float(board["width_mm"])
    r = 2.0  # 板框圆角

    # 板框 GKO
    lines = _gerber_header("BoardOutlineLayer", [(10, "C,0.20")])
    lines += [
        "G54D10*",
        f"G01X{_coord(r)}Y0D02*",
        f"G01X{_coord(L - r)}Y0D01*",
        f"G03X{_coord(L)}Y{_coord(r)}I0J{_coord(r)}D01*",
        f"G01X{_coord(L)}Y{_coord(W - r)}D01*",
        f"G03X{_coord(L - r)}Y{_coord(W)}I-{_coord(r)}J0D01*",
        f"G01X{_coord(r)}Y{_coord(W)}D01*",
        f"G03X0Y{_coord(W - r)}I0J-{_coord(r)}D01*",
        f"G01X0Y{_coord(r)}D01*",
        f"G03X{_coord(r)}Y0I{_coord(r)}J0D01*",
        "M02*",
    ]
    (gdir / "Gerber_BoardOutlineLayer.GKO").write_text("\n".join(lines) + "\n", encoding="utf-8")

    # 顶/底层铜
    for fname, layer, comment in (("Gerber_TopLayer.GTL", 1, "TopLayer"), ("Gerber_BottomLayer.GBL", 2, "BottomLayer")):
        sizes = {s["w"] for s in routed["top"]+routed["bottom"]}
        sizes.update(p["dia"] for p in routed["pads"]+routed["vias"])
        dcode_by_w = {width:code for code,width in enumerate(sorted(sizes),10)}
        rects={shape:i for i,shape in enumerate(sorted({(p["width"],p["height"]) for p in routed["pads"] if "width" in p}),10+len(sizes))}
        lines = _gerber_header(comment,[(code,f"C,{width:.6f}") for width,code in dcode_by_w.items()]+
                               [(code,f"R,{w:.6f}X{h:.6f}") for (w,h),code in rects.items()])
        for s in routed["top"] + routed["bottom"]:
            if s["layer"] != layer:
                continue
            d = dcode_by_w[s["w"]]
            lines.append(f"G54D{d}*")
            lines.append(f"G01X{_coord(s['x1'])}Y{_coord(s['y1'])}D02*")
            lines.append(f"G01X{_coord(s['x2'])}Y{_coord(s['y2'])}D01*")
        # 焊盘闪光
        for p in routed["pads"]:
            if p["layer"] != layer:
                continue
            d = rects[p["width"],p["height"]] if "width" in p else dcode_by_w[p["dia"]]
            lines.append(f"G54D{d}*")
            lines.append(f"G01X{_coord(p['x'])}Y{_coord(p['y'])}D03*")
        for v in routed["vias"]:
            lines.append(f"G54D{dcode_by_w[v['dia']]}*")
            lines.append(f"G01X{_coord(v['x'])}Y{_coord(v['y'])}D03*")
        lines.append("M02*")
        (gdir / fname).write_text("\n".join(lines) + "\n", encoding="utf-8")

    drills={v["drill"] for v in routed["vias"]}
    if len(drills)>1:
        raise ValueError("Mixed drill tools not supported")
    drill=["M48","METRIC,TZ",f"T01C{next(iter(drills),.3):.3f}","%","G90","T01"]
    drill.extend(f"X{v['x']:.3f}Y{v['y']:.3f}" for v in routed["vias"])
    (gdir/"Vias.drl").write_text("\n".join(drill+["M30",""]))
    # 丝印 GTO：器件外框 + 位号短划线
    lines = _gerber_header("TopSilkscreenLayer", [(10, "C,0.15")])
    lines.append("G54D10*")
    placements = design.get("_placements") or {}
    for _ref, pl in placements.items():
        x1, y1 = pl["x"] - pl["w"] / 2, pl["y"] - pl["d"] / 2
        x2, y2 = pl["x"] + pl["w"] / 2, pl["y"] + pl["d"] / 2
        for (ax, ay, bx, by) in ((x1, y1, x2, y1), (x2, y1, x2, y2), (x2, y2, x1, y2), (x1, y2, x1, y1)):
            lines.append(f"G01X{_coord(ax)}Y{_coord(ay)}D02*")
            lines.append(f"G01X{_coord(bx)}Y{_coord(by)}D01*")
    lines.append("M02*")
    (gdir / "Gerber_TopSilkscreenLayer.GTO").write_text("\n".join(lines) + "\n", encoding="utf-8")

    return [
        {"role": "outline", "file": "gerber/Gerber_BoardOutlineLayer.GKO"},
        {"role": "top", "file": "gerber/Gerber_TopLayer.GTL"},
        {"role": "bottom", "file": "gerber/Gerber_BottomLayer.GBL"},
        {"role": "silk", "file": "gerber/Gerber_TopSilkscreenLayer.GTO"},
    ]


# ---------------------------------------------------------------------------
# 原理图 / PCB（JLCEDA Pro 源格式）
# ---------------------------------------------------------------------------
def _uuid32(seed: str) -> str:
    return hashlib.md5(seed.encode("utf-8")).hexdigest()[:16]


def _footprint_title(ref,part):
    return "HOLD_"+ref+"_"+part.get("footprint","TP")


def _local_binding(title,uid):
    # Local document identity, never a vendor UUID inferred from a search hit.
    return json.dumps(dict(name=title,uuid=uid,source=""),ensure_ascii=False,separators=(",",":"))


def _doc_head(doc_type: str, seed: str, title: str) -> dict[str, Any]:
    now_ms = int(dt.datetime.now().timestamp() * 1000)
    return {
        "docType": doc_type,
        "client": "pcb-copilot",
        "uuid": _uuid32(seed),
        "updateTime": now_ms,
        "version": str(now_ms),
        "editVersion": "4.1.140",
        "user": {"uuid": "pcb-copilot-agent", "nickname": "PCB Copilot", "username": "pcb-copilot", "avatar": ""},
        "_title": title,
    }


def write_schematic(out_dir: pathlib.Path, design: dict[str, Any]) -> pathlib.Path:
    """生成嘉立创 EDA Pro 真实 `.esch2`（`||` NDJSON 多文档）：

    每个唯一器件一份 DEVICE + SYMBOL 库文档，再一份 SCH_PAGE 原理图页承载
    COMPONENT 实例、WIRE/LINE 网络连线与 TEXT 标注（TEXT 必带 strikeout:false）。
    """
    sdir = out_dir / "sch" / "Schematic1"
    sdir.mkdir(parents=True, exist_ok=True)
    parts = design["parts"]
    board = design["board"]
    lines: list[str] = []
    ticket = 1
    z = 100

    def rec(head: dict[str, Any], body: dict[str, Any]) -> None:
        nonlocal ticket
        h = dict(head)
        h["ticket"] = ticket
        ticket += 1
        title = h.pop("_title", None)
        if title:
            body = dict(body)
            body.setdefault("title", title)
        lines.append(_ndjson(h, body))

    def attr_body(part_id: str, parent_id: str, key: str, value: Any, z: int,
                  x: float | None = None, y: float | None = None) -> dict[str, Any]:
        """ATTR 记录（lceda-pro 校验要求文本类字段全部显式给出，未知用 null）。"""
        return {
            "partId": part_id, "groupId": "", "locked": False, "zIndex": z, "parentId": parent_id,
            "key": key, "value": value,
            "keyVisible": x is not None, "valueVisible": x is not None,
            "x": x, "y": y, "rotation": 0 if x is not None else None, "color": None,
            "fontFamily": None, "fontSize": None, "fontWeight": None, "italic": None,
            "underline": None, "align": None, "fillColor": None,
        }

    # ---- 器件库：DEVICE + SYMBOL ----
    def symbol_id(part):
        # Native PCB netlists use DEVICE defaults. Each instance has its own footprint and designator.
        signature = [part["ref"], part["value"], part["footprint"], part["lcsc"], [p["name"] for p in part["pins"]]]
        return "S" + _uuid32(json.dumps(signature, ensure_ascii=False))

    symbols: dict[str, dict[str, Any]] = {}
    for part in parts:
        sid = symbol_id(part)
        if sid in symbols:
            continue
        n_pins = max(1, len(part["pins"]))
        half_w = 50.0
        half_h = max(20.0, 10.0 * ((n_pins + 1) // 2))
        symbols[sid] = {"part": part, "half_w": half_w, "half_h": half_h}

        rec({"type": "DOCHEAD"}, _doc_head("DEVICE", f"dev-{sid}", part["value"]))
        rec({"type": "META", "id": "META"}, {
            "title": part["value"], "tags": [], "source": "", "images": [],
            "attributes": {
                "LCSC Part Name": part["value"],
                "Supplier Part": part["lcsc"] or "待选型",
                "历史编号（隔离禁购）": part.get("historical_code",""),
                "Supplier": "LCSC",
                "Manufacturer": part.get("maker","未核实"),
                "Manufacturer Part": part.get("mpn",part["value"]),
                "Supplier Footprint": part.get("supplier_footprint",part["footprint"]),
                "JLCPCB Part Class": part.get("part_class","未核实"),
                "Designator": part["ref"],
                "SymbolName": _local_binding(part["value"],_uuid32(f"sym-{sid}")),
                "FootprintName": _local_binding(_footprint_title(part["ref"],part),_uuid32("fp-"+part["ref"])),
                "Symbol": _uuid32(f"sym-{sid}"),
                "Footprint": _uuid32("fp-"+part["ref"]),
                "Add into BOM": "yes", "Convert to PCB": "yes", "Name": "={Value}",
                "Value": part["value"],
                "Type": part["kind"],
                "Description": part["note"] or part["kind"],
                "料号可信度": part["confidence"],
            },
        })

        rec({"type": "DOCHEAD"}, _doc_head("SYMBOL", f"sym-{sid}", part["value"]))
        rec({"type": "META", "id": "META"}, {"title": part["value"], "tags": [], "description": part["note"] or part["value"],
                                             "docType": 2, "source": ""})
        rec({"type": "CANVAS", "id": "CANVAS"}, {"originX": 0, "originY": 0, "yAxisDirection": "up"})
        pid = f"{sid}.1"
        rec({"type": "PART", "id": pid}, {"BBOX": [-half_w, -half_h, half_w, half_h], "title": pid})
        rec({"type": "ATTR", "id": f"{pid}-a0"}, attr_body(pid, "", "Symbol", sid, 1))
        rec({"type": "ATTR", "id": f"{pid}-a1"}, attr_body(pid, "", "Designator", part["ref_hint"] + "?", 2, -half_w, half_h + 3.0))
        rec({"type": "ATTR", "id": f"{pid}-a2"}, attr_body(pid, "", "Value", part["value"], 3, -half_w, -half_h - 6.0))
        rec({"type": "RECT", "id": f"{pid}-r1"}, {
            "partId": pid, "groupId": "", "locked": False, "zIndex": 4,
            "dotX1": -half_w, "dotY1": half_h, "dotX2": half_w, "dotY2": -half_h,
            "radiusX": 0, "radiusY": 0, "rotation": 0, "strokeColor": None, "strokeStyle": None,
            "fillColor": None, "strokeWidth": None, "fillStyle": None, "yAxisDirection": "up",
        })
        n_left = (len(part["pins"]) + 1) // 2
        for i, pin in enumerate(part["pins"]):
            side = -1 if i < n_left else 1
            row = i if i < n_left else i - n_left
            px = side * (half_w + 10.0)
            py = half_h - 10.0 - row * 20.0
            eid = _uuid32(f"{pid}-p{i}")
            rec({"type": "PIN", "id": eid}, {
                "partId": pid, "groupId": "", "locked": False, "zIndex": 5 + i * 4, "display": True,
                "x": px, "y": py, "length": 10, "rotation": 0 if side < 0 else 180,
                "color": None, "pinShape": "NONE", "yAxisDirection": "up",
            })
            name=attr_body(pid,eid,"Pin Name",pin["name"],6+i*4,px-side*13,py)
            name.update(fontSize=4,valueVisible=True,keyVisible=False,align="LEFT_MIDDLE" if side<0 else "RIGHT_MIDDLE")
            rec({"type":"ATTR","id":eid+"-n"},name)
            number=attr_body(pid,eid,"Pin Number",pin.get("number",str(i+1)),7+i*4,px-side*7,py+1)
            number.update(fontSize=4,valueVisible=True,keyVisible=False,align="CENTER_BOTTOM")
            rec({"type":"ATTR","id":eid+"-num"},number)
            rec({"type": "ATTR", "id": f"{eid}-type"}, attr_body(pid, eid, "Pin Type", "Undefined", 8 + i * 4))
        rec({"type": "ELE_PLACEHOLDER", "id": f"{pid}-ph"}, {"dataType": "PIN", "max": max(2, len(part["pins"]))})

    # ---- 原理图页 SCH_PAGE ----
    rec({"type": "DOCHEAD"}, _doc_head("SCH_PAGE", f"page-{board['name']}", board["name"]))
    rec({"type": "META", "id": "META"}, {
        "title": "P1",
        "schematic": _uuid32(f"sch-{board['name']}"), "source": "", "zIndex": 1,
    })
    rec({"type": "CANVAS", "id": "CANVAS"}, {"originX": 0, "originY": 0, "yAxisDirection": "up"})

    # 实例布局：按功能块分列、网格摆放
    cols = 4
    cell_w, cell_h = 280.0, max(x["half_h"] for x in symbols.values()) * 2 + 50
    inst_pos: dict[str, tuple[float, float]] = {}
    for idx, part in enumerate(parts):
        cx = (idx % cols) * cell_w - (cols * cell_w) / 2.0 + 10.0
        cy = -((idx // cols) * cell_h) + 20.0
        inst_pos[part["ref"]] = (round(cx, 2), round(cy, 2))
        sid = symbol_id(part)
        comp_id = _uuid32(f"cmp-{part['ref']}")
        rec({"type": "COMPONENT", "id": comp_id}, {
            "partId": f"{sid}.1", "x": round(cx, 2), "y": round(cy, 2), "rotation": 0, "isMirror": False,
            "attrs": {
                "Footprints": "[]", "Devices": "[]", "DeviceName": part["value"],
                "FootprintName": part["footprint"], "pinClass": {}, "differentialPairClass": {}, "Symbols": "[]",
                "Designator": part["ref"], "Value": part["value"], "Block": part["block"],
            },
            "zIndex": z, "yAxisDirection": "up",
        })
        z += 1
        # 伴随属性（lceda-pro 要求每个 COMPONENT 至少一条 parentId 指向它的 ATTR）
        for key, value in (("Unique ID",comp_id), ("Add into BOM", "yes"), ("Convert to PCB", "yes"),
                           ("Device", _uuid32(f"dev-{sid}")), ("Symbol", _uuid32(f"sym-{sid}")), ("Footprint", part["footprint"]),
                           ("PCB Layer","Default"), ("Name","={Value}"), ("Supplier","LCSC"),
                           ("Supplier Part",part["lcsc"] or "待选型"), ("Supplier Footprint",part.get("supplier_footprint",part["footprint"])), ("JLCPCB Part Class",part.get("part_class","未核实")),
                           ("Manufacturer Part",part.get("mpn",part["value"])), ("Manufacturer",part.get("maker","未核实")), ("Description","概念器件，候选料号待核对"),
                           ("Designator", part["ref"]), ("Value", part["value"])):
            label = attr_body("", comp_id, key, value, z)
            if key in {"Designator","Value"}:
                label.update(x=cx-half_w,y=cy+half_h+(18 if key=="Designator" else 7),
                             align="LEFT_BOTTOM",rotation=0,fontSize=8,valueVisible=True,keyVisible=False)
            rec({"type": "ATTR", "id": f"{comp_id}-{key}"}, label)
            z += 1

    # 网络连线：各引脚引出短线并使用同名网络标签（WIRE 为线组，LINE 为线段）
    pin_page: dict[str, list[tuple[float, float]]] = {}
    for part in parts:
        sid = symbol_id(part)
        half_w = symbols[sid]["half_w"]
        half_h = symbols[sid]["half_h"]
        cx, cy = inst_pos[part["ref"]]
        n_left = (len(part["pins"]) + 1) // 2
        for i, pin in enumerate(part["pins"]):
            side = -1 if i < n_left else 1
            row = i if i < n_left else i - n_left
            py = half_h - 10.0 - row * 20.0
            px = side * (half_w + 10.0)
            if not pin["net"]:
                parent=_uuid32("cmp-"+part["ref"])+"-"+_uuid32(f"{sid}.1-p{i}")
                rec({"type":"ATTR","id":_uuid32("nc-"+parent)},
                    dict(attr_body("",parent,"NO_CONNECT","yes",z),x=cx+px,y=-(cy+py),yAxisDirection="up"))
                z+=1
                continue
            pin_page.setdefault(pin["net"], []).append((round(cx + px, 2), round(cy + py, 2)))

    # Independent short wires, with visible NET attributes at each pin.
    for net, points in sorted(pin_page.items()):
        for i, (x,y) in enumerate(points):
            cx = min((v[0] for v in inst_pos.values()), key=lambda k: abs(x-k))
            end = x + (30 if x > cx else -30)
            wid = _uuid32(f"wire-{net}-{i}")
            rec({"type":"WIRE","id":wid}, {"groupId":"","locked":False,"zIndex":z})
            label = attr_body("",wid,"NET",net,z+1,end,y)
            label.update(keyVisible=False,align="LEFT_BOTTOM" if end>x else "RIGHT_BOTTOM",fontSize=7)
            rec({"type":"ATTR","id":wid+"n"},label)
            rec({"type":"LINE","id":wid+"l"},dict(lineGroup=wid,startX=x,startY=y,endX=end,endY=y,
                strokeColor=None,strokeStyle=None,fillColor=None,strokeWidth=None,fillStyle=None,yAxisDirection="up"))
            z += 2

    # 文字标注（TEXT 必须显式 strikeout:false，否则 lceda-pro format validate 报错）
    texts = [
        (-430.0, cell_h+32, f"{board['name']} · {design['category']['name']} · {design['mode']} HOLD"),
        (-430.0, cell_h+14, f"共 {len(design['nets'])} 个网络 / {len(parts)} 个器件 / {board['layers']} 层板"),
        (-180.0, -float((len(parts) // cols + 1) * cell_h) - 2.0, "由 PCB Copilot 一键开发生成 · 待人工复核后投板"),
    ]
    for i, (tx, ty, val) in enumerate(texts):
        rec({"type": "TEXT", "id": f"t{i}"}, {
            "x": tx, "y": ty, "rotation": 0, "color": "#123451", "fontFamily": None,
            "fontSize": 12, "fontWeight": False, "italic": False, "underline": False,
            "align": "LEFT_TOP", "value": val, "fillColor": None, "zIndex": z,
            "yAxisDirection": "up", "strikeout": False,
        })
        z += 1

    path = sdir / "P1.esch2"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_pcb(out_dir: pathlib.Path, design: dict[str, Any], routed: dict[str, Any]) -> pathlib.Path:
    pdir = out_dir / "pcb"
    pdir.mkdir(parents=True, exist_ok=True)
    board = design["board"]
    lines: list[str] = []
    ticket = 1

    def rec(head: dict[str, Any], body: dict[str, Any]) -> None:
        nonlocal ticket
        head = dict(head)
        head["ticket"] = ticket
        ticket += 1
        lines.append(_ndjson(head, body))

    mm = lambda v: round(float(v) / .0254, 6)
    def record(kind, ident, **data):
        if isinstance(ident, list):
            ident = json.dumps(ident, separators=(",", ":"), ensure_ascii=False)
        rec({"type": kind, "id": ident}, data)

    def document(kind, seed, title, **data):
        rec({"type": "DOCHEAD"}, _doc_head(kind, seed, title))
        record("META", "META", title=title, source="", **data)
        record("CANVAS", "CANVAS", originX=0, originY=0, unit="mm", gridXSize=5, gridYSize=5,
               snapXSize=1, snapYSize=1, gridType="NONE", multiGridType="NONE", highlightValue=.5,
               layerBrightness="NORMAL")
        for idx, typ, color in [(1,"TOP","#ff3744"),(2,"BOTTOM","#387cff"),(3,"TOP_SILK","#ffffaa"),
                                (11,"BOARD_OUTLINE","#ee66aa"),(12,"MULTI","#bb9966")]:
            record("LAYER", ["LAYER",idx], layerId=idx, layerType=typ, layerName=typ, use=True, show=True,
                   locked=False, activeColor=color, inactiveColor=color, activateTransparency=1, inactiveTransparency=.5)

    devices = {}
    kind = None
    sch = out_dir/"sch/Schematic1/P1.esch2"
    if sch.exists():
        for raw in sch.read_text().splitlines():
            head, body = map(json.loads,raw.rstrip("|").split("||",1))
            if head["type"]=="DOCHEAD":
                kind=body["docType"]
            if kind=="DEVICE":
                rec(head,body)
            if kind=="SCH_PAGE" and head["type"]=="ATTR" and body["key"]=="Device":
                devices[body["parentId"]]=body["value"]
    groups = {}
    for pad in routed["pads"]:
        groups.setdefault(pad["ref"], []).append(pad)
    parts = {p["ref"]: p for p in design["parts"]}
    base = dict(groupId=0, locked=False, zIndex=-1)
    # Board-only test pads have no supplier, assembly cost or schematic device.
    for ref in sorted(groups.keys() - parts.keys()):
        if not ref.startswith("TP"):
            raise ValueError(f"Missing schematic part: {ref}")
        seed = "test-pad-"+ref
        devices[_uuid32("cmp-"+ref)] = _uuid32(seed)
        rec({"type":"DOCHEAD"}, _doc_head("DEVICE",seed,ref))
        record("META","META",title=ref,tags=[],source="",images=[],
               attributes={"Designator":ref,"Value":"TP","Add into BOM":"no","Footprint":_uuid32("fp-"+ref)})
    footprint_start = len(lines)
    for ref,pads in groups.items():
        part = parts.get(ref, {})
        center = design["_placements"].get(ref, pads[0])
        fp_title=_footprint_title(ref,part)
        document("FOOTPRINT", "fp-"+ref, fp_title, tags=[], description="概念焊盘，需替换实物封装", docType=4)
        for ident,key,val in [("e15","Footprint",fp_title),("e16","Designator",ref),("e17","Value",part.get("value","TP"))]:
            record("ATTR",ident,partitionId="",groupID=0,parentId="",layerId=3,x=0,y=0,key=key,value=val,
                   keyVisible=False,valueVisible=key=="Designator",fontFamily="default",fontSize=28,strokeWidth=4,
                   bold=0,italic=0,origin="CENTER",angle=0,reverse=False,expansion=0,mirror=False,locked=False,zIndex=-1,specialColor=None)
        for n,pad in enumerate(pads,1):
            dia = mm(pad["dia"])
            shape=(dict(padType="RECT",radius=0,width=mm(pad["width"]),height=mm(pad["height"])) if "width" in pad
                   else dict(padType="ELLIPSE",width=dia,height=dia))
            record("PAD", "p"+str(n), **base, netName="", layerId=1, num=pad.get("number",str(n)),
                   centerX=mm(pad["x"]-center["x"]), centerY=mm(pad["y"]-center["y"]),
                   padAngle=0, hole=None, defaultPad=shape,
                   specialPad=[], padOffsetX=0,padOffsetY=0,relativeAngle=0,plated=True,padType="NORMAL",
                   topSolderExpansion=None,bottomSolderExpansion=None,topPasteExpansion=None,bottomPasteExpansion=None,
                   connectMode=None,spokeSpace=None,spokeWidth=None,spokeAngle=None,padLen=0)
    library = lines[footprint_start:]
    document("PCB", "board-"+board["name"], "PCB1", parent="",board=_uuid32(board["name"]),zIndex=None)
    for net in sorted({p["net"] for p in routed["pads"] if p["net"]}):
        record("NET", ["NET",net], netType=None,specialColor=None,retLine=True,differentialName=None,
               isPositiveNet=False,equalLengthGroupName=None)
    base["partitionId"] = ""
    w,h = mm(board["length_mm"]),mm(board["width_mm"])
    r=mm(2)
    record("POLY", "outline", **base, netName="",layerId=11,width=mm(.2),
           path=[r,0,"L",w-r,0,"ARC",90,w,r,"L",w,h-r,"ARC",90,w-r,h,"L",r,h,
                 "ARC",90,0,h-r,"L",0,r,"ARC",90,r,0],specialColor=None,polyType="NORMAL")
    for channel,(ref,pads) in enumerate(groups.items(),1):
        c = _uuid32("cmp-"+ref)
        center = design["_placements"].get(ref,pads[0])
        record("COMPONENT",c,**base,layerId=1,x=mm(center["x"]),y=mm(center["y"]),angle=0,
               attrs={"Unique ID":c,"Name":"={Value}","Reuse Block":"","Group ID":"",
                      "Channel ID":f"$1I{channel}" if ref in parts else "",
                      "DeviceName":json.dumps(dict(name=parts.get(ref,{}).get("value","TP"),source="",uuid=devices[c]),
                                              ensure_ascii=False,separators=(",",":"))},specialColor=None,pinSwap=False,pinSwapInfo={},footprintPrimitives=[])
        for ident,key,val in [("e15","Footprint",_uuid32("fp-"+ref)),("e16","Designator",ref),("e17","Value",parts.get(ref,{}).get("value","TP")),("e0","Device",devices[c])]:
            show = key=="Designator"
            record("ATTR",c+ident,partitionId="",groupID=0,parentId=c,layerId=3,x=mm(center["x"]) if show else None,
                   y=mm(center["y"]) if show else None,key=key,value=val,keyVisible=False,valueVisible=show,
                   fontFamily="default",fontSize=28,strokeWidth=4,bold=0,italic=0,origin="CENTER",angle=0,
                   reverse=False,expansion=0,mirror=False,locked=False,zIndex=-1,specialColor=None)
        for n,pad in enumerate(pads,1):
            record("PAD_NET",["PAD_NET",c,pad.get("number",str(n)),"p"+str(n)],partitionId="",padNet=pad["net"],padLen=None,
                   propagationDelay=None,attrsMap={})
    for i,s in enumerate(routed["top"]+routed["bottom"]):
        record("LINE","l"+str(i),**base,netName=s["net"],layerId=s["layer"],startX=mm(s["x1"]),startY=mm(s["y1"]),
               endX=mm(s["x2"]),endY=mm(s["y2"]),width=mm(s["w"]))
    for i,v in enumerate(routed["vias"]):
        record("VIA","v"+str(i),**base,netName=v["net"],ruleName="",centerX=mm(v["x"]),centerY=mm(v["y"]),
               holeDiameter=mm(v["drill"]),viaDiameter=mm(v["dia"]),viaType="NORMAL",topSolderExpansion=None,
               bottomSolderExpansion=None,lockedByUser=False,unusedInnerLayers=[],propagationDelay=0)
    # Directory project identity must match DOCHEAD UUIDs and board relationships.
    name = board["name"]
    sheet = _uuid32("page-"+name)
    schematic = _uuid32("sch-"+name)
    pcb = _uuid32("board-"+name)
    group = _uuid32(name)
    profile = {
        "boards": {group: dict(uuid=group,title="Board1",zIndex=1)},
        "schematics": {schematic: dict(uuid=schematic,name="Schematic1",board=group,source="")},
        "sheets": {sheet: dict(uuid=sheet,title="P1",schematic_uuid=schematic,zIndex=1,source="")},
        "pcbs": {pcb: dict(uuid=pcb,title="PCB1",board=group,parent_uuid="",source="")},
        "panels": {}, "blockSymbols": {}, "simSchematics": {}, "simulations": {},
    }
    project = dict(name=name,format="folder",profile=profile,default_sheet=sheet,
                   config=dict(defaultSheet=sheet,settings={}),boards=[],ticket=1,g_ticket=1)
    (out_dir/"Project.eprj3").write_text(json.dumps(project,ensure_ascii=False,indent=2),encoding="utf-8")
    # Without the SCH document, folder recovery clears the board binding.
    config = [_ndjson({"type":"DOCHEAD","ticket":1},_doc_head("SCH","sch-"+name,"Schematic1")),
              _ndjson({"type":"META","ticket":2,"id":"META"},
                      dict(title="Schematic1",source="",board=group,zIndex=None))]
    (out_dir/"sch/Schematic1/Schematic1.ecfg").write_text("\n".join(config)+"\n",encoding="utf-8")
    path = pdir / "PCB1.epcb2"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    sch = out_dir/"sch/Schematic1/P1.esch2"
    if sch.exists():
        # Bind by instance; the same footprint document is stored in both sources.
        original = sch.read_text().splitlines()
        refs = {_uuid32("cmp-"+ref):ref for ref in groups}
        updated = []
        for raw in original:
            h,b = map(json.loads,raw.rstrip("|").split("||",1))
            if h["type"]=="ATTR" and b.get("key")=="Footprint" and b.get("parentId") in refs:
                b["value"] = _uuid32("fp-"+refs[b["parentId"]])
            updated.append(_ndjson(h,b))
        sch.write_text("\n".join(library+updated)+"\n")
    return path


# ---------------------------------------------------------------------------
# BOM / CPL / 3D / 生产资料
# ---------------------------------------------------------------------------
def write_bom(out_dir: pathlib.Path, design: dict[str, Any]) -> dict[str, Any]:
    bdir = out_dir / "bom"
    bdir.mkdir(parents=True, exist_ok=True)
    groups: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for p in design["parts"]:
        key = (p["value"], p["footprint"], p["lcsc"],p.get("mpn",""))
        g = groups.setdefault(key, {"refs": [], "qty": 0, "price": p["price"], "lcsc": p["lcsc"],
                                    "mpn":p.get("mpn",""),"maker":p.get("maker",""),"confidence": p["confidence"], "note": p["note"], "kind": p["kind"]})
        g["refs"].append(p["ref"])
        g["qty"] += 1
    rows = []
    total = 0.0
    for (value, fp, _code, _mpn), g in sorted(groups.items(), key=lambda kv: kv[1]["refs"][0]):
        sub = float((Decimal(str(g["price"])) * g["qty"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
        total += sub
        rows.append({
            "Designator": ",".join(g["refs"]),
            "Value": value,
            "Footprint": fp,
            "Qty": g["qty"],
            "UnitPrice_CNY": g["price"],
            "SubTotal_CNY": sub,
            "Manufacturer":g["maker"],"Manufacturer Part":g["mpn"],
            "LCSC_候选": g["lcsc"],
            "料号可信度": "仅型号候选·禁购" if g["lcsc"] else "未核实·禁购",
            "Note": (design["mode"]+" · HOLD 禁购 · " if "mode" in design else "")+(g["note"] or g["kind"]),
        })
    fields = ("Designator", "Value", "Footprint", "Qty", "UnitPrice_CNY",
              "SubTotal_CNY", "Manufacturer","Manufacturer Part","LCSC_候选", "料号可信度", "Note")
    with (bdir / "BOM.csv").open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    cost = {
        "currency": "CNY",
        "line_count": len(rows),
        "component_count": sum(r["Qty"] for r in rows),
        "total_estimate": round(total, 2),
        "smt_fee_estimate": round(8.0 + 0.12 * sum(r["Qty"] for r in rows), 2),
        "pcb_fee_estimate": round(12.0 * max(1, int(design["board"]["layers"]) // 2), 2),
        "note": "单价为估算值（¥），LCSC 料号为候选，投板前须以立创商城实时库存与价格复核",
        "rows": rows,
    }
    cost["unit_assembly_estimate"] = round(cost["total_estimate"] + cost["smt_fee_estimate"] + cost["pcb_fee_estimate"], 2)
    (bdir / "cost.json").write_text(json.dumps(cost, ensure_ascii=False, indent=2), encoding="utf-8")
    return cost


def write_cpl(out_dir: pathlib.Path, design: dict[str, Any], placements: dict[str, dict[str, float]]) -> pathlib.Path:
    cdir = out_dir / "cpl"
    cdir.mkdir(parents=True, exist_ok=True)
    path = cdir/"PickAndPlace.csv"
    with path.open("w",newline="",encoding="utf-8") as f:
        writer=csv.writer(f)
        writer.writerow(["Designator","Footprint","Mid X","Mid Y","Rotation","Layer"])
        for p in design["parts"]:
            pl=placements[p["ref"]]
            writer.writerow([p["ref"],p["footprint"],pl["x"],pl["y"],int(pl["rot"]),"Top"])
    return path


def check_boxes(components):
    """Measure distances and strict positive-volume intersections between envelopes."""
    from itertools import combinations
    overlaps, distances = [], []
    for (a,x),(b,y) in combinations(components.items(),2):
        overlap=[min(x[k+3],y[k+3])-max(x[k],y[k]) for k in range(3)]
        distances.append(math.sqrt(sum(min(0,v)**2 for v in overlap)))
        if all(v>1e-8 for v in overlap):
            overlaps.append(dict(pair=[a,b],volume_mm3=round(math.prod(overlap),6)))
    return overlaps,dict(method="AABB",pairs=len(distances),
                         min_component_gap_mm=round(min(distances),4) if distances else None,
                         passed=not overlaps if distances else None)


def write_production(out_dir: pathlib.Path, design: dict[str, Any], cost: dict[str, Any]) -> dict[str, Any]:
    pdir = out_dir / "production"
    pdir.mkdir(parents=True, exist_ok=True)
    board = design["board"]
    rules = design["rules"]
    readme = f"""# {board['name']} 评审资料包（PCB Copilot 一键生成）

## 一、板参数
| 项目 | 数值 |
|---|---|
| 板框 | {board['length_mm']} × {board['width_mm']} mm（圆角 R2） |
| 层数 | {board['layers']} 层 |
| 板厚 | {board['thickness_mm']} mm |
| 铜厚 | {rules['copper_weight_oz']} oz |
| 最小线宽 / 线距 | {rules['min_trace_width_mm']} / {rules['min_clearance_mm']} mm |
| 规划功率线宽（实际线宽与温升待核） | ≥ {rules['power_trace_width_mm']} mm（{rules['thermal']['max_current_a']} A，温升约 {rules['thermal']['estimated_temp_rise_c']} ℃） |
| 规划最小过孔 | {rules['min_via_diameter_mm']} mm（钻孔 {rules['min_via_drill_mm']} mm） |
| 阻抗控制 | {'差分 90Ω / 单端 50Ω' if rules['impedance']['required'] else '未要求'} |
| 温度等级 | {design['params'].get('temp_grade')} |

## 二、叠层
| 层 | 角色 | 铜厚 |
|---|---|---|
""" + "\n".join(f"| {s['layer']} | {s['role']} | {s['cu_oz']} oz |" for s in rules["stackup"]) + f"""

## 三、文件清单
- `../gerber/`：RS-274X 光绘（GKO 板框 / GTL 顶层 / GBL 底层 / GTO 丝印）
- `../bom/BOM.csv`：物料清单（含 LCSC 候选料号与估算单价）
- `../cpl/PickAndPlace.csv`：贴片坐标（Top 面，单位 mm）
- `../sch/Schematic1/P1.esch2`、`../pcb/PCB1.epcb2`：嘉立创 EDA Pro 源文件
- `SHA256SUMS`：全包完整性校验

## 四、投板前必读（HOLD）
1. 本包由「一键开发」自动生成，**属于数字样机**，未做实物验证；
2. BOM 中 LCSC 料号为候选，请以立创商城**实时库存/封装**逐项复核后再下单；
3. 大电流/功率器件请按实际工况复核温升与铜厚：{rules['thermal']['rule']}；
4. 仅供复核，概念封装及内层均未放行，禁止投产。
"""
    (pdir / "REVIEW.md").write_text(readme, encoding="utf-8")

    manifest_lines = []
    for fp in sorted(out_dir.rglob("*")):
        if fp.is_file() and fp.name != "SHA256SUMS" and fp.suffix not in (".zip",".tmp"):
            manifest_lines.append(f"{_sha256_file(fp)}  {fp.relative_to(out_dir)}")
    (pdir / "SHA256SUMS").write_text("\n".join(manifest_lines) + "\n", encoding="utf-8")
    return {"files": len(manifest_lines), "dir": str(pdir)}


# ---------------------------------------------------------------------------
# 主入口
# ---------------------------------------------------------------------------
class ProjectBuilder:
    """一键开发构建器：把生成过程拆成可被工作流节点调度的真实阶段。

    每个阶段都产出文件或可复核的度量，节点卡片上显示的数字全部来自这里的真实读数。
    """

    def __init__(self, category_id: str, params: dict[str, Any] | None = None, wish: str = "",
                 out_root: str | pathlib.Path | None = None) -> None:
        self.category_id = category_id
        self.wish = wish
        self.design = build_design(category_id, params)
        board = self.design["board"]
        self.slug = re.sub(r"[^\w.-]", "_", board["name"]).strip(".")[:80] or "Board"
        self.design["wish"] = wish
        self.requested = dict(board)
        default_root = os.environ.get("PCB_COPILOT_HOME") or str(pathlib.Path.home() / ".pcb-copilot")
        root = pathlib.Path(out_root or (pathlib.Path(default_root) / "projects"))
        self.out_dir = (root / self.slug).resolve()
        if not self.out_dir.is_relative_to(root.resolve()):
            raise ValueError("工程路径越界")
        self.out_dir.mkdir(parents=True, exist_ok=False)
        self.placements: dict[str, dict[str, float]] = {}
        self.routed: dict[str, Any] = {}
        self.cost: dict[str, Any] = {}
        self.audit: dict[str, Any] = {}
        self.erc: dict[str, Any] = {}
        self.gerbers: list[dict[str, Any]] = []
        self.artifacts: list[dict[str, Any]] = []
        self.summary: dict[str, Any] = {}
        self.envelope_ok=None

    # ---- 阶段（工作流节点处理器） ----
    def stage_requirements(self) -> dict[str, Any]:
        design = self.design
        (self.out_dir / "spec").mkdir(exist_ok=True)
        requirements = {
            "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
            "category": design["category"],
            "wish": self.wish,
            "params": design["params"],
            "board": design["board"],
            "metrics": {
                "components": len(design["parts"]),
                "nets": len(design["nets"]),
                "layers": design["board"]["layers"],
                "interfaces": design["params"].get("interfaces"),
                "temp_grade": design["params"].get("temp_grade"),
            },
        }
        self._write_json("spec/requirements.json", requirements)
        return {"summary": f"冻结指标：{design['board']['length_mm']}×{design['board']['width_mm']} mm / "
                           f"{design['board']['layers']} 层 / {len(design['parts'])} 器件 / {len(design['nets'])} 网络",
                "metrics": requirements["metrics"]}

    def stage_architecture(self) -> dict[str, Any]:
        design = self.design
        block_parts: dict[str, list[str]] = {}
        for p in design["parts"]:
            block_parts.setdefault(p["block"], []).append(p["ref"])
        cross: dict[str, list[str]] = {}
        for net, nodes in sorted(design["nets"].items()):
            blocks = sorted({next((p["block"] for p in design["parts"] if p["ref"] == nd.split(".")[0]), "?") for nd in nodes})
            if len(blocks) > 1:
                cross[net] = blocks
        architecture = {
            "board": design["board"],
            "blocks": [{**b, "parts": block_parts.get(b["id"], [])} for b in design["blocks"]],
            "cross_block_nets": cross,
            "rules": design["rules"],
        }
        self._write_json("arch/architecture.json", architecture)
        power_nets = sorted(n for n in design["nets"] if n in POWER_NETS or n in PLANE_NETS)
        caps = sum(1 for p in design["parts"] if p["kind"] == "passive" and p["lib_key"].startswith("CAP"))
        return {"summary": f"{len(design['blocks'])} 个功能框 / {len(cross)} 条跨块网络 / "
                           f"电源网络 {len(power_nets)} 条 / 去耦电容 {caps} 颗",
                "metrics": {"blocks": len(design["blocks"]), "cross_block_nets": len(cross),
                            "power_nets": power_nets, "decoupling_caps": caps}}

    def stage_schematic(self) -> dict[str, Any]:
        sch_path = write_schematic(self.out_dir, self.design)
        s = parse_sch_stats(sch_path)
        return {"summary": f".esch2 真格式生成：{s['records']} 条记录 / {s['components']} 实例 / "
                           f"{s['wires']} 组连线（TEXT 均带 strikeout:false）",
                "metrics": s, "artifacts": [{"name": "原理图 .esch2", "path": "sch/Schematic1/P1.esch2", "kind": "sch"}]}

    def stage_erc(self) -> dict[str, Any]:
        self.erc = erc_check(self.design)
        self._write_json("verification/erc_report.json", self.erc)
        self._write_json("verification/pin_map.json",dict(mode=self.design["mode"],release=False,
            parts=[{k:p.get(k,"") for k in ("ref","value","lib_key","lcsc","maker","mpn","historical_code","footprint","pins")}
                   for p in self.design["parts"]]))
        errs, warns = len(self.erc["errors"]), len(self.erc["warnings"])
        return {"summary": f"ERC：{self.erc['checked_nets']} 网络 / {self.erc['checked_parts']} 器件 → "
                           f"{errs} 错误 / {warns} 告警",
                "metrics": {"errors": errs, "warnings": warns, "pass": self.erc["pass"]},
                "artifacts": [{"name": "ERC 报告", "path": "verification/erc_report.json", "kind": "verify"}]}

    def stage_place(self) -> dict[str, Any]:
        self.placements = _place_parts(self.design)
        self.design["_placements"] = self.placements
        blocks: dict[str, int] = {}
        for pl in self.placements.values():
            blocks[pl["block"]] = blocks.get(pl["block"], 0) + 1
        b = self.design["board"]
        return {"summary": f"布局完成：{len(self.placements)} 器件 / {len(blocks)} 分区，板框 "
                           f"{b['length_mm']}×{b['width_mm']} mm"
                           + (f"（自动扩展 {b['auto_grown_mm']} mm）" if b.get("auto_grown_mm") else ""),
                "metrics": {"placements": len(self.placements), "blocks": blocks,
                            "board": {k: b[k] for k in ("length_mm", "width_mm", "layers")}}}

    def stage_route(self) -> dict[str, Any]:
        design = self.design
        placements = self.placements or _place_parts(design)
        routed = _route(design, placements)
        for _ in range(3):
            if not routed["unrouted"] or design["mode"]=="pin-review":
                break
            design["board"]["width_mm"] = float(design["board"]["width_mm"]) + 12.0
            design["board"]["auto_grown_mm"] = float(design["board"].get("auto_grown_mm", 0.0)) + 12.0
            placements = _place_parts(design)
            routed = _route(design, placements)
        self.placements, self.routed = placements, routed
        design["_placements"] = placements
        self.audit = cam_audit(design, routed, design["board"]["name"])
        (self.out_dir / "verification").mkdir(exist_ok=True)
        self._write_json("verification/cam_audit.json", self.audit)
        gaps = {k: v["min_spacing_mm"] for k, v in self.audit["inter_island_spacing"].items()}
        return {"summary": f"输出 {len(routed['top']) + len(routed['bottom'])} 段走线 / {len(routed['vias'])} 过孔；"
                           f"开路 {len(self.audit['opens'])} / 短路 {len(self.audit['shorts'])} / "
                           f"最小间距 {self.audit['min_gap_mm']} mm",
                "metrics": {"segments": len(routed["top"]) + len(routed["bottom"]), "vias": len(routed["vias"]),
                            "unrouted": len(routed["unrouted"]), "gaps": gaps, "min_gap_mm": self.audit["min_gap_mm"]},
                "artifacts": [{"name": "CAM 实铜审计", "path": "verification/cam_audit.json", "kind": "verify"}]}

    def stage_export(self) -> dict[str, Any]:
        design, routed = self.design, self.routed
        if not routed:
            self.placements = self.placements or _place_parts(design)
            self.routed = routed = _route(design, self.placements)
        write_pcb(self.out_dir, design, routed)
        self.gerbers = write_gerbers(self.out_dir, design, routed)
        self.cost = write_bom(self.out_dir, design)
        write_cpl(self.out_dir, design, self.placements)
        return {"summary": f"导出 {len(self.gerbers)} 层 Gerber / BOM {self.cost['line_count']} 行 "
                           f"¥{self.cost['total_estimate']} / CPL {len(design['parts'])} 行",
                "metrics": {"gerbers": [g["role"] for g in self.gerbers], "bom_lines": self.cost["line_count"],
                            "bom_total": self.cost["total_estimate"], "cpl_rows": len(design["parts"])},
                "artifacts": [{"name": f"Gerber {g['role']}", "path": g["file"], "kind": "gerber"} for g in self.gerbers] + [
                    {"name": "BOM 物料清单", "path": "bom/BOM.csv", "kind": "bom"},
                    {"name": "成本估算", "path": "bom/cost.json", "kind": "bom"},
                    {"name": "贴片坐标", "path": "cpl/PickAndPlace.csv", "kind": "cpl"},
                    {"name": "PCB .epcb2", "path": "pcb/PCB1.epcb2", "kind": "pcb"}]}

    def stage_3d(self) -> dict[str, Any]:
        scene = write_scene_files(self.out_dir, self.design, self.placements)
        self.envelope_ok=scene["clearance"]["passed"]
        return {"summary": f"3D 装配：{scene['components']} 个器件包络 / {scene['ports']} 个连接器外伸，实物干涉待验证",
                "metrics": scene,
                "artifacts": [{"name": "3D 装配包络", "path": "verification/assembly_collision.json", "kind": "verify"},
                              {"name": "接口包络", "path": "verification/ports.json", "kind": "verify"}]}

    def stage_production(self) -> dict[str, Any]:
        design = self.design
        if not self.cost:
            self.cost = write_bom(self.out_dir, design)
        write_report(self.out_dir, design, self.cost, self.audit or cam_audit(design, self.routed or _route(design, self.placements), design["board"]["name"]),
                              self.erc or erc_check(design), self.routed or {})
        production = write_production(self.out_dir, design, self.cost)
        return {"summary": f"评审资料包 {production['files']} 个文件 + SHA256SUMS，报告已归档",
                "metrics": {"files": production["files"], "report": "report/REPORT.md"},
                "artifacts": [{"name": "评审资料包", "path": "production/REVIEW.md", "kind": "production"},
                              {"name": "SHA256SUMS", "path": "production/SHA256SUMS", "kind": "production"},
                              {"name": "开发报告", "path": "report/REPORT.md", "kind": "report"}]}

    def stage_gate(self) -> dict[str, Any]:
        design = self.design
        audit = self.audit or {}
        erc = self.erc or {}
        cost = self.cost or {}
        gates = {
            "erc_pass": erc.get("pass") is True,
            "envelope_no_overlap": self.envelope_ok is True,
            "routing_complete": (self.routed or {}).get("unrouted")==[],
            "cam_opens_zero": audit.get("opens")=={},
            "cam_shorts_zero": audit.get("shorts")=={},
            "cam_pad_coverage": audit.get("missing_pads")==[] and all(t["passed"] is True for t in audit["top_test_pads"]),
            "cam_gap_pass": bool(audit.get("inter_island_spacing")) and all(v["min_spacing_mm"] >= audit.get("threshold_mm", 0.12)
                                for v in (audit.get("inter_island_spacing") or {}).values()),
            "bom_cost_ok": float(cost.get("total_estimate") or 0) > 0,
        }
        verdict = "HOLD"
        self.summary = {
            "board": design["board"],
            "category": design["category"],
            "counts": {
                "components": len(design["parts"]),
                "nets": len(design["nets"]),
                "vias": len((self.routed or {}).get("vias", [])),
                "trace_segments": len((self.routed or {}).get("top", [])) + len((self.routed or {}).get("bottom", [])),
                "gerber_layers": len(self.gerbers),
                "unrouted_links": len((self.routed or {}).get("unrouted", [])),
            },
            "cost": {"total_estimate": cost.get("total_estimate"), "unit_assembly_estimate": cost.get("unit_assembly_estimate"),
                     "line_count": cost.get("line_count")},
            "gates": gates,
            "verdict": verdict,
            "min_gap_mm": audit.get("min_gap_mm"),
            "hold_state": "HOLD_DIGITAL_VERIFIED_PENDING_PHYSICAL",
        }
        checks = [studio.validate(self.out_dir/path) for path in ("sch/Schematic1/P1.esch2","pcb/PCB1.epcb2")]
        warnings = ["参数化概念焊盘，须替换并核对实物封装。", "3D 为器件包络，未做实体求交或实物测试。",
                    "ERC 与 CAM 为生成器内部计算，未执行编辑器原生 DRC、实板检测或生产放行。"]
        self.summary["mode"]=design["mode"]
        if design["mode"]=="pin-review":
            warnings[0]="脚号评审 · RP2350B 80 脚及裸焊盘。部分外围为参考焊盘，USB 壳脚缺槽，未核实电源布局、载流与阻抗，严禁采购投产或上电。"
            warnings.append("所有布线为 0.15 mm，含电源。0.30 mm 孔和 0.54356 mm (21.4 mil) 过孔外径须复核工艺。")
        else:
            warnings.append("概念模式仅建模部分逻辑引脚，严禁采购、投产或上电。")
        warnings.append("未输出阻焊、钢网、机械安装孔和完整内层，钻孔仅含过孔。")
        if design["mode"]=="pin-review":
            warnings.append("USB 供电协商、保险丝降额、稳压器散热和储能尚未验证。脚号模型不能证明电流能力。")
        if any(self.requested[k]!=design["board"][k] for k in ("length_mm","width_mm")):
            warnings.append("布板尺寸已自动扩大，请复核结构约束。")
        if design["board"]["layers"]!=2:
            warnings.append("仅输出双面信号布线，内层叠层为规划，未生成内层铜。")
        if self.erc.get("warnings"):
            warnings.append(f'内部 ERC {len(self.erc["warnings"])} 条警告，详见 verification/erc_report.json。')
        if not all(c["passed"] for c in checks):
            warnings.append("原生文件格式检查缺失或未通过。")
        verdict = "HOLD"
        from . import readback
        measured = readback.verify(self.out_dir)
        self.summary.update(readback=measured,verdict=verdict,hold_state="HOLD",requested=self.requested,
                            native_format=checks,limitations=warnings,source="generated")
        self._write_json("report/summary.json", self.summary)
        report = self.out_dir/"report/REPORT.md"
        with report.open("a") as f:
            f.write("\n## 生成边界 · HOLD\n"+"\n".join("- "+w for w in warnings)+"\n")
            for check in checks:
                f.write(f"- {check['file']} · lceda-pro format validate · {check['summary'] or '未验证'}\n")
        write_production(self.out_dir,design,cost)
        studio.package(self.out_dir)
        readback.verify_zip(self.out_dir/"review-HOLD.zip")
        self.artifacts = collect_artifacts(self.out_dir)
        passed = sum(1 for v in gates.values() if v)
        return {"summary": f"门禁 {passed}/{len(gates)} 通过 · 判定 {verdict}（仅内部检查，禁止投产）",
                "metrics": {"gates": gates, "verdict": verdict}, "gates": gates}

    # ---- 工具 ----
    def _write_json(self, rel: str, data: Any) -> pathlib.Path:
        path = self.out_dir / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    def result(self) -> dict[str, Any]:
        design = self.design
        audit = self.audit or {}
        summary = self.summary or {}
        return {
            "ok": True,
            "project_dir": str(self.out_dir),
            "board": design["board"],
            "category": design["category"],
            "parts_count": len(design["parts"]),
            "nets_count": len(design["nets"]),
            "vias_count": len((self.routed or {}).get("vias", [])),
            "unrouted": (self.routed or {}).get("unrouted", []),
            "cost": (self.cost or {}).get("unit_assembly_estimate", 0),
            "bom_lines": (self.cost or {}).get("line_count", 0),
            "gates": summary.get("gates", {}),
            "verdict": summary.get("verdict", "HOLD_NEEDS_REVIEW"),
            "min_gap_mm": audit.get("min_gap_mm"),
            "sch_file": str(self.out_dir / "sch" / "Schematic1" / "P1.esch2"),
            "pcb_file": str(self.out_dir / "pcb" / "PCB1.epcb2"),
            "cpl_file": str(self.out_dir / "cpl" / "PickAndPlace.csv"),
            "production_files": production_file_count(self.out_dir),
            "artifacts": self.artifacts or collect_artifacts(self.out_dir),
            "summary": summary,
        }


def parse_sch_stats(path: pathlib.Path) -> dict[str, Any]:
    """读回生成的 .esch2，给出真实记录统计（供节点卡片显示）。"""
    counts: dict[str, int] = {}
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line:
            continue
        if "||" not in line:
            raise ValueError("原理图记录缺分隔符")
        head = json.loads(line.split("||", 1)[0])
        counts[head.get("type", "?")] = counts.get(head.get("type", "?"), 0) + 1
    return {"records": sum(counts.values()), "components": counts.get("COMPONENT", 0),
            "wires": counts.get("WIRE", 0), "lines": counts.get("LINE", 0),
            "texts": counts.get("TEXT", 0), "symbols": counts.get("PART", 0), "by_type": counts}


def write_scene_files(out_dir: pathlib.Path, design: dict[str, Any],
                      placements: dict[str, dict[str, float]]) -> dict[str, Any]:
    """写出 3D 装配包络与接口包络（供 3D 视图与装配校验使用）。"""
    vdir = out_dir / "verification"
    vdir.mkdir(parents=True, exist_ok=True)
    board = design["board"]
    ports = {"board": board["name"], "ports": {}}
    for p in design["parts"]:
        pl = placements[p["ref"]]
        bounds = [round(pl["x"] - pl["w"] / 2, 3), round(pl["y"] - pl["d"] / 2, 3), 1.6,
                  round(pl["x"] + pl["w"] / 2, 3), round(pl["y"] + pl["d"] / 2, 3), round(1.6+p["height"], 3)]
        if p["kind"] == "conn":
            ports["ports"][p["ref"]] = {"part": p["value"],
                                        "net": ",".join(sorted({pin["net"] for pin in p["pins"]})),
                                        "block": p["block"], "bounds": bounds}
    (vdir / "ports.json").write_text(json.dumps(ports, ensure_ascii=False, indent=2), encoding="utf-8")

    components = {}
    for p in design["parts"]:
        pl = placements[p["ref"]]
        components[p["ref"]] = [round(pl["x"] - pl["w"] / 2, 3), round(pl["y"] - pl["d"] / 2, 3), 1.6,
                                round(pl["x"] + pl["w"] / 2, 3), round(pl["y"] + pl["d"] / 2, 3), round(1.6+p["height"], 3)]
    overlaps,clearance = check_boxes(components)
    collision = {
        "board": board["name"],
        "bbox_mm": {"Main": [0.0, 0.0, 0.0, float(board["length_mm"]), float(board["width_mm"]), 1.6]},
        "absolute_board_z_mm": [0.0],
        "components": components,
        "groups": ["Main"],
        "intersections": overlaps,
        "boolean_cross_group_tests": 0,
        "clearance_check": clearance,
    }
    studio.mesh(vdir/"assembly.obj",collision)
    (vdir / "assembly_collision.json").write_text(json.dumps(collision, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"components": len(components), "ports": len(ports["ports"]), "intersections":len(overlaps),"clearance":clearance}


def write_report(out_dir: pathlib.Path, design: dict[str, Any], cost: dict[str, Any], audit: dict[str, Any],
                 erc: dict[str, Any], routed: dict[str, Any]) -> pathlib.Path:
    board = design["board"]
    (out_dir / "report").mkdir(exist_ok=True)
    gates = {
        "erc_pass": erc["pass"],
        "routing_complete": routed.get("unrouted") == [],
        "cam_opens_zero": audit.get("opens") == {},
        "cam_shorts_zero": audit.get("shorts") == {},
        "cam_gap_pass": bool(audit.get("inter_island_spacing")) and all(v["min_spacing_mm"] >= audit.get("threshold_mm", 0.12)
                            for v in (audit.get("inter_island_spacing") or {}).values()),
        "bom_cost_ok": cost["total_estimate"] > 0,
    }
    verdict = "HOLD"
    report_md = f"""# {board['name']} 一键开发报告

> 品类：{design['category']['name']}（{design['category']['tagline']}）
> 生成时间：{dt.datetime.now().isoformat(timespec='seconds')} · 判定：**{verdict}**

## 1. 需求
{design.get("wish") or self_wish_placeholder(design)}

## 2. 方案
- 主控/核心：{next((p['value'] for p in design['parts'] if p['kind'] == 'mcu'), '—（无主控品类）')}
- 板框 {board['length_mm']} × {board['width_mm']} mm，{board['layers']} 层，铜厚 {design['rules']['copper_weight_oz']} oz
- 器件 {len(design['parts'])} 只 / 网络 {len(design['nets'])} 条 / 过孔 {len(routed.get('vias', []))} 个

## 3. 校验门禁
| 门禁 | 结果 |
|---|---|
| 内部 ERC 电气规则 | {'✅ 通过' if gates['erc_pass'] else '❌ ' + str(len(erc['errors'])) + ' 个错误'} |
| 布线完整性 | {'✅ 全部布通' if gates['routing_complete'] else '❌ ' + str(len(routed.get('unrouted', []))) + ' 条待人工'} |
| CAM 开路 | {'✅ 0' if gates['cam_opens_zero'] else '❌ ' + str(len(audit.get('opens', {})))} |
| CAM 短路 | {'✅ 0' if gates['cam_shorts_zero'] else '❌ ' + str(len(audit.get('shorts', {})))} |
| 层内最小间距 ≥ {audit.get('threshold_mm', 0.12)} mm | {'✅ 计算 ' + str(audit.get('min_gap_mm')) + ' mm' if gates['cam_gap_pass'] else '❌ 计算 ' + str(audit.get('min_gap_mm')) + ' mm'} |
| BOM 成本 | {'✅' if gates['bom_cost_ok'] else '❌'} ¥{cost['total_estimate']}（{cost['line_count']} 行 / {cost['component_count']} 件） |

## 4. 风险与待办
1. **HOLD**：数字样机，未经实物验证，概念封装未放行，禁止投产；
2. LCSC 候选料号需逐项复核（BOM.csv `料号可信度` 列）；
3. {'去耦与上拉等告警 ' + str(len(erc['warnings'])) + ' 条，见 verification/erc_report.json' if erc['warnings'] else '内部 ERC 无告警'};
4. 规划线宽及温升估算不代表实际布线。需逐段复核载流、铜厚与温升，器件散热未验证。

## 5. 产物
`spec/` `arch/` `sch/` `pcb/` `gerber/` `bom/` `cpl/` `verification/` `production/`（含 SHA256SUMS）
"""
    path = out_dir / "report" / "REPORT.md"
    path.write_text(report_md, encoding="utf-8")
    return path


def self_wish_placeholder(design: dict[str, Any]) -> str:
    wish = design.get("wish") or design.get("params", {}).get("brief")
    return wish or "（未填写自然语言需求，按品类默认方案推导）"


def production_file_count(out_dir: pathlib.Path) -> int:
    mf = out_dir / "production" / "SHA256SUMS"
    if mf.exists():
        return sum(1 for line in mf.read_text(encoding="utf-8").splitlines() if "  " in line)
    return 0


def collect_artifacts(out_dir: pathlib.Path) -> list[dict[str, Any]]:
    specs = [
        ("整包下载 · HOLD", "review-HOLD.zip", "zip"),
        ("装配包络 OBJ","verification/assembly.obj","3d"),
        ("格式与限制","report/summary.json","report"),
        ("需求与指标", "spec/requirements.json", "spec"),
        ("系统框图", "arch/architecture.json", "arch"),
        ("原理图 .esch2", "sch/Schematic1/P1.esch2", "sch"),
        ("PCB .epcb2", "pcb/PCB1.epcb2", "pcb"),
        ("过孔钻孔","gerber/Vias.drl","gerber"),
        ("Gerber 板框", "gerber/Gerber_BoardOutlineLayer.GKO", "gerber"),
        ("Gerber 顶层", "gerber/Gerber_TopLayer.GTL", "gerber"),
        ("Gerber 底层", "gerber/Gerber_BottomLayer.GBL", "gerber"),
        ("Gerber 丝印", "gerber/Gerber_TopSilkscreenLayer.GTO", "gerber"),
        ("BOM 物料清单", "bom/BOM.csv", "bom"),
        ("成本估算", "bom/cost.json", "bom"),
        ("贴片坐标", "cpl/PickAndPlace.csv", "cpl"),
        ("ERC 报告", "verification/erc_report.json", "verify"),
        ("CAM 实铜审计", "verification/cam_audit.json", "verify"),
        ("3D 装配包络", "verification/assembly_collision.json", "verify"),
        ("工程入口（需整包解压）","Project.eprj3","source"),
        ("评审说明", "production/REVIEW.md", "production"),
        ("SHA256SUMS", "production/SHA256SUMS", "production"),
        ("开发报告", "report/REPORT.md", "report"),
    ]
    if (out_dir/"report/expert-review.json").exists():
        specs.append(("专家审阅","report/expert-review.json","report"))
    return [{"name": name, "path": rel, "kind": kind, "exists": (out_dir / rel).is_file()}
            for name, rel, kind in specs]


def generate_project(category_id: str, params: dict[str, Any] | None, wish: str = "",
                     out_root: str | pathlib.Path | None = None) -> dict[str, Any]:
    """一键生成完整硬件工程（顺序跑完全部阶段），返回产物清单与指标。"""
    builder = ProjectBuilder(category_id, params, wish, out_root)
    builder.stage_requirements()
    builder.stage_architecture()
    builder.stage_schematic()
    builder.stage_erc()
    builder.stage_place()
    builder.stage_route()
    builder.stage_export()
    builder.stage_3d()
    builder.stage_production()
    builder.stage_gate()
    return builder.result()
