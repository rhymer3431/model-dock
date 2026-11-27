"""Run on an idle inference service. VRAM includes other GPU applications."""
import json
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backends"))
from llama import Llama, MODELS, RUN, yaml

config = yaml.safe_load((ROOT / "configs/models/qwen3.8.yaml").read_text())
settings = json.loads((ROOT / "configs/llama.json").read_text())
report = []
for n in (0, 2, 3, 4, 6):
    settings["draft_tokens"] = n
    samples = []
    stop = threading.Event()
    def monitor():
        while not stop.is_set():
            value = subprocess.check_output(["nvidia-smi", "--query-gpu=memory.used",
                "--format=csv,noheader,nounits","-i","0"], text=True)
            samples.append(int(value.strip()))
            stop.wait(.4)
    thread = threading.Thread(target=monitor)
    thread.start()
    engine = None
    try:
        start = time.perf_counter()
        with (RUN / f"bench-{n}.log").open("w") as log:
            engine = Llama(MODELS / config["parameters"]["model"], MODELS / config["draft_model"],
                           settings=settings, log=log)
        load = time.perf_counter() - start
        rows = []
        for i in range(4):
            body = {"model":"qwen3.8","messages":[{"role":"user","content":"Explain the water cycle in detail."}],
                    "stream":True,"temperature":0,"seed":42,"max_tokens":32,"cache_prompt":False,
                    "stream_options":{"include_usage":True}}
            start = time.perf_counter()
            first = None
            timings = {}
            with engine.http.post(engine.url+"/v1/chat/completions",json=body,stream=True,timeout=180) as response:
                response.raise_for_status()
                for line in response.iter_lines(chunk_size=1):
                    if not line.startswith(b"data: {"):
                        continue
                    event = json.loads(line[6:])
                    choices = event.get("choices") or []
                    if first is None and choices and choices[0]["delta"].get("content"):
                        first = time.perf_counter()-start
                    timings.update(event.get("timings") or {})
            rows.append(dict(warmup=i==0,total_s=time.perf_counter()-start,ttft_s=first,timings=timings))
        times = sorted(item["total_s"] for item in rows[1:])
        report.append(dict(draft=n,load_s=load,rows=rows,p50_s=statistics.median(times),
                           p95_nearest_rank_s=times[-1],peak_device_mib=max(samples)))
    finally:
        stop.set()
        thread.join()
        if engine: engine.close()
    (ROOT/"benchmarks/llm.json").write_text(json.dumps(report,indent=2))
    print("finished",n,flush=True)


