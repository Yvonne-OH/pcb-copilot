"""Exercise every current template and its exported archive without provider calls."""
import json
from pathlib import Path
import sys
import tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from server.hw_catalog import CATEGORY_INDEX
from server.hw_generator import generate_project
from server.readback import verify_zip

def main():
    if len(CATEGORY_INDEX) < 13:
        raise SystemExit("Expected at least 13 hardware templates")
    failures=[]
    with tempfile.TemporaryDirectory() as home:
        for key in CATEGORY_INDEX:
            try:
                result=generate_project(key,dict(name=key,layers=2),out_root=home)
                root=Path(result["project_dir"])
                report=json.loads((root/"report/summary.json").read_text())
                print(key,report["readback"],"files",verify_zip(root/"review-HOLD.zip"),
                      "review",[k for k,v in report["gates"].items() if not v],flush=True)
                required = {"erc_pass", "envelope_no_overlap", "routing_complete", "cam_opens_zero",
                            "cam_shorts_zero", "cam_pad_coverage", "cam_gap_pass", "bom_cost_ok"}
                if (report["verdict"]!="HOLD" or not required.issubset(report["gates"])
                        or not all(v is True for v in report["gates"].values())):
                    failures.append(key)
            except Exception as e:
                print(key,type(e).__name__,str(e),flush=True)
                failures.append(key)
    if failures:
        raise SystemExit("Generation failed: "+str(failures))

if __name__=="__main__":
    main()
