"""Start/reuse this checkout only. Never replace an unrelated listener."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
import urllib.request
import webbrowser

args=argparse.ArgumentParser()
args.add_argument("--port",type=int,default=8787)
args.add_argument("--project",default="")
args.add_argument("--no-open",action="store_true")
args.add_argument("--restart",action="store_true")
opts=args.parse_args()
root=Path(__file__).resolve().parents[1]
home=Path(os.environ["PCB_COPILOT_HOME"]).resolve()
home.mkdir(mode=0o700,parents=True,exist_ok=True)
lock=(home/"local.lock").open("a")
fcntl.flock(lock,fcntl.LOCK_EX)
url=f"http://127.0.0.1:{opts.port}"
def health():
    try:
        with urllib.request.urlopen(url+"/api/health",timeout=2) as r:
            return json.load(r)
    except Exception:
        return {}

data=health()
if data and (data.get("checkout")!=str(root) or data.get("storage")!=str(home)):
    sys.exit(f"{opts.port} 已被其他服务使用。请确认原服务或使用 --port 指定其他端口。")
pidfile=home/f"local-{opts.port}.pid"
if data and opts.restart:
    if not pidfile.exists() or pidfile.read_text()!=str(data.get("pid")) or data["pid"]<=1:
        sys.exit("当前服务不由此启动入口管理，拒绝停止。")
    for api in ("runs","hw/runs"):
        with urllib.request.urlopen(url+"/api/"+api,timeout=5) as f:
            if any(r["status"]=="running" for r in json.load(f)["runs"]):
                sys.exit("有任务进行中，请等待完成或从工作台取消。")
    os.kill(data["pid"],signal.SIGTERM)
    for _ in range(60):
        if not health():
            break
        time.sleep(.1)
    data={}
if not data:
    with (home/"service.log").open("a") as log:
        proc=subprocess.Popen([sys.executable,"-m","server","--no-open","--port",str(opts.port),"--project",opts.project],
            cwd=root,start_new_session=True,stdin=subprocess.DEVNULL,stdout=log,stderr=log)
    for _ in range(100):
        if proc.poll() is not None:
            break
        data=health()
        if data.get("pid")==proc.pid:
            break
        time.sleep(.15)
    if data.get("pid")!=proc.pid:
        sys.exit(f"启动失败，请查看 {home/'service.log'}")
    pidfile.write_text(str(proc.pid))
print(url, data["version"], data["active_project"])
if not opts.no_open:
    webbrowser.open(url)
