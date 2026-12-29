"""Generate a standalone example in a new folder. Never replace an existing project."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from server.hw_generator import generate_project

if __name__=="__main__":
    if len(sys.argv)!=2:
        raise SystemExit("Usage: python3 scripts/generate_sample.py OUTPUT_DIRECTORY")
    result=generate_project('sensor_hub',dict(name="Demo_Sensor",board_length=100,board_width=90,layers=2),
                            "温湿度采集，USB、UART、I2C",out_root=sys.argv[1])
    print(result["project_dir"],result["summary"]["readback"])
