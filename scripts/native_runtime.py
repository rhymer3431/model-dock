"""ModelDock native inference runtime and model lifecycle scheduler.

Only the public gateway may call this private HTTP service. Model workers are
owned by dedicated process jobs and never accept arbitrary backend commands.
"""
import asyncio
import contextlib
import os
import re
import secrets
import socket
import subprocess
import sys
import time
from contextlib import asynccontextmanager

import anyio
import httpx
import yaml
from starlette.applications import Starlette
from starlette.responses import JSONResponse, StreamingResponse
from starlette.routing import Route

from process_job import ProcessJob
from shared import ROOT, RUN, keys, active_models, models, catalog_lock, atomic

AUTH = keys()["admin"]
MODE = os.environ.get("MODELDOCK_SERVING_MODE", "single")


def error(message, status=503):
    return JSONResponse({"error": {"message": message}}, status)


def seconds(value):
    match = re.fullmatch(r"(\d+(?:\.\d+)?)(ms|s|m|h)?", str(value))
    if not match:
        raise ValueError("Invalid idle timeout")
    return float(match[1]) * {None: 1, "ms": .001, "s": 1, "m": 60, "h": 3600}[match[2]]


def gpu_fraction():
    """Device-wide usage, not a prediction of a model's VRAM requirements."""
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,memory.total",
                            "--format=csv,noheader,nounits"], capture_output=True, text=True,
                           check=True, timeout=3, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return max(int(a) / int(b) for a, b in
                   (line.split(",") for line in r.stdout.strip().splitlines()) if int(b) > 0)
    except (ValueError, OSError, subprocess.SubprocessError):
        return None


class Worker:
    def __init__(self, model):
        self.model = model
        self.last_used = time.monotonic()
        self.job = None
        self.client = None

    @property
    def alive(self):
        return self.job is not None and self.job.process.poll() is None

    async def start(self):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        token = secrets.token_urlsafe(32)
        env = dict(os.environ, MODELDOCK_WORKER_KEY=token, PYTHONUTF8="1", HF_HUB_OFFLINE="1")
        # Workers have only their own credential, not the private or public keys.
        for key in ("LOCALAI_API_KEY", "LOCALAI_MANAGEMENT_KEY", "MODELDOCK_API_KEY", "MODELDOCK_MANAGEMENT_KEY"):
            env.pop(key, None)
        self.client = httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", trust_env=False,
                                       headers={"Authorization": "Bearer " + token},
                                       timeout=httpx.Timeout(600, connect=3))
        try:
            logs = RUN / "workers"
            logs.mkdir(exist_ok=True)
            with (logs / (self.model + ".log")).open("w", encoding="utf-8") as log:
                self.job = ProcessJob([sys.executable, str(ROOT / "backends/worker.py"),
                                       "--model", self.model, "--port", str(port)], env=env, log=log)
            deadline = time.monotonic() + 25
            while time.monotonic() < deadline:
                if not self.alive:
                    raise RuntimeError("Backend worker exited")
                try:
                    r = await self.client.get("/health", timeout=2)
                    if r.is_success and r.json().get("ready"):
                        break
                except (httpx.HTTPError, ValueError):
                    pass
                await asyncio.sleep(.15)
            else:
                raise TimeoutError("Backend worker startup timeout")
            r = await self.client.post("/load", timeout=360)
            r.raise_for_status()
            if not r.json().get("loaded"):
                raise RuntimeError("Backend did not load")
            self.last_used = time.monotonic()
        except BaseException:
            with anyio.CancelScope(shield=True):
                await self.close()
            raise

    async def close(self):
        # Stop the entire tree first, including a native call in progress.
        if self.job:
            job = self.job
            await asyncio.to_thread(job.close)
            self.job = None
        if self.client:
            await self.client.aclose()
            self.client = None


class Scheduler:
    def __init__(self, mode, idle, threshold, worker_factory=Worker):
        if mode not in ("single", "dynamic", "resident"):
            raise ValueError("Unknown serving mode")
        if idle < 0 or not 0 < threshold <= 1:
            raise ValueError("Invalid scheduler settings")
        self.mode = mode
        self.idle = idle
        self.threshold = threshold
        self.worker_factory = worker_factory
        self.workers = {}
        self.lock = asyncio.Lock()
        self.catalog = {}

    async def evict(self, model):
        worker = self.workers.get(model)
        if worker is not None:
            await worker.close()
            del self.workers[model]

    async def sweep(self, idle=True):
        for name, worker in list(self.workers.items()):
            if not worker.alive or (idle and self.idle and time.monotonic() - worker.last_used >= self.idle):
                await self.evict(name)

    async def ensure(self, name):
        # Caller holds the scheduler lock for the full request, including streams.
        if name not in self.catalog:
            raise KeyError(name)
        await self.sweep(idle=False)
        if name in self.workers:
            self.workers[name].last_used = time.monotonic()
            return self.workers[name]
        if self.mode == "single":
            for other in list(self.workers):
                await self.evict(other)
        elif self.mode == "dynamic":
            while self.workers:
                fraction = await asyncio.to_thread(gpu_fraction)
                if fraction is None or fraction < self.threshold:
                    break
                await self.evict(min(self.workers, key=lambda k: self.workers[k].last_used))
        worker = self.worker_factory(name)
        try:
            await worker.start()
        except Exception:
            # If the allocation failed, dynamic mode may reclaim other idle
            # workers and retry once. Never evict unrelated processes.
            if self.mode != "dynamic" or not self.workers:
                raise
            for other in list(self.workers):
                await self.evict(other)
            worker = self.worker_factory(name)
            await worker.start()
        self.workers[name] = worker
        return worker

    async def activate(self):
        # Validate desired catalog before changing any workers. Keep unchanged
        # workers and atomically publish the new manifest only after cleanup.
        with catalog_lock():
            desired = models()
            changed = {k for k in self.catalog if self.catalog[k] != desired.get(k)}
            for name in changed:
                await self.evict(name)
            atomic(RUN / "models.yaml", yaml.safe_dump(list(desired.values()), allow_unicode=True))
            self.catalog = desired

    async def watchdog(self):
        while True:
            await asyncio.sleep(2)
            if not self.lock.locked():
                async with self.lock:
                    try:
                        await self.sweep()
                    except Exception as exc:
                        print("Watchdog:", type(exc).__name__, str(exc), flush=True)

    async def close(self):
        for name in list(self.workers):
            await self.evict(name)


@asynccontextmanager
async def lifespan(app):
    conf = yaml.safe_load((ROOT / "configs/server.yaml").read_text())
    scheduler = Scheduler(MODE, seconds(conf["idle_timeout"]), float(conf["dynamic_threshold"]))
    scheduler.catalog = active_models()
    app.state.scheduler = scheduler
    task = asyncio.create_task(scheduler.watchdog())
    try:
        yield
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        await scheduler.close()


async def route(req):
    if not secrets.compare_digest(req.headers.get("authorization", "").encode(), ("Bearer " + AUTH).encode()):
        return error("Unauthorized", 401)
    scheduler = req.app.state.scheduler
    path = req.url.path
    if path == "/readyz":
        return JSONResponse({"ready": True, "engine": "modeldock-native"})
    if path == "/v1/models":
        return JSONResponse({"object": "list", "data": [{"id": k, "object": "model"} for k in scheduler.catalog]})
    if path == "/system":
        return JSONResponse({"engine": "modeldock-native", "mode": scheduler.mode,
                             "loaded_models": [{"id": k, "pid": v.job.process.pid}
                                               for k, v in scheduler.workers.items() if v.alive]})
    if path == "/catalog/apply":
        if scheduler.lock.locked():
            return error("Runtime busy", 409)
        async with scheduler.lock:
            try:
                await scheduler.activate()
                return JSONResponse({"success": True, "restart_required": False})
            except (OSError, ValueError, KeyError, TypeError) as exc:
                print("Catalog apply failed:", str(exc), flush=True)
                return error("Catalog activation failed", 409)
    try:
        body = await req.json()
        name = body["model"]
        if not isinstance(name, str) or name not in scheduler.catalog:
            return error("Unknown model", 400)
    except (ValueError, KeyError, TypeError):
        return error("Invalid request", 400)
    if path in ("/backend/load", "/backend/shutdown"):
        async with scheduler.lock:
            try:
                if path.endswith("/load"):
                    await scheduler.ensure(name)
                else:
                    await scheduler.evict(name)
                return JSONResponse({"success": True})
            except Exception as exc:
                print("Lifecycle failed:", type(exc).__name__, str(exc), flush=True)
                return error("Model lifecycle operation failed")
    await scheduler.lock.acquire()
    worker = None
    upstream = None
    try:
        worker = await scheduler.ensure(name)
        upstream = await worker.client.send(worker.client.build_request("POST", path, json=body), stream=True)
    except BaseException as exc:
        with anyio.CancelScope(shield=True):
            try:
                if worker is not None:
                    await scheduler.evict(name)
            finally:
                scheduler.lock.release()
        if isinstance(exc, asyncio.CancelledError):
            raise
        print("Backend request failed:", type(exc).__name__, str(exc), flush=True)
        return error("Model unavailable. Check runtime/workers logs.")
    async def relay():
        completed = False
        try:
            async for chunk in upstream.aiter_bytes():
                yield chunk
            completed = True
        finally:
            with anyio.CancelScope(shield=True):
                try:
                    await upstream.aclose()
                    if not completed:
                        # A disconnected stream must not leave a busy GPU worker
                        # running after the scheduler releases its lease.
                        await scheduler.evict(name)
                    else:
                        worker.last_used = time.monotonic()
                finally:
                    scheduler.lock.release()
    return StreamingResponse(relay(), status_code=upstream.status_code,
                             media_type=upstream.headers.get("content-type"))


app = Starlette(lifespan=lifespan, routes=[Route(p, route, methods=[method])
    for method, p in (("GET", "/readyz"), ("GET", "/system"), ("GET", "/v1/models"),
                      ("POST", "/backend/load"), ("POST", "/backend/shutdown"),
                      ("POST", "/catalog/apply"), ("POST", "/v1/chat/completions"),
                      ("POST", "/v1/audio/speech"), ("POST", "/v1/audio/transcriptions"))])
