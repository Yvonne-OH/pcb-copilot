"""Cross-check our generated files, independently of in-memory routing metrics."""
import csv
import hashlib
import json
from collections import Counter
from decimal import Decimal
from pathlib import Path
import zipfile

from .parsers import parse_gerber_rs274x
from .studio import drawing


def require(condition, reason):
    if not condition:
        raise ValueError("导出不一致 · " + reason)


def records(path):
    for raw in path.read_text(encoding="utf-8").splitlines():
        head, body = map(json.loads, raw.rstrip("|").split("||", 1))
        yield head["type"], head.get("id"), body


def table(path):
    with path.open(encoding="utf-8-sig", newline="") as fp:
        return list(csv.DictReader(fp))


def verify(project):
    root = Path(project)
    sch = root/"sch/Schematic1/P1.esch2"
    pcb = root/"pcb/PCB1.epcb2"
    profile = json.loads((root/"Project.eprj3").read_text())["profile"]
    page = drawing(sch)
    require(page["page"] in profile["sheets"], "原理图页 UUID")
    config=list(records(sch.with_name("Schematic1.ecfg")))
    sch_id=profile["sheets"][page["page"]]["schematic_uuid"]
    group=profile["schematics"][sch_id]["board"]
    require(config[0][2]["uuid"]==sch_id and config[1][2]["board"]==group and group in profile["boards"],
            "板组关联")
    symbols={}
    numbers={}
    part_symbols={}
    nc_marks=set()
    endpoints={}
    for t,uid,b in records(sch):
        if t=="DOCHEAD":
            doc=b["docType"]
            symbol=b["uuid"]
        if doc=="SYMBOL":
            if t=="PIN":
                symbols.setdefault(symbol,[]).append(uid)
            if t=="ATTR" and b["key"]=="Pin Number":
                numbers[b["parentId"]]=b["value"]
        if doc=="SCH_PAGE" and t=="ATTR" and b["key"]=="NO_CONNECT":
            require(b["value"]=="yes" and b["parentId"] not in nc_marks,"NC 标记")
            nc_marks.add(b["parentId"])
        if doc=="SCH_PAGE" and t=="ATTR" and b["key"]=="Symbol":
            part_symbols[b["parentId"]]=b["value"]
    pins = {}
    for _ref, _x, _y, coords, uid in page["items"]:
        ids=symbols[part_symbols[uid]]
        require(len(ids)==len(coords),"引脚几何")
        for pin_id, point in zip(ids,coords):
            require(tuple(point) not in pins, "重叠引脚")
            pins[tuple(point)] = (uid,numbers[pin_id])
            endpoints[uid,numbers[pin_id]]=uid+"-"+pin_id
    require(len(set(pins.values()))==len(pins),"重复脚号")
    networks = {}
    for net, _layer, pair, _uid in page["lines"]:
        pin = pins.get(tuple(pair[0]))
        require(pin and net and pin not in networks, "引脚或网络标注")
        networks[pin] = net
    plan=json.loads((root/"verification/pin_map.json").read_text())
    by_ref={ref:uid for ref,x,y,coords,uid in page["items"]}
    planned={(by_ref[p["ref"]],pin.get("number",str(i))):pin["net"]
             for p in plan["parts"] for i,pin in enumerate(p["pins"],1)}
    require(set(pins.values())==set(planned),"引脚覆盖")
    require(networks=={k:v for k,v in planned.items() if v},"原理图逐引脚网络与 NC")
    require(nc_marks=={endpoints[k] for k,v in planned.items() if not v},"NC 标记不符")
    networks=planned
    pads, attrs, positions, copper, vias = {}, {}, {}, {1:[], 2:[]}, []
    definitions = {}
    sch_attrs, devices, library, board_ids = {}, {}, {}, {}
    local_documents = {}
    for kind, _uid, body in records(sch):
        if kind=="DOCHEAD":
            doc, document = body["docType"],body["uuid"]
        elif doc in ("SYMBOL","FOOTPRINT") and kind=="META":
            local_documents[doc,document]=dict(uuid=document,name=body["title"],source=body["source"])
        elif doc=="SCH_PAGE" and kind=="ATTR":
            sch_attrs.setdefault(body["parentId"],{})[body["key"]] = body["value"]
        elif doc=="DEVICE" and kind=="META":
            devices[document] = body["attributes"]
    def mm(v):
        return round(v*.0254, 3)
    for kind, uid, body in records(pcb):
        if kind=="DOCHEAD":
            doc, document = body["docType"], body["uuid"]
            if doc=="PCB":
                require(document in profile["pcbs"] and profile["pcbs"][document]["board"]==group, "PCB UUID")
        if doc=="PCB" and kind=="META":
            require(body["board"]==group,"PCB 板组关联")
        if doc=="FOOTPRINT" and kind=="PAD":
            definitions[document,uid] = body
        if doc=="DEVICE" and kind=="META":
            library[document] = body["attributes"]
        if doc!="PCB":
            continue
        if kind=="ATTR":
            attrs.setdefault(body["parentId"],{})[body["key"]] = body["value"]
        if kind=="COMPONENT":
            board_ids[uid] = body["attrs"]["Unique ID"]
            positions[uid] = body["x"],body["y"]
        if kind=="PAD_NET":
            _, component, number, pad = json.loads(uid)
            require((component,number) not in pads, "重复焊盘")
            pads[component,number] = (body["padNet"], pad)
        if kind=="LINE":
            copper[body["layerId"]].append([mm(body[k]) for k in ("startX","startY","endX","endY","width")])
        if kind=="VIA":
            vias.append(tuple(mm(body[k]) for k in ("centerX","centerY","viaDiameter","holeDiameter")))
    refs = {uid:ref for ref,x,y,coords,uid in page["items"]}
    require(all(attrs[uid]["Designator"]==ref for uid,ref in refs.items()), "位号匹配")
    require(devices and all(library.get(k)==v for k,v in devices.items()), "两端器件库属性")
    for uid,ref in refs.items():
        schematic, board = sch_attrs[uid], attrs[uid]
        require(schematic["Unique ID"]==board_ids[uid]==uid, "器件唯一标识")
        require(all(schematic[k]==board.get(k) for k in ("Footprint","Device","Designator","Value")), "器件关联")
        require(board["Device"] in devices and devices[board["Device"]]["Designator"]==ref, "器件库位号")
        device = devices[board["Device"]]
        require(device["Symbol"]==schematic["Symbol"] and device["Footprint"]==board["Footprint"], "符号及封装关联")
        for key in ("Symbol","Footprint"):
            binding=json.loads(device[key+"Name"])
            require(binding.get("source")=="" and binding==local_documents.get((key.upper(),device[key])),
                    "本地库绑定")
    require(networks=={k:v[0] for k,v in pads.items() if k[0] in refs}, "原理图与 PCB 逐引脚网络")
    require(all(uid in refs or attrs[uid]["Designator"].startswith("TP") for uid in positions), "额外器件")
    for uid in positions.keys()-refs.keys():
        tp = library[attrs[uid]["Device"]]
        require(tp["Designator"]==attrs[uid]["Designator"] and tp["Add into BOM"]=="no", "测试点关联")
    flashes = []
    for (uid, number), (_net, pid) in pads.items():
        pad = definitions[attrs[uid]["Footprint"],pid]
        require(number==pad["num"],"焊盘编号")
        x,y = positions[uid]
        flashes.append((mm(x+pad["centerX"]),mm(y+pad["centerY"]),mm(pad["defaultPad"]["width"]),mm(pad["defaultPad"]["height"]),int(pad["defaultPad"]["padType"]=="RECT")))
    for layer, extension in enumerate(("GTL","GBL"),1):
        gerber = parse_gerber_rs274x(next((root/"gerber").glob("*."+extension)))
        require(copper[layer]==gerber["segments"], extension+" 走线与线宽")
        expected = [(*v[:3],v[2],0) for v in vias] + (flashes if layer==1 else [])
        require(Counter(expected)==Counter(tuple(f) for f in gerber["flashes"]), extension+" 铜面焊盘与过孔")
    drill=(root/"gerber/Vias.drl").read_text().splitlines()
    diameter=float(next(l[4:] for l in drill if l.startswith("T01C")))
    holes = [(*map(float,l[1:].split("Y")),diameter) for l in drill if l.startswith("X")]
    require(Counter(holes)==Counter((x,y,d) for x,y,w,d in vias), "钻孔坐标与孔径")
    parts = table(root/"cpl/PickAndPlace.csv")
    bom = table(root/"bom/BOM.csv")
    costs = json.loads((root/"bom/cost.json").read_text())
    model = json.loads((root/"verification/assembly_collision.json").read_text())
    centers = {ref: tuple(map(mm,positions[uid])) for uid,ref in refs.items()}
    require(Counter(centers.keys())==Counter(i["Designator"] for i in parts)==
            Counter(v for i in bom for v in i["Designator"].split(",")), "BOM / CPL 位号")
    require(all(len(i["Designator"].split(","))==int(i["Qty"]) and
                Decimal(i["UnitPrice_CNY"])*int(i["Qty"])==Decimal(i["SubTotal_CNY"]) for i in bom), "BOM 数量与小计")
    require(sum(Decimal(i["SubTotal_CNY"]) for i in bom)==Decimal(str(costs["total_estimate"])), "BOM 合计")
    identity={p["ref"]:(p["mpn"],p["lcsc"],p["footprint"]) for p in plan["parts"]}
    for row in bom:
        for ref in row["Designator"].split(","):
            require(identity[ref]==(row["Manufacturer Part"],row["LCSC_候选"],row["Footprint"]),"BOM 器件标识")
            comp=sch_attrs[by_ref[ref]]
            require(comp["Supplier Part"]==(identity[ref][1] or "待选型"),"原理图供应商编号")
    for item in parts:
        ref = item["Designator"]
        a,b,_,x,y,z = model["components"][ref]
        require(centers[ref]==(float(item["Mid X"]),float(item["Mid Y"]))==((a+x)/2,(b+y)/2), "CPL / 3D 中心 "+ref)
    objects = {}
    for line in (root/"verification/assembly.obj").read_text().splitlines():
        if line.startswith("o "):
            vertices=objects[line[2:]]=[]
        if line.startswith("v "):
            vertices.append(tuple(map(float,line.split()[1:])))
    shapes={**model["bbox_mm"],**model["components"]}
    require(objects.keys()==shapes.keys(),"OBJ 清单")
    for ref,(a,b,c,x,y,z) in shapes.items():
        require(Counter(objects[ref])==Counter((u,v,w) for u in (a,x) for v in (b,y) for w in (c,z)), "OBJ 几何 "+ref)
    return dict(components=len(refs), pins=len(networks), nets=len(set(networks.values())-{""}), nc=sum(not n for n in networks.values()),
                top=len(copper[1]), bottom=len(copper[2]), vias=len(vias), bom=costs["total_estimate"])


def verify_zip(path):
    with zipfile.ZipFile(path) as z:
        manifest="production/SHA256SUMS"
        entries=[s.split("  ",1) for s in z.read(manifest).decode().splitlines()]
        require(Counter(z.namelist())==Counter([manifest]+[f for h,f in entries]),"归档清单")
        for digest,name in entries:
            require(hashlib.sha256(z.read(name)).hexdigest()==digest, "SHA256 "+name)
        return len(entries)
