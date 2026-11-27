import json
import os
import secrets
import socket
import subprocess
import time
from pathlib import Path

import requests
import yaml

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / "models"
RUN = ROOT / "runtime"


class Llama:
    def __init__(self, model, draft, *, projector=None, settings=None, name="qwen3.8", log=None):
        cfg = settings or json.loads((ROOT / "configs/llama.json").read_text())
        self.name = name
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        self.url = f"http://127.0.0.1:{port}"
        self.http = requests.Session()
        self.http.trust_env = False
        key = secrets.token_hex(32)
        self.http.headers["Authorization"] = "Bearer " + key
        env = dict(os.environ, LLAMA_API_KEY=key, LLAMA_OFFLINE="1")
        args = [str(MODELS / cfg["binary"]), "-m", str(model), "--alias", name,
                "--host", "127.0.0.1", "--port", str(port), *cfg["args"]]
        if projector:
            args.extend(["--mmproj", str(projector)])
        if draft and cfg["draft_tokens"] and not projector:
            args.extend(["--spec-type", "draft-mtp", "-md", str(draft),
                         "--spec-draft-n-max", str(cfg["draft_tokens"]),
                         "--spec-draft-p-min", str(cfg["p_min"])])
        else:
            args.extend(["--spec-type", "none"])
        self.process = subprocess.Popen(args, env=env, stdin=subprocess.DEVNULL,
                                        stdout=log or subprocess.DEVNULL, stderr=subprocess.STDOUT,
                                        creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            until = time.monotonic() + 300
            while time.monotonic() < until:
                if self.process.poll() is not None:
                    raise RuntimeError(f"llama-server exited ({self.process.returncode})")
                try:
                    if self.http.get(self.url + "/health", timeout=2).ok:
                        break
                except requests.ConnectionError:
                    pass
                time.sleep(.25)
            else:
                raise TimeoutError("llama-server failed readiness")
        except BaseException:
            self.close()
            raise

    def close(self):
        self.process.terminate()
        self.process.wait(timeout=20)
        self.http.close()

