#!/usr/bin/env python3
"""Summarize a Gerber cam_audit.json into a compact gate decision report."""

from __future__ import annotations

import argparse
import json
import math
import pathlib
import sys


def evaluate(audit: dict, min_gap_mm: float = 0.12) -> dict:
    def valid_number(value):
        return type(value) in (int,float) and math.isfinite(value)

    threshold = audit.get("threshold_mm", min_gap_mm)
    valid_threshold = all(valid_number(n) and n>0 for n in (threshold,min_gap_mm))
    min_gap_mm = max(threshold,min_gap_mm) if valid_threshold else 0.12
    opens = audit.get("opens") or {}
    shorts = audit.get("shorts") or {}
    missing_pads = audit.get("missing_pads") or []
    test_pads = (audit.get("bottom_test_pads") or []) + (audit.get("top_test_pads") or [])
    failed_tps = [tp.get("ref") for tp in test_pads if tp.get("passed") is not True]
    spacing = audit.get("inter_island_spacing") or {}

    layer_gaps: list[dict] = []
    tight_layers: list[str] = []
    if isinstance(spacing, dict):
        for layer, info in spacing.items():
            if isinstance(info, dict):
                gap = info.get("min_spacing_mm")
                if gap is None:
                    gap = info.get("min_gap_mm")
                islands = info.get("islands")
            else:
                gap = info
                islands = None
            if valid_number(gap):
                passed = gap >= min_gap_mm
                entry = {"layer": layer, "min_spacing_mm": round(float(gap), 6), "passed": passed}
                if islands is not None:
                    entry["islands"] = islands
                layer_gaps.append(entry)
                if not passed:
                    tight_layers.append(layer)

    gates = {
        "evidence_present": valid_threshold and bool(layer_gaps) and len(layer_gaps)==len(spacing)
            and type(audit.get("named_net_count")) is int
            and audit["named_net_count"]>0 and all(isinstance(audit.get(k),(list,dict)) for k in ("opens","shorts","missing_pads")),
        "opens_zero": len(opens) == 0,
        "shorts_zero": len(shorts) == 0,
        "missing_pads_zero": len(missing_pads) == 0,
        "test_pads_passed": len(failed_tps) == 0,
        "layer_spacing_passed": len(tight_layers) == 0,
    }
    return {
        "board": audit.get("board", "unknown"),
        "named_net_count": audit.get("named_net_count", 0),
        "opens_count": len(opens),
        "shorts_count": len(shorts),
        "missing_pads_count": len(missing_pads),
        "failed_test_pads": failed_tps,
        "layer_gaps": layer_gaps,
        "min_gap_threshold_mm": min_gap_mm,
        "gates": gates,
        "overall_pass": all(gates.values()),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate Gerber CAM continuity audit JSON")
    parser.add_argument("--audit", required=True, help="Path to cam_audit.json")
    parser.add_argument("--min-gap", type=float, default=0.12, help="Minimum copper island spacing in mm")
    args = parser.parse_args()

    p = pathlib.Path(args.audit)
    if not p.exists():
        print(f"ERROR: file not found: {p}", file=sys.stderr)
        return 2
    result = evaluate(json.loads(p.read_text(encoding="utf-8")), args.min_gap)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["overall_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
