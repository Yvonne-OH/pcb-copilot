"""Run with python3 -m unittest scripts.test_bom."""
import json
import tempfile
import unittest
from pathlib import Path

from server.project_scanner import scan_project


class BomTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.report = self.root / "Demo_项目总览与BOM成本.html"
        self.row = ["顶板", "R1,R2", "1k", "0603", "", "", 2, None, None, None,
                    5, 10, 6, 12, None, None, ""]

    def test_snapshot_and_full_csv(self):
        self.report.write_text("images={},rows=" + json.dumps([self.row]) + ",lots=[];")
        (self.root / "BOM.csv").write_text("Designator,Qty,UnitPrice_CNY\n" +
                                          "".join(f"R{i},1,0.05\n" for i in range(135)))
        result = scan_project(self.root)
        self.assertEqual(result["bom_sources"][0]["rows"], [self.row])
        self.assertEqual(result["bom_sources"][1]["row_count"], 135)

    def test_reject_bad_subtotal(self):
        self.row[11] = 1000
        self.report.write_text("images={},rows=" + json.dumps([self.row]))
        result = scan_project(self.root)
        self.assertIn("error", result["bom_sources"][0])
        self.assertIsNone(result["bom"])

    def test_multi_ref_and_commas_round_trip(self):
        from server.hw_generator import write_bom
        parts = [dict(ref=ref, value="10k", footprint="0603", price=0.0125, lcsc="C1",
                      confidence="candidate", note="a,b", kind="passive") for ref in ("R1", "R2")]
        cost = write_bom(self.root, {"board": {"layers": 2}, "parts": parts})
        row = scan_project(self.root)["bom"]["rows"][0]
        self.assertEqual(row["Designator"], "R1,R2")
        self.assertEqual(row["Qty"], "2")
        self.assertEqual(row["Note"], "a,b")
        self.assertEqual(float(row["SubTotal_CNY"]), 0.03)
        self.assertEqual(cost["total_estimate"], 0.03)
