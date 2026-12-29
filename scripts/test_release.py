"""Release regressions. No real EDA process, cloud API or existing workspace used."""
import json
from pathlib import Path
import shutil
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.request import Request,urlopen
from urllib.error import HTTPError

from server import ai_client,app,eda_bridge,readback,project_scanner
from scripts.gerber_continuity_summary import evaluate

ROOT=Path(__file__).resolve().parents[1]
SAMPLE=ROOT/"samples/demo-sensor-board"


class OfflineTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp=Path(temp.name)

    def test_overlapping_boxes(self):
        from server.hw_generator import check_boxes
        hits,stats=check_boxes({"A":[0,0,0,2,2,2],"B":[1,1,1,3,3,3],"C":[3,3,3,5,5,5]})
        self.assertEqual(hits,[{"pair":["A","B"],"volume_mm3":1}])
        self.assertFalse(stats["passed"])
        self.assertEqual(stats["pairs"],3)

    def test_cam_requires_evidence(self):
        self.assertFalse(evaluate({})["overall_pass"])
        data=json.loads((SAMPLE/"verification/cam_audit.json").read_text())
        self.assertTrue(evaluate(data)["overall_pass"])
        data["top_test_pads"][0]["passed"]=False
        self.assertFalse(evaluate(data)["overall_pass"])

    def test_network_tampering(self):
        copy=shutil.copytree(SAMPLE,self.tmp/"copy")
        report=json.loads((copy/"report/summary.json").read_text())
        self.assertEqual(report["readback"],readback.verify(copy))
        pcb=copy/"pcb/PCB1.epcb2"
        pcb.write_text(pcb.read_text().replace('"padNet":"','"padNet":"broken',1))
        with self.assertRaisesRegex(ValueError,"逐引脚"):
            readback.verify(copy)

    def test_device_binding(self):
        copy=shutil.copytree(SAMPLE,self.tmp/"copy")
        pcb=copy/"pcb/PCB1.epcb2"
        device=next(b["value"] for k,i,b in readback.records(pcb) if k=="ATTR" and b["key"]=="Device")
        pcb.write_text(pcb.read_text().replace(f'"value":"{device}"','"value":"wrong"',1))
        with self.assertRaisesRegex(ValueError,"器件关联"):
            readback.verify(copy)

    def test_drill_tampering(self):
        copy=shutil.copytree(SAMPLE,self.tmp/"copy")
        drill=copy/"gerber/Vias.drl"
        drill.write_text(drill.read_text().replace("T01C0.300","T01C0.500"))
        with self.assertRaisesRegex(ValueError,"钻孔"):
            readback.verify(copy)

    def test_invalid_source(self):
        with patch("shutil.which",return_value=None):
            self.assertFalse(eda_bridge.validate_esch2(ROOT/"tests/invalid/MissingStrikeout.esch2")["passed"])
            self.assertTrue(eda_bridge.validate_esch2(SAMPLE/"pcb/PCB1.epcb2")["passed"])
        with patch("shutil.which",return_value="cli"),patch("subprocess.run") as run:
            run.return_value.returncode=0
            run.return_value.stdout='{"ok":true,"value":{"ok":false}}'
            self.assertFalse(eda_bridge.validate_esch2(SAMPLE/"sch/Schematic1/P1.esch2")["passed"])

    def test_no_network(self):
        with patch("server.ai_client._http_json") as request:
            with self.assertRaises(RuntimeError):
                ai_client.chat_completion([],"",{"offline":True,"provider":"ollama"})
            request.assert_not_called()
        for url in ["http://model.invalid","https://user:secret@model.invalid","https://model.invalid/?key=abc"]:
            with self.assertRaises(ValueError):
                ai_client.resolve_config({"base_url":url})

    def test_dnp(self):
        (self.tmp/"Example.eprj3").write_text("{}")
        (self.tmp/"HOLD.md").write_text("Example C99 必须空装")
        (self.tmp/"BOM.csv").write_text("Designator,Qty\nC99,1")
        source=project_scanner.scan_project(self.tmp)["bom_sources"][0]
        self.assertEqual(source["dnp"],["Example.C99"])
        self.assertIn("error",source)

    def test_http(self):
        store=self.tmp/"state"
        with patch.object(app,"HW_RUNS_DIR",store/"hw-runs"),patch.object(app,"RUNS_DIR",store/"runs"),patch.object(app,"CONFIG_PATH",store/"config.json"),patch.dict(app.STATE,allowed_roots=[]):
            server=app.create_server(port=0)
            threading.Thread(target=server.serve_forever,daemon=True).start()
            def call(route,data=None,code=200,origin=None):
                req=Request(f"http://127.0.0.1:{server.server_port}/api/"+route,
                            data=None if data is None else json.dumps(data).encode(),
                            headers={"Content-Type":"application/json",**({"Origin":origin} if origin else {})})
                try:
                    with urlopen(req,timeout=8) as r:
                        self.assertEqual(r.status,code)
                        return json.load(r)
                except HTTPError as exc:
                    self.assertEqual(exc.code,code)
                    exc.close()
            try:
                call("scan?path=/",code=403)
                call("config/ai",{},403,"https://not-local.invalid")
                call("config/ai", [], 400)
                call("config/ai", {"protocol": "unknown"}, 400)
                saved = call("config/ai", {"api_key": "fixture-only", "persist_key": True})
                self.assertTrue(saved["saved_ai"]["has_saved_key"])
                self.assertNotIn("fixture-only", json.dumps(saved))
                cleared = call("config/ai", {"persist_key": False})
                self.assertFalse(cleared["saved_ai"]["has_saved_key"])
                self.assertNotIn("api_key", json.loads((store / "config.json").read_text()))
                call("hw/plan", {"category_id": "sensor_hub", "params": {"channels": 1.5}}, 400)
                call("project/select",{"path":str(store)},400)
                call("hw/plan",{"category_id":"sensor_hub","params":{"layers":8}},400)
                call("hw/runs",{"category_id":"sensor_hub","params":{"name":"../bad"}},400)
                call("hw/runs",{"category_id":"sensor_hub","disabled_nodes":["N4"]},400)
                directory=self.tmp/"selected"
                directory.mkdir()
                (directory/"bom.csv").write_text("Designator,Qty\nC1,1")
                (directory/"leak.json").symlink_to(SAMPLE/"report/summary.json")
                self.assertTrue(call("project/select",{"path":str(directory)})["ok"])
                call("asset?file="+str(directory/"leak.json"),code=403)
                with patch("server.ai_client.chat_completion") as mock:
                    r=call("ai/chat",{"messages":[{"role":"user","content":"检测"}],"ai":{"provider":"ollama"}})
                    self.assertEqual(r["provider"],"offline")
                    mock.assert_not_called()
            finally:
                server.shutdown()
                server.server_close()
