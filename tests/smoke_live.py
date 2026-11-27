"""Run explicit, sequential live API checks without printing credentials."""
import argparse
import base64
import json
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from shared import keys, PUBLIC


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--image",type=Path)
    p.add_argument("--vision-model",default="qwen3-vl-2b")
    p.add_argument("--audio",type=Path)
    p.add_argument("--llm",action="store_true")
    p.add_argument("--tts",action="store_true")
    args = p.parse_args()
    s = requests.Session()
    s.trust_env = False
    s.headers["Authorization"] = "Bearer " + keys()["inference"]
    m = requests.Session()
    m.trust_env = False
    m.headers["Authorization"] = "Bearer " + keys()["management"]
    failures = []
    def call(label,method,path,session=s,**kwargs):
        start = time.perf_counter()
        try:
            r = session.request(method,PUBLIC+path,timeout=600,**kwargs)
            r.raise_for_status()
            content = r.json() if "json" in r.headers.get("content-type","") else {"bytes":len(r.content)}
            print(label,round(time.perf_counter()-start,3),"seconds",json.dumps(content,ensure_ascii=False),flush=True)
            return content
        except (requests.RequestException,ValueError) as exc:
            response = getattr(exc,"response",None)
            print(label,"FAILED",str(exc),response.text[:500] if response is not None else "",flush=True)
            failures.append(label)
    call("models","GET","/v1/models")
    call("status","GET","/v1/manage/status",session=m)
    assert s.get(PUBLIC+"/v1/manage/status",timeout=10).status_code==401
    if args.image:
        url = "data:image/png;base64,"+base64.b64encode(args.image.read_bytes()).decode()
        call("vision","POST","/v1/chat/completions",json={"model":args.vision_model,"messages":[{"role":"user","content":[{"type":"text","text":"Read the text in this image."},{"type":"image_url","image_url":{"url":url}}]}],"max_tokens":64,"temperature":0})
        call("ocr","POST","/v1/ocr",json={"model":args.vision_model,"image":url})
    if args.audio:
        with args.audio.open("rb") as audio:
            call("stt","POST","/v1/audio/transcriptions",data={"model":"whisper-small","language":"ko"},files={"file":(args.audio.name,audio,"audio/wav")})
    if args.tts:
        call("tts","POST","/v1/audio/speech",json={"model":"omnivoice","input":"Hello from the local AI server.","voice":"","response_format":"wav"})
    if args.llm:
        call("llm","POST","/v1/chat/completions",json={"model":"qwen3.8","messages":[{"role":"user","content":"Reply with the single word ready."}],"max_tokens":8,"temperature":0})
    call("final status","GET","/v1/manage/status",session=m)
    if failures:
        raise SystemExit("Failed live checks: "+", ".join(failures))


if __name__=="__main__":
    main()
