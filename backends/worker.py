"""ModelDock's own authenticated worker protocol, with no LocalAI or protobuf."""
import argparse
import asyncio
import base64
import io
import json
import os
import queue
import secrets
import struct
import subprocess
import sys
import tempfile
import threading
import wave
from pathlib import Path
from types import SimpleNamespace

import anyio
import httpx
import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

from llama import Llama, ROOT, MODELS, RUN
sys.path.insert(0, str(ROOT / "scripts"))
from shared import active_models, voices, voice_reference

KEY = os.environ.pop("MODELDOCK_WORKER_KEY", "")
MODEL = ""
engine = None
lock = asyncio.Lock()


def error(message, status=500):
    return JSONResponse({"error": {"message": message}}, status)


def checkpoint(value, suffixes=(".gguf",)):
    path = (MODELS / value).resolve()
    if not path.is_relative_to(MODELS.resolve()) or path.suffix.lower() not in suffixes or not path.is_file():
        raise ValueError("Invalid checkpoint")
    return path


def open_engine(config):
    model = config["parameters"]["model"]
    kind = config["backend"]
    if kind in ("cloud-proxy", "llama.cpp"):
        draft = checkpoint(config["draft_model"]) if config.get("draft_model") else None
        projector = checkpoint(config["mmproj"]) if config.get("mmproj") else None
        return Llama(checkpoint(model), draft, projector=projector, name=config["name"], log=sys.stdout)
    if kind == "omnivoice-cpp":
        from omni import Omni
        opts = dict(v.split(":", 1) for v in config.get("options", []) if ":" in v)
        path = checkpoint(model)
        return Omni(path, checkpoint(path.parent / opts["tokenizer"]))
    if kind == "whisper":
        from whisper import Whisper
        return Whisper(checkpoint(model, (".gguf", ".bin")))
    raise ValueError("Unsupported backend")


async def health(req):
    if not authorized(req):
        return error("Unauthorized", 401)
    return JSONResponse({"ready": True, "loaded": engine is not None})


def authorized(req):
    return bool(KEY and secrets.compare_digest(req.headers.get("authorization", "").encode(), ("Bearer " + KEY).encode()))


async def load(req):
    global engine
    if not authorized(req):
        return error("Unauthorized", 401)
    async with lock:
        if engine is None:
            try:
                engine = await asyncio.to_thread(open_engine, active_models()[MODEL])
            except Exception as exc:
                print("Model load failed:", type(exc).__name__, str(exc), flush=True)
                return error("Model initialization failed", 503)
    return JSONResponse({"loaded": True})


async def chat(body):
    body = {k: v for k, v in body.items() if v is not None}
    body["model"] = engine.name
    client = httpx.AsyncClient(base_url=engine.url, headers={"Authorization": engine.http.headers["Authorization"]},
                               trust_env=False, timeout=httpx.Timeout(600, connect=5))
    try:
        r = await client.send(client.build_request("POST", "/v1/chat/completions", json=body), stream=True)
    except BaseException:
        await client.aclose()
        raise
    async def relay():
        try:
            async for block in r.aiter_bytes():
                yield block
        finally:
            with anyio.CancelScope(shield=True):
                try:
                    await r.aclose()
                    await client.aclose()
                finally:
                    lock.release()
    return StreamingResponse(relay(), status_code=r.status_code, media_type=r.headers.get("content-type"))


def wav_bytes(pcm):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
        w.writeframes(pcm)
    return buf.getvalue()


def speech_params(body):
    _, aliases = voices()
    voice = body.get("voice", "")
    path, transcript = ("", "")
    if voice:
        entry = aliases.get(voice.casefold())
        if not entry:
            raise ValueError("Unknown voice preset")
        path, transcript = voice_reference(entry)
    return SimpleNamespace(text=body["input"], language=body.get("language") or "",
                           instructions=body.get("instructions") or "", voice=str(path),
                           params={"ref_text": transcript})


async def speech(body):
    params = speech_params(body)
    if not body.get("stream"):
        pcm = await asyncio.to_thread(engine.synth, params, lambda: True)
        wav = wav_bytes(pcm)
        if body.get("response_format", "wav") == "mp3":
            mp3 = await asyncio.to_thread(subprocess.run,
                ["ffmpeg", "-nostdin", "-v", "error", "-f", "wav", "-i", "pipe:0", "-f", "mp3", "pipe:1"],
                input=wav, capture_output=True, check=True, timeout=120,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            return Response(mp3.stdout, media_type="audio/mpeg")
        return Response(wav, media_type="audio/wav")
    chunks = queue.Queue(maxsize=8)
    stopped = threading.Event()
    sentinel = object()

    def put(value):
        while not stopped.is_set():
            try:
                chunks.put(value, timeout=.2)
                return
            except queue.Full:
                pass

    def generate():
        try:
            engine.synth(params, lambda: not stopped.is_set(), put)
        except Exception as exc:
            put(exc)
        finally:
            put(sentinel)

    # Start before the streaming response is returned; cleanup waits for the
    # native callback to stop before releasing the inference lock.
    task = asyncio.create_task(asyncio.to_thread(generate))

    async def stream():
        try:
            yield struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 0xffffffff, b"WAVE", b"fmt ",
                              16, 1, 1, 24000, 48000, 2, 16, b"data", 0xffffffff)
            while True:
                try:
                    value = await asyncio.to_thread(chunks.get, True, .25)
                except queue.Empty:
                    if task.done():
                        break
                    continue
                if value is sentinel:
                    break
                if isinstance(value, Exception):
                    raise value
                yield value
        finally:
            stopped.set()
            with anyio.CancelScope(shield=True):
                try:
                    await asyncio.shield(task)
                finally:
                    lock.release()

    return StreamingResponse(stream(), media_type="audio/wav")


def subtitle_time(seconds, sep):
    ms = round(seconds * 1000)
    h, rest = divmod(ms, 3600000)
    m, rest = divmod(rest, 60000)
    s, ms = divmod(rest, 1000)
    return f"{h:02}:{m:02}:{s:02}{sep}{ms:03}"


def transcribe(body):
    raw = base64.b64decode(body["audio_b64"], validate=True)
    if not raw or len(raw) > 25 * 1024 * 1024:
        raise ValueError("Invalid audio size")
    fmt = body.get("response_format", "json")
    if fmt not in ("json", "verbose_json", "text", "srt", "vtt"):
        raise ValueError("Unsupported transcription format")
    temperature = float(body.get("temperature", 0))
    if not 0 <= temperature <= 1:
        raise ValueError("Invalid temperature")
    with tempfile.TemporaryDirectory(dir=RUN) as folder:
        source = Path(folder) / "upload"
        source.write_bytes(raw)
        params = SimpleNamespace(dst=str(source), language=body.get("language") or "",
                                 threads=4, temperature=temperature, prompt=body.get("prompt") or "",
                                 translate=False, diarize=False)
        result = engine.transcribe(params, lambda: True)
    # The original adapter uses nanoseconds; public API uses seconds.
    for segment in result["segments"]:
        segment["start"] /= 1e9
        segment["end"] /= 1e9
    if fmt == "text":
        return Response(result["text"], media_type="text/plain")
    if fmt in ("srt", "vtt"):
        sep = "," if fmt == "srt" else "."
        lines = ["WEBVTT\n"] if fmt == "vtt" else []
        for i, segment in enumerate(result["segments"], 1):
            start, end = (subtitle_time(segment[k], sep) for k in ("start", "end"))
            lines.append(f"{i}\n{start} --> {end}\n{segment['text'].strip()}\n")
        return Response("\n".join(lines), media_type="text/vtt" if fmt == "vtt" else "text/plain")
    return JSONResponse(result)


async def infer(req: Request):
    if not authorized(req):
        return error("Unauthorized", 401)
    if engine is None:
        return error("Model not loaded", 503)
    await lock.acquire()
    streaming = False
    try:
        body = await req.json()
        if body.get("model") != MODEL:
            return error("Wrong model", 400)
        path = req.url.path
        if path == "/v1/chat/completions" and isinstance(engine, Llama):
            result = await chat(body)
        elif path == "/v1/audio/speech" and engine.__class__.__name__ == "Omni":
            result = await speech(body)
        elif path == "/v1/audio/transcriptions" and engine.__class__.__name__ == "Whisper":
            result = await asyncio.to_thread(transcribe, body)
        else:
            return error("Unsupported model capability", 400)
        streaming = isinstance(result, StreamingResponse)
        return result
    except (ValueError, TypeError, KeyError) as exc:
        return error(str(exc), 400)
    except Exception as exc:
        print("Inference failed:", type(exc).__name__, str(exc), flush=True)
        return error("Backend inference failed", 502)
    finally:
        if not streaming:
            lock.release()


app = Starlette(routes=[Route("/health", health), Route("/load", load, methods=["POST"])] +
    [Route(p, infer, methods=["POST"]) for p in
     ("/v1/chat/completions", "/v1/audio/speech", "/v1/audio/transcriptions")])

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--model", required=True)
    args = parser.parse_args()
    MODEL = args.model
    if not KEY:
        raise SystemExit("Missing worker authentication")
    uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False)
