"""Opt-in native readback. Generate a unique project and touch only our CLI sessions."""
import collections
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import argparse
import hashlib
import zipfile
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.hw_generator import generate_project
from server.studio import interpret


def cli(*args):
    result = subprocess.run(["lceda-pro", *args],capture_output=True,text=True,timeout=125)
    obj = json.loads(result.stdout)
    if result.returncode or obj.get("ok") is not True:
        raise RuntimeError(str(obj.get("error",{}).get("message","CLI failure")))
    return obj["value"]


CODE = """
const pages=await eda.dmt_Schematic.getAllSchematicPagesInfo();
if(!pages?.length) return {loading:true};
const editor=eda.dmt_EditorControl;
const tab=await editor.openDocument(pages[0].uuid);
if(!tab || !await editor.waitForDocumentReady(tab) || !await editor.activateDocument(tab)) return {loading:true};
const schematic=(await eda.sch_PrimitiveComponent.getAll()).length;
return {schematic,sch:JSON.parse(await eda.sch_Netlist.getNetlist()).components};
"""
CHECK = """
const erc=await eda.sch_Drc.check(true,false,true);
const pcbs=await eda.dmt_Pcb.getAllPcbsInfo();
const editor=eda.dmt_EditorControl;
const tab=await editor.openDocument(pcbs[0].uuid);
if(!tab || !await editor.waitForDocumentReady(tab) || !await editor.activateDocument(tab)) throw Error("PCB unavailable");
const pages=await eda.dmt_Schematic.getAllSchematicPagesInfo();
const boards=await eda.dmt_Board.getAllBoardsInfo();
const linked=boards.some(b=>b.schematic?.uuid===pages[0].parentSchematicUuid && b.pcb?.uuid===pcbs[0].uuid);
const selfDiff=await eda.sys_Tool.netlistComparison(pcbs[0].uuid,pcbs[0].uuid);
const diff=await eda.sys_Tool.netlistComparison(pages[0].parentSchematicUuid,pcbs[0].uuid);
const reverse=await eda.sys_Tool.netlistComparison(pcbs[0].uuid,pages[0].parentSchematicUuid);
const pcb=JSON.parse(await eda.pcb_Net.getNetlist()).components;
const copper=await eda.pcb_PrimitiveLine.getAll();
const tracks=copper.map(l=>[l.getState_Net(),l.getState_Layer(),l.getState_LineWidth(),l.getState_StartX(),l.getState_StartY(),l.getState_EndX(),l.getState_EndY()]);
const holes=(await eda.pcb_PrimitiveVia.getAll()).map(v=>[v.getState_Net(),v.getState_X(),v.getState_Y(),v.getState_HoleDiameter(),v.getState_Diameter()]);
return {holes,tracks,linked,selfDiff,pcb,diff,reverse,components:(await eda.pcb_PrimitiveComponent.getAll()).length,
lines:(await eda.pcb_PrimitiveLine.getAll()).length,vias:(await eda.pcb_PrimitiveVia.getAll()).length,
erc,drc:await eda.pcb_Drc.check(true,false,true)};
"""


def geometry(tracks):
    # Compare union per net/layer/width. Editors may split tracks at pad or via centres.
    groups=collections.defaultdict(list)
    for net, layer, width, x,y,a,b in tracks:
        w,x,y,a,b=(round(v*.0254,3) for v in (width,x,y,a,b))
        if x!=a and y!=b:
            raise RuntimeError("Unexpected diagonal")
        groups[net,layer,w,x==a,x if x==a else y].append(sorted((y,b) if x==a else (x,a)))
    union={}
    for key,spans in groups.items():
        parts=union[key]=[]
        for lo,hi in sorted(spans):
            if parts and lo<=parts[-1][1]:
                parts[-1][1]=max(parts[-1][1],hi)
            else:
                parts.append([lo,hi])
    return union


EDIT = """
const [page]=await eda.dmt_Schematic.getAllSchematicPagesInfo();
const editor=eda.dmt_EditorControl;
const tab=await editor.openDocument(page.uuid);
if(!tab || !await editor.waitForDocumentReady(tab) || !await editor.activateDocument(tab)) throw Error("SCH unavailable");
const ids=__WIRE_IDS__;
if(!ids || ids.length!==2) throw Error("Expected two UART_TX labels");
for(const id of ids.slice(0,1)) {
 if(!await eda.sch_PrimitiveWire.modify(id,{net:"TX_PROBE"})) throw Error("Label edit failed");
}
return {count:1,saved:await eda.sch_Document.save()};
"""

SYNC = """
const [page]=await eda.dmt_Schematic.getAllSchematicPagesInfo();
const imported=await eda.pcb_Document.importChanges(page.parentSchematicUuid,true);
const saved=await eda.pcb_Document.save();
return {imported,saved};
"""

WISH = "为室内温湿度传感器采集板提供 5V 输入，板框 100×90mm，2 层，使用 USB、I2C 和 UART。"


def netmap(components):
    return {(uid,part["props"]["Designator"],pin):attrs["net"]
            for uid,part in components.items() for pin,attrs in part["pinInfoMap"].items()}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--sync",action="store_true",help="Import and save in disposable export only")
    parser.add_argument("--evidence",type=Path,help="New directory for structured comparisons")
    args=parser.parse_args()
    if args.evidence:
        args.evidence.mkdir(parents=True,exist_ok=False)
    with tempfile.TemporaryDirectory(prefix="pcb-native-") as tmp:
        params=interpret(WISH)
        data=generate_project(params["category_id"],dict(name="Orchid-Logger",**params["params"]),WISH,out_root=tmp)
        root=Path(tmp)/"isolated"
        with zipfile.ZipFile(Path(data["project_dir"])/"review-HOLD.zip") as archive:
            archive.extractall(root)
        report=json.loads((root/"report/summary.json").read_text())
        expected=report["counts"]
        print("Expected",expected,"format",report["native_format"],flush=True)
        from server.readback import records
        source=root/"pcb/PCB1.epcb2"
        tracks=[]
        holes=[]
        def via_geometry(rows):
            return sorted((net,*(round(x*.0254,3) for x in pos)) for net,*pos in rows)
        pads={}
        refs={}
        for t,i,b in records(source):
            if t=="VIA":
                holes.append([b[k] for k in ("netName","centerX","centerY","holeDiameter","viaDiameter")])
            if t=="LINE":
                tracks.append([b[k] for k in ("netName","layerId","width","startX","startY","endX","endY")])
            if t=="ATTR" and b["key"]=="Designator" and b["parentId"]:
                refs[b["parentId"]]=b["value"]
            if t=="PAD_NET":
                _,uid,pin,_=json.loads(i)
                pads[uid,pin]=b["padNet"]
        baseline={(uid,refs[uid],pin):net for (uid,pin),net in pads.items()}
        electrical={k:v for k,v in baseline.items() if not k[1].startswith("TP")}
        findings=not report["native_format"] or not all(i.get("passed") for i in report["native_format"])
        for step in ("open","reopen"):
            path=root/"Project.eprj3"
            print(step,"PCB SHA256",digest(source),flush=True)
            opened=cli("open","--path",str(path))
            sid=opened["sessionId"]
            if Path(opened["path"]).resolve()!=path.resolve() or not opened["headless"]:
                raise RuntimeError("Wrong document/session")
            try:
                def invoke(code):
                    return cli("invoke","--session",sid,"--code",code)

                changed = unchanged = False
                stages=[step]
                if args.sync and step=="open":
                    stages.extend(["edited","after-import"])
                for stage in stages:
                    if stage=="edited":
                        wire_ids=[b["parentId"] for t,i,b in records(root/"sch/Schematic1/P1.esch2")
                                  if t=="ATTR" and b["key"]=="NET" and b["value"]=="UART_TX"]
                        edit=invoke(EDIT.replace("__WIRE_IDS__",json.dumps(wire_ids)))
                        print("Controlled schematic edit",edit,flush=True)
                        if not edit["saved"]:
                            raise RuntimeError("Schematic save failed")
                    if stage=="after-import":
                        if not changed or not unchanged:
                            raise RuntimeError("No controlled delta before import")
                        result=invoke(SYNC)
                        print("Import and save",result,flush=True)
                        findings |= not (result.get("imported") and result.get("saved"))
                    for _ in range(10):
                        time.sleep(2)
                        r=invoke(CODE)
                        if not r.get("loading"):
                            break
                    if r.get("loading"):
                        raise RuntimeError("Schematic page did not load")
                    r.update(invoke(CHECK))
                    if not all(isinstance(r[key],list) for key in ("erc","drc","diff")):
                        raise RuntimeError("Unexpected native check response")
                    sch,pcb=netmap(r["sch"]),netmap(r["pcb"])
                    rename=lambda d:{k:("TX_PROBE" if v=="UART_TX" and k[1].startswith("U") else v) for k,v in d.items()}
                    changed=sch==rename(electrical) and sch!=electrical
                    unchanged=pcb==baseline
                    target=args.sync and stage in ("after-import","reopen")
                    before=args.sync and stage=="edited"
                    print("Binding",r["linked"],"self comparison",len(r["selfDiff"]),
                          "SCH changed",changed,"PCB original",unchanged,
                          "PCB matches edit",pcb==rename(baseline),flush=True)
                    if stage=="open":
                        original_holes=sorted(r["holes"])
                    checks={"via_stability":sorted(r["holes"])==original_holes,"binding":r["linked"],"self":not r["selfDiff"],"geometry":geometry(r["tracks"])==geometry(tracks),
                            "schematic":changed if before or target else sch==electrical,"pcb":pcb==(rename(baseline) if target else baseline),
                            "count":r["schematic"]==expected["components"] and r["components"]==len(refs),
                            "vias":r["vias"]==expected["vias"] and via_geometry(r["holes"])==via_geometry(holes)}
                    print(stage,checks,"pins SCH/PCB",len(sch),len(pcb),"tracks",len(r["tracks"]),
                          "vias",r["vias"],"components",r["components"],flush=True)
                    if args.evidence:
                        details=dict(checks=checks,comparison=r["diff"],reverse=r["reverse"],
                                     drc=r["drc"],erc=r["erc"],tracks=r["tracks"],holes=r["holes"],
                                     sch=[[*k,v] for k,v in sorted(sch.items())],
                                     pcb=[[*k,v] for k,v in sorted(pcb.items())])
                        (args.evidence/(stage+".json")).write_text(json.dumps(details,ensure_ascii=False,indent=2))
                    for label,want,got in (("SCH",rename(electrical) if before or target else electrical,sch),("PCB",rename(baseline) if target else baseline,pcb)):
                        if want!=got:
                            print(label,"missing",sorted(want.items()-got.items()),"extra",sorted(got.items()-want.items()))
                    for issue in r["erc"]:
                        print("ERC",issue["rule"],[p["name"] for p in issue["primitives"]])
                    print("DRC groups",[(g["name"],[(i["name"],len(i["list"])) for i in g["list"]]) for g in r["drc"]],
                          "comparison",len(r["diff"]),"reverse",len(r["reverse"]),flush=True)
                    findings |= not all(checks.values()) or bool(r["drc"] or r["erc"] or r["diff"] or r["reverse"])
            finally:
                state=cli("session","close","--session",sid,"--destroy").get("status")
                print("session",state,flush=True)
                if state!="closed":
                    raise RuntimeError("CLI session cleanup failed")
        print("HOLD. No fabrication approval.")
        if findings:
            raise SystemExit("Native findings require review")


if __name__=="__main__":
    main()
