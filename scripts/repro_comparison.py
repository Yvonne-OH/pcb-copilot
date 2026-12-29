"""Opt-in EDA Pro two-resistor control. No model calls. Exits nonzero on a discrepancy."""
import json
from pathlib import Path
import shutil
import tempfile
import time
from contextlib import contextmanager
from native_review import cli

SEED = Path(__file__).resolve().parents[1]/"samples/demo-sensor-board"
CREATE = """
const board=await eda.dmt_Board.createBoard();
if(!board || board!=="Board2") throw Error("Expected a fresh Board2");
await eda.dmt_Schematic.createSchematic(board);
await eda.dmt_Pcb.createPcb(board);
return board;
"""
BOARD = """
const board=await eda.dmt_Board.getBoardInfo("Board2");
const page=(await eda.dmt_Schematic.getAllSchematicPagesInfo())
    .find(p=>p.parentSchematicUuid===board.schematic.uuid);
async function activate(uuid){
    const e=eda.dmt_EditorControl,t=await e.openDocument(uuid);
    if(!t||!await e.waitForDocumentReady(t)||!await e.activateDocument(t)) throw Error("Activation failed");
}
"""
WIRE = BOARD + """
await activate(page.uuid);
const devices=await eda.lib_Device.search("C25744",undefined,undefined,undefined,10,1);
const device=devices.find(d=>d.supplierId==="C25744" &&
    d.name==="0402WGF1002TCE");
if(!device) throw Error("No exact public C25744 match");
for(const x of [0,200]){
    const c=await eda.sch_PrimitiveComponent.create(device,x,0);
    const pins=await eda.sch_PrimitiveComponent.getAllPinsByPrimitiveId(c.getState_PrimitiveId());
    if(pins.length!==2) throw Error("Expected two resistor pins");
    for(const pin of pins){
        const px=pin.getState_X(),py=pin.getState_Y();
        await eda.sch_PrimitiveWire.create([px,py,px+(px>x?30:-30),py],"TEST"+pin.getState_PinNumber());
    }
}
if(!await eda.sch_Document.save()) throw Error("Schematic save failed");
await activate(board.pcb.uuid);
return {imported:await eda.pcb_Document.importChanges(board.schematic.uuid,true),
        saved:await eda.pcb_Document.save()};
"""
CHECK = BOARD + """
function summary(raw){
    return Object.values(JSON.parse(raw).components).map(c=>[
        c.props.Designator,c.props["Supplier Part"],c.pinInfoMap["1"].net,c.pinInfoMap["2"].net
    ]).sort();
}
await activate(page.uuid);
const sch=summary(await eda.sch_Netlist.getNetlist());
const erc=(await eda.sch_Drc.check(true,false,true)).map(e=>e.rule);
await activate(board.pcb.uuid);
const pcb=summary(await eda.pcb_Net.getNetlist());
const diff=await eda.sys_Tool.netlistComparison(board.schematic.uuid,board.pcb.uuid);
return {sch,pcb,erc,diff};
"""


@contextmanager
def isolated(project):
    opened=cli("open","--path",str(project))
    if not opened["headless"] or Path(opened["path"]).resolve()!=project.resolve():
        raise RuntimeError("Unexpected session")
    sid=opened["sessionId"]
    try:
        def run(code):
            return cli("invoke","--session",sid,"--code",code)
        for _ in range(10):
            time.sleep(2)
            if run("return (await eda.dmt_Schematic.getAllSchematicPagesInfo())?.length||0"):
                break
        else:
            raise RuntimeError("Timed out opening project")
        yield run
    finally:
        status=cli("session","close","--session",sid,"--destroy")["status"]
        print("session",status,flush=True)
        if status!="closed":
            raise RuntimeError("Session cleanup failed")


def reproduce(root):
    if any(p.is_symlink() for p in SEED.rglob("*")):
        raise ValueError("Unexpected symlink in seed")
    shutil.copytree(SEED,root)
    project=root/"Project.eprj3"
    with isolated(project) as run:
        print("Created",run(CREATE),flush=True)
    with isolated(project) as run:
        result=run(WIRE)
        print("Import",json.dumps(result),flush=True)
        if result!={"imported":True,"saved":True}:
            raise RuntimeError("No native import/save")
    with isolated(project) as run:
        data=run(CHECK)
        print("Reopened",json.dumps(data,ensure_ascii=False),flush=True)
        expected=[[ref,"C25744","TEST1","TEST2"] for ref in ("R1","R2")]
        if data["sch"]!=expected or data["pcb"]!=expected or data["erc"]:
            raise RuntimeError("Invalid control")
        if not isinstance(data["diff"],list):
            raise RuntimeError("Unexpected comparison response")
        return data["diff"]


if __name__=="__main__":
    with tempfile.TemporaryDirectory(prefix="pcb-pair-") as temp:
        if reproduce(Path(temp)/"control"):
            raise SystemExit("Native cross-document comparison disagrees with direct pin maps")
