"""Pin-identity and procurement regressions, independent of native EDA."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from server import hw_catalog as hw
from server import readback
from server.sensor_layout import lands
from server.sensor_pins import rp_pins

SAMPLE=Path(__file__).resolve().parents[1]/"samples/demo-sensor-board"


class PinProfile(unittest.TestCase):
    def test_catalog(self):
        hw.validate_library(hw.CANDIDATES)
        for key in hw.CATEGORY_INDEX:
            design=hw.build_design(key)
            usb=[p for p in design["parts"] if p["lib_key"]=="CONN_USB_C"]
            self.assertLessEqual(len(usb),1)
            for p in design["parts"]:
                if p.get("lcsc"):
                    expected=hw.CANDIDATES[p["lib_key"]]
                    self.assertEqual((p["mpn"],p["lcsc"],p["footprint"]),
                                     (expected["mpn"],expected["lcsc"],expected["footprint"]))
                if p["lib_key"]=="CONN_USB_C":
                    self.assertEqual(p["lcsc"],"C165948")
                    self.assertEqual({pin["number"] for pin in p["pins"]},
                        set("A1B12 A4B9 B8 A5 B7 A6 A7 B6 A8 B5 B4A9 B1A12 1 2 3 4".split()))
        for key,code in [("RP2350B","C42415655"),("RP2350A","C42411118"),("RP2040","C2040")]:
            self.assertEqual(hw.LIB["MCU_"+key]["lcsc"],code)
        with self.assertRaisesRegex(ValueError,"冲突"):
            hw.validate_library({**hw.CANDIDATES,"error":{"lcsc":"C2040"}})

    def test_no_silent_substitution(self):
        for args in [dict(mcu="unsupported"),dict(mode="production"),
                     dict(mode="pin-review",mcu="RP2040")]:
            with self.assertRaises(ValueError):
                hw.build_design("sensor_hub",args)
        self.assertEqual(hw.build_design("sensor_hub",dict(mcu="RP2040"))["mode"],"concept")

    def test_extended_analog_rows(self):
        from server.sensor_layout import place,route
        from server.hw_generator import cam_audit
        for channels in (3,4):
            design=hw.build_design("sensor_hub",dict(channels=channels,board_length=100,board_width=90,layers=2))
            copper=route(design,place(design))
            self.assertFalse(copper["unrouted"])
            audit=cam_audit(design,copper,"extended")
            self.assertFalse(audit["opens"] or audit["shorts"] or audit["missing_pads"])
            self.assertGreaterEqual(audit["min_gap_mm"],.16)

    def test_editor_grid(self):
        wires=[b for t,i,b in readback.records(SAMPLE/"sch/Schematic1/P1.esch2") if t=="LINE" and b.get("lineGroup")]
        self.assertEqual(len(wires),188)
        for wire in wires:
            for key in ("startX","startY","endX","endY"):
                self.assertEqual(wire[key]%10,0)
        holes=[b for t,i,b in readback.records(SAMPLE/"pcb/PCB1.epcb2") if t=="VIA"]
        self.assertEqual(len(holes),121)
        for via in holes:
            self.assertEqual(via["viaDiameter"],21.4)

    def test_qfn(self):
        pins=dict(enumerate(rp_pins(),1))
        self.assertEqual(len(pins),81)
        self.assertEqual([i for i,(key,_) in pins.items() if key=="IOVDD"],[5,15,24,29,41,50,60,76])
        self.assertEqual([i for i,(key,_) in pins.items() if key=="DVDD"],[10,32,51])
        self.assertEqual(pins[81],("GND_EP","GND"))
        self.assertEqual(sum(not v for k,v in pins.values()),44)
        self.assertEqual([pins[i][1] for i in range(61,70)],
            ["VREG_AVDD","GND","VREG_LX","3V3","CORE_1V1","USB_DN","USB_DP","3V3","3V3"])
        pads=lands("MCU_RP2350B")
        self.assertEqual(len(pads),81)
        self.assertEqual(pads[0],(-4.908,3.8,.665,.2))
        self.assertEqual(pads[80],(0,0,3.4,3.4))
        plan=json.loads((SAMPLE/"verification/pin_map.json").read_text())
        chip=next(p for p in plan["parts"] if p["lib_key"]=="MCU_RP2350B")
        self.assertEqual({int(p["number"]):p["net"] for p in chip["pins"]},
                         {k:v[1] for k,v in pins.items()})
        actual=readback.verify(SAMPLE)
        self.assertEqual(actual["nc"],49)
        self.assertEqual(actual["pins"],237)

    def test_binding_titles(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=shutil.copytree(SAMPLE,Path(tmp)/"sample")
            page=root/"sch/Schematic1/P1.esch2"
            old='"title":"HOLD_J1_USB-C-SMD"'
            self.assertIn(old,page.read_text())
            page.write_text(page.read_text().replace(old,'"title":"other"',1))
            with self.assertRaisesRegex(ValueError,"本地库绑定"):
                readback.verify(root)

    def test_header(self):
        self.assertEqual(hw.CANDIDATES["CONN_HDR_1X4"]["lcsc"],"C6095811")
        self.assertEqual(lands("CONN_HDR_1X4"),
            [(-3.81,-1.8,1.,2.2),(-1.27,1.8,1.,2.2),(1.27,-1.8,1.,2.2),(3.81,1.8,1.,2.2)])
        for key,code in [("R_330","C25104"),("LDO_PWR_LED","C12624"),("R_SHUNT_0R1","C841790")]:
            self.assertEqual(hw.CANDIDATES[key]["lcsc"],code)

    def test_mutations(self):
        for path,old,new,reason in [
            ("sch/Schematic1/Schematic1.ecfg",'"board":"','"board":"x',"板组"),
            ("sch/Schematic1/P1.esch2",'"key":"NO_CONNECT"','"key":"DISCONNECTED"',"NC"),
            ("bom/BOM.csv","C42415655","C2040","BOM 器件标识"),
            ("pcb/PCB1.epcb2",'"num":"81"','"num":"82"',"焊盘编号"),
        ]:
            with self.subTest(path=path),tempfile.TemporaryDirectory() as tmp:
                copy=shutil.copytree(SAMPLE,Path(tmp)/"copy")
                f=copy/path
                self.assertIn(old,f.read_text())
                f.write_text(f.read_text().replace(old,new,1))
                with self.assertRaisesRegex(ValueError,reason):
                    readback.verify(copy)
