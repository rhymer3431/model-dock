import argparse
import json
import os
import secrets
import socket
import subprocess
import sys
import time

import psutil
import requests
import yaml
from shared import BASE, PUBLIC, ROOT, RUN, atomic, keys, models, voices, register_config, unregister_config, catalog_lock
from pathlib import Path

STATE = RUN / "processes.json"
HTTP = requests.Session()
HTTP.trust_env = False


def auth(key):
    return {"Authorization":"Bearer "+keys()[key]}


def setup():
    RUN.mkdir(parents=True,exist_ok=True)
    stored = keys() if (RUN / "keys.json").exists() else {}
    if any(k not in stored for k in ("inference","admin","management")):
        for k in ("inference","admin","management"):
            stored.setdefault(k,secrets.token_urlsafe(48))
        atomic(RUN/"keys.json",json.dumps(stored))
    models()
    voices()


def owned(record):
    try:
        proc = psutil.Process(record["pid"])
        if abs(proc.create_time()-record["created"])<.01 and os.path.normcase(proc.exe())==os.path.normcase(record["exe"]):
            return proc
    except psutil.NoSuchProcess:
        pass


def state():
    return json.loads(STATE.read_text()) if STATE.exists() else []


def stop():
    for rec in reversed(state()):
        proc = owned(rec)
        if proc:
            proc.terminate()
            proc.wait(20)
    STATE.unlink(missing_ok=True)


def spawn(args,name,env,records):
    with (RUN/(name+".log")).open("w",encoding="utf-8") as log:
        p = subprocess.Popen(args,cwd=RUN,env=env,stdin=subprocess.DEVNULL,stdout=log,
                             stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
    proc = psutil.Process(p.pid)
    records.append(dict(pid=p.pid,created=proc.create_time(),exe=proc.exe(),name=name))
    atomic(STATE,json.dumps(records))
    return p


def wait_ready(url,headers,p):
    until = time.monotonic()+90
    while time.monotonic()<until:
        if p.poll() is not None: raise RuntimeError(f"Process exited ({p.returncode}). See runtime logs.")
        try:
            if HTTP.get(url,headers=headers,timeout=2).ok: return
        except requests.RequestException: pass
        time.sleep(.25)
    raise TimeoutError("Startup readiness timeout")


def start_dashboard(records, env):
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        s.bind(("127.0.0.1",18081))
    dashboard=spawn([sys.executable,"-m","uvicorn","dashboard:app","--app-dir",str(ROOT/"scripts"),
                     "--host","127.0.0.1","--port","18081","--no-access-log"],"dashboard",env,records)
    try:
        wait_ready("http://127.0.0.1:18081/healthz",{},dashboard)
    except BaseException:
        dashboard.terminate()
        dashboard.wait(20)
        records.pop()
        atomic(STATE,json.dumps(records))
        raise


def server_options(mode, conf):
    if mode not in ("single","dynamic","resident"): raise ValueError("Invalid mode")
    queue_limit = int(conf.get("queue_limit",8))
    queue_timeout = int(conf.get("queue_timeout_seconds",180))
    if not 1 <= queue_limit <= 64 or not 1 <= queue_timeout <= 600:
        raise ValueError("Invalid queue settings")
    env=dict(os.environ,HF_HUB_OFFLINE="1",PYTHONUTF8="1",
             MODELDOCK_SERVING_MODE=mode,
             MODELDOCK_QUEUE_LIMIT=str(queue_limit),MODELDOCK_QUEUE_TIMEOUT=str(queue_timeout))
    args=[sys.executable,"-m","uvicorn","native_runtime:app","--app-dir",str(ROOT/"scripts"),
          "--host","127.0.0.1","--port","18080","--no-access-log"]
    return args,env


def start(mode=None):
    current=state()
    names={r["name"] for r in current}
    if current and all(owned(r) for r in current) and names in ({"engine","gateway"},{"engine","gateway","dashboard"}):
        if HTTP.get(PUBLIC+"/readyz",headers=auth("inference"),timeout=5).ok:
            if "dashboard" not in names:
                start_dashboard(current,dict(os.environ,PYTHONUTF8="1"))
            print("ModelDock Console: http://127.0.0.1:18081/app")
            return
    if current: stop()
    setup()
    for port in (8080,18080):
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
            s.bind(("127.0.0.1",port))
    conf=yaml.safe_load((ROOT/"configs/server.yaml").read_text())
    mode=mode or conf["mode"]
    args,env=server_options(mode,conf)
    with catalog_lock():
        config=models()
        voices()
        atomic(RUN/"models.yaml",yaml.safe_dump(list(config.values()),allow_unicode=True))
    records=[]
    try:
        api=spawn(args,"engine",env,records)
        wait_ready(BASE+"/readyz",auth("admin"),api)
        gateway=spawn([sys.executable,"-m","uvicorn","gateway:app","--app-dir",str(ROOT/"scripts"),
                       "--host","127.0.0.1","--port","8080","--no-access-log"],"gateway",env,records)
        wait_ready(PUBLIC+"/readyz",auth("inference"),gateway)
        actual=HTTP.get(PUBLIC+"/v1/models",headers=auth("inference"),timeout=10)
        actual.raise_for_status()
        if {m["id"] for m in actual.json()["data"]}!=set(config):
            raise RuntimeError("ModelDock did not register all model configs")
        start_dashboard(records,env)
    except BaseException:
        stop()
        raise
    print(f"ModelDock API ready at {PUBLIC}/v1 ({mode})")
    print("ModelDock Console: http://127.0.0.1:18081/app")


def status():
    print(json.dumps([{**rec,"running":bool(owned(rec))} for rec in state()],indent=2))
    if not state(): return
    for path in ("/v1/models","/v1/audio/voices"):
        r=HTTP.get(PUBLIC+path,headers=auth("inference"),timeout=10)
        r.raise_for_status()
        print(r.text)
    print(HTTP.get(BASE+"/system",headers=auth("admin"),timeout=5).text[:2000])
    print("Available RAM MiB:",psutil.virtual_memory().available//1048576)
    subprocess.run(["nvidia-smi","--query-gpu=name,memory.used,memory.free","--format=csv"],check=True)


def register(path):
    """Install a trusted local model configuration, without downloading or executing code."""
    config = yaml.safe_load(Path(path).read_text(encoding="utf-8-sig"))
    name = register_config(config)
    print(f"Registered {name}. Apply catalog changes to activate.")


def unregister(name):
    unregister_config(name)
    print(f"Unregistered {name}. Apply catalog changes to activate.")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("command",choices=["setup","start","stop","restart","status","register","unregister"])
    parser.add_argument("--mode",choices=["single","dynamic","resident"])
    parser.add_argument("--config")
    parser.add_argument("--model")
    args=parser.parse_args()
    # Serialize competing start/stop/setup invocations; Windows releases this lock on exit.
    import msvcrt
    RUN.mkdir(parents=True,exist_ok=True)
    with (RUN/"control.lock").open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        if args.command=="restart": stop()
        if args.command in ("start","restart"): start(args.mode)
        elif args.command=="register":
            if not args.config: parser.error("register requires --config")
            register(args.config)
        elif args.command=="unregister":
            if not args.model: parser.error("unregister requires --model")
            unregister(args.model)
        else: {"setup":setup,"stop":stop,"status":status}[args.command]()

