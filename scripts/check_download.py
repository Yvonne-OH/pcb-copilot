"""Check our own Playwright downloads, including the ZIP and the two UI BOM exports."""
import csv
import json
from pathlib import Path
import sys
import tempfile
import zipfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from server.readback import verify, verify_zip, require

def main():
    folder=Path(sys.argv[1])
    archive=folder/"review.zip"
    print("Manifest entries",verify_zip(archive))
    with tempfile.TemporaryDirectory() as tmp:
        with zipfile.ZipFile(archive) as z:
            z.extractall(tmp)
        root=Path(tmp)
        require((root/"production/REVIEW.md").is_file(),"制造说明")
        data=verify(root)
        report=json.loads((root/"report/summary.json").read_text())
        require(data==report["readback"] and report["verdict"]=="HOLD","报告")
        with (folder/"bom.csv").open(encoding="utf-8-sig") as fp:
            rows=list(csv.DictReader(fp))
        exported=json.loads((folder/"bom.json").read_text())
        require(len(rows)==len(exported["lines"]) and sum(int(i["Qty"]) for i in rows)==data["components"],"导出数量")
        require(exported["quoted_batch_fen"]==round(data["bom"]*100),"导出金额")
        require(all(r["Designator"]==l["original"]["Designator"] for r,l in zip(rows,exported["lines"])),"位号")
        print("Verified",data)

if __name__=="__main__":
    main()
