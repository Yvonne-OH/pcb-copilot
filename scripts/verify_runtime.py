"""Offline integration checks. Uses throw-away local provider fixtures only."""
import json
import os
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path

def check():
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    workspace=Path(tempfile.mkdtemp(prefix="copilot-runtime-"))
    os.environ["PCB_COPILOT_HOME"]=str(workspace)
    from server import app, ai_client
    calls=[]
    secret="test-secret-never-store-in-run"
    class Fixture(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def do_POST(self):
            body=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path=="/v1/messages":
                calls.append([self.path,body["model"],self.headers.get("x-api-key")==secret])
            elif self.path=="/models/D:generateContent":
                calls.append([self.path,"D",self.headers.get("x-goog-api-key")==secret])
            else:
                calls.append([self.path,body["model"],self.headers.get("Authorization") == "Bearer " + secret if self.path != "/api/chat" else bool(self.headers.get("Authorization"))])
            reply={"message":{"content":"本地测试"},"choices":[{"message":{"content":"模拟审阅 "+secret}}]}
            reply["content"]=[{"type":"text","text":"模拟 "+secret}]
            reply["candidates"]=[{"content":{"parts":[{"text":"模拟 "+secret}]}}]
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(reply).encode())
    fake=ThreadingHTTPServer(("127.0.0.1",0),Fixture)
    base="http://127.0.0.1:"+str(fake.server_port)
    ai_client.PRESETS["ollama"]["base_url"]=base
    ai_client.PRESETS["custom"]["base_url"]=base+"/v1"
    os.environ["LLM_API_KEY"]=secret
    api=app.create_server(port=0)
    for server in (api,fake):
        threading.Thread(target=server.serve_forever,daemon=True).start()
    def call(path,post=None):
        url=f"http://127.0.0.1:{api.server_port}/api/"+path
        req=urllib.request.Request(url,data=None if post is None else json.dumps(post).encode(),
            headers={"Content-Type":"application/json"})
        with urllib.request.urlopen(req,timeout=15) as response:
            raw=response.read().decode()
            assert secret not in raw
            return json.loads(raw)
    call("config/ai",{"provider":"custom","base_url":base+"/v1","api_key":secret,"persist_key":True})
    assert (workspace/"config.json").stat().st_mode&0o777==0o600
    assert not app._merge_ai_cfg({"provider":"custom","base_url":base+"/other"}).get("api_key")
    assert not ai_client.resolve_config({"provider":"custom","base_url":base+"/other"})["has_key"]
    call("health")
    routes={role:("custom::A" if i%2==0 else "ollama::B") for i,role in enumerate(["architect","schematic","layout","router","bom","cam"])}
    data={"category_id":"power_board","params":{"name":"Trial","layers":2},"routes":routes,"use_ai":True}
    run=call("hw/runs",data)["run_id"]
    for _ in range(200):
        snap=call("hw/runs/"+run)["run"]
        if snap["status"]!="running":break
        time.sleep(.15)
    print("SIMULATED LOCAL ONLY",calls,flush=True)
    assert snap["status"]=="done" and len(calls)==6
    assert all(any(path==expected and model==tag and auth==secured for path,model,auth in calls)
               for expected,tag,secured in [("/api/chat","B",False),("/v1/chat/completions","A",True)])
    assert len([n for n in snap["nodes"].values() if n["metrics"].get("expert",{}).get("status")=="done"])==6
    assert all(secret.encode() not in p.read_bytes() for p in workspace.rglob("*") if p.is_file() and p.name!="config.json")
    for protocol,tag in [("anthropic","C"),("gemini","D")]:
        reply=ai_client.chat_completion([{"role":"user","content":"local fixture"}],"review",
                dict(provider="custom",protocol=protocol,base_url=base,model=tag,api_key=secret))
        assert "[redacted]" in reply["text"] and secret not in str(reply)
    assert calls[-2:]==[["/v1/messages","C",True],["/models/D:generateContent","D",True]]
    cfg=call("config/ai",{"provider":"ollama","clear_key":True})
    assert not cfg["saved_ai"]["has_saved_key"]
    print("PASS: 6 expert reviews, four local protocol fixtures (OpenAI, Ollama, Anthropic, Gemini), 0600, origin isolation, redaction, clear")
    api.shutdown(); fake.shutdown()
if __name__=="__main__":
    check()
