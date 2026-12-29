"""Read-only drawing model shared by live events, replay and the downloadable package."""
import json
import math
import re
import zipfile
from pathlib import Path

from . import eda_bridge


def interpret(text):
    rules = [("rpi_hat","树莓派|raspberry"),("arduino_shield","arduino"),("som_carrier","som|核心板载板"),
             ("power_board","电源板|降压|buck|dcdc"),("motor_driver","电机|步进"),("led_driver","(?<![a-z])led|恒流"),
             ("hmi_board","oled|屏幕|触摸|显示屏|人机"),("daq","示波|逻辑分析|仪器|高速采集"),
             ("wireless","无线|蓝牙|wifi"),("mcu_core","主控|核心板"),("carrier","载板|底板"),
             ("sensor_hub","采集|传感|温湿度")]
    category = next((c for c, pattern in rules if re.search(pattern,text,re.I)), None)
    p = {}
    size = re.search(r'(\d+(?:\.\d+)?)\s*(?:mm)?\s*[×x*]\s*(\d+(?:\.\d+)?)\s*mm',text,re.I)
    if size:
        p["board_length"],p["board_width"] = map(float,size.groups())
    for field,pattern in [("board_length",r'板长\s*(?:不超过|≤|为)?\s*(\d+)'),("board_width",r'板宽\s*(?:不超过|≤|为)?\s*(\d+)'),
                          ("layers",r'([246])\s*层'),("max_current",r'(\d+(?:\.\d+)?)\s*A\b')]:
        m = re.search(pattern,text,re.I)
        if m:
            p[field] = int(m[1]) if field=="layers" else float(m[1])
    m = re.search(r'(?<![\d.])(24|12|5|3\.3)\s*V',text,re.I)
    if m:
        p["vin"] = m[1]+"V"
    interfaces = [i for i in ("USB","UART","I2C","SPI","SWD","RS485","CAN","以太网","SDIO","模拟输入","PWM") if i in text.upper()]
    if interfaces:
        p["interfaces"] = interfaces
    if category=="power_board":
        out=re.search(r"(1\.8|3\.3|5|12|24)V\s*/\s*([\d.]+)A",text,re.I)
        if out:
            p.update(vout=out[1]+"V",iout=float(out[2]))
    channels=re.search(r"(\d+)\s*路",text)
    if channels and category in ("sensor_hub","daq"):
        p["channels"]=int(channels[1])
    return {"category_id":category,"params":p,"notice":"仅回填识别到的字段。通道数、封装与性能指标需对照器件及网络人工确认。"}


def drawing(path):
    path = Path(path)
    pcb = path.suffix == ".epcb2"
    target = "PCB" if pcb else "SCH_PAGE"
    records, symbols, attrs, lines, dots, items = [], {}, {}, [], [], []
    doc = uid = page = ""
    for raw in path.read_text(encoding="utf-8-sig",errors="replace").splitlines():
        try:
            h,b = map(json.loads,raw.rstrip("|").split("||",1))
            t,k = h["type"],h.get("id")
            if t=="DOCHEAD":
                doc,uid = b["docType"],b.get("uuid","")
                if doc==target:
                    page=uid
            if doc=="SYMBOL" and t=="PIN":
                symbols.setdefault(uid,[]).append(b)
            if doc==target:
                if t=="ATTR":
                    attrs.setdefault(b["parentId"],{})[b["key"]]=b.get("value")
                elif t in ("COMPONENT","LINE","ARC","VIA","PAD"):
                    records.append((t,k,b))
        except (KeyError,ValueError,TypeError):
            continue
    for t,k,b in records:
        a = attrs.get(k,{})
        if t=="COMPONENT":
            x,y = b["x"],b["y"]
            pins = []
            for pin in symbols.get(a.get("Symbol"),[]):
                z = complex(pin["x"],pin["y"])
                phi = math.radians(b.get("rotation",0))
                if b.get("isMirror"):
                    z = complex(-z.real,z.imag)
                z *= complex(math.cos(phi),math.sin(phi))
                pins.append([round(x+z.real,5),round(y+z.imag,5)])
            items.append([a.get("Designator") or b.get("designator") or k,x,y,pins,k])
        elif t in ("VIA","PAD"):
            dots.append([b.get("centerX",b.get("x")),b.get("centerY",b.get("y"))])
        else:
            u,v = complex(b.get("startX",b.get("x1")),b.get("startY",b.get("y1"))),complex(b.get("endX",b.get("x2")),b.get("endY",b.get("y2")))
            wire = attrs.get(b.get("lineGroup"),{})
            name = b.get("netName") or b.get("net") or wire.get("NET") or wire.get("Net") or ""
            pts = [u,v]
            if t=="ARC" and b.get("angle"):
                theta = math.radians(b["angle"])
                center = (u+v)/2+1j*(v-u)/(2*math.tan(theta/2))
                pts = [center+(u-center)*complex(math.cos(theta*i/10),math.sin(theta*i/10)) for i in range(11)]
            lines.append([name,b.get("layerId",1),[[round(z.real,5),round(z.imag,5)] for z in pts],k])
    return dict(page=page,kind="pcb" if pcb else "sch",items=items,lines=lines,dots=dots)


def mesh(path,scene):
    shapes = {**scene["bbox_mm"],**scene["components"]}
    faces = [(4,3,2,1),(5,6,7,8),(1,2,6,5),(2,3,7,6),(3,4,8,7),(4,1,5,8)]
    with path.open("w") as f:
        f.write("# mm | assembly envelopes | HOLD\n")
        for i,(name,(a,b,c,x,y,z)) in enumerate(shapes.items()):
            f.write(f"o {name}\n")
            for h in (c,z):
                for u,v in ((a,b),(x,b),(x,y),(a,y)):
                    f.write(f"v {u} {v} {h}\n")
            for face in faces:
                f.write("f "+" ".join(str(n+i*8) for n in face)+"\n")


def validate(path):
    res = eda_bridge._run(["format","validate","--file",str(path)])
    data = (res.get("data") or {}).get("value") or {}
    return dict(file=path.name, available=res["available"], passed=bool(res["ok"] and data.get("ok")),
                summary=data.get("summary"),issues=data.get("problems",[])[:10],error=res.get("error"))


def package(root):
    path = root/"review-HOLD.zip"
    with zipfile.ZipFile(path.with_suffix(".tmp"),"w",zipfile.ZIP_DEFLATED) as z:
        for p in sorted(root.rglob("*")):
            if p.is_file() and not p.is_symlink() and p.suffix not in {".zip",".tmp"}:
                z.write(p,p.relative_to(root))
    path.with_suffix(".tmp").replace(path)
