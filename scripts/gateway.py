"""Public inference allowlist. The upstream admin credential stays on the host."""
import asyncio
import base64
import binascii
import json
import os
import secrets
import subprocess
from email import policy
from email.parser import BytesParser

import anyio
import httpx
import psutil
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, StreamingResponse
from starlette.routing import Route
from shared import BASE, keys, active_models, voices, models, register_config, unregister_config, build_model_config

KEYS = keys()
HTTP = httpx.AsyncClient(base_url=BASE, trust_env=False, timeout=600,
                         headers={"Authorization":"Bearer "+KEYS["admin"]})
gate = asyncio.Lock()
waiting = 0
applying = False
CHAT = {"model","messages","stream","stream_options","temperature","top_p","max_tokens","max_completion_tokens",
        "seed","stop","tools","tool_choice","response_format","frequency_penalty","presence_penalty",
        "parallel_tool_calls","reasoning_effort"}
SPEECH = {"model","input","voice","response_format","stream","language","instructions"}
MANAGEMENT = {"/v1/manage/status","/v1/manage/load","/v1/manage/unload",
              "/v1/manage/register","/v1/manage/unregister","/v1/manage/apply"}
MAX_IMAGE = 8 * 1024 * 1024
MAX_AUDIO = 25 * 1024 * 1024
QUEUE_LIMIT = int(os.environ.get("MODELDOCK_QUEUE_LIMIT","8"))
QUEUE_TIMEOUT = int(os.environ.get("MODELDOCK_QUEUE_TIMEOUT","180"))


def error(status, message):
    return JSONResponse({"error":{"message":message,"type":"invalid_request_error","code":status}},status)


async def bounded_body(req, limit):
    raw = bytearray()
    async for block in req.stream():
        raw.extend(block)
        if len(raw) > limit:
            raise OverflowError
    return bytes(raw)


def image_url(value):
    """Only accept inline PNG or JPEG; never ask a backend to fetch a URL."""
    if not isinstance(value, str):
        raise ValueError("Invalid image")
    for prefix, signature in (("data:image/png;base64,", b"\x89PNG\r\n\x1a\n"),
                              ("data:image/jpeg;base64,", b"\xff\xd8\xff")):
        if value.startswith(prefix):
            data = base64.b64decode(value[len(prefix):], validate=True)
            if 0 < len(data) <= MAX_IMAGE and data.startswith(signature):
                return value
    raise ValueError("Expected inline PNG/JPEG image")


def validate_messages(messages, vision):
    if not isinstance(messages, list) or not messages:
        raise ValueError("Messages required")
    images = 0
    for message in messages:
        if not isinstance(message, dict) or message.keys()-{"role","content","name","tool_calls","tool_call_id"}:
            raise ValueError("Invalid message")
        content = message.get("content", "")
        if isinstance(content, (str, type(None))):
            continue
        if not vision or not isinstance(content, list) or not content:
            raise ValueError("This model accepts text messages")
        for part in content:
            if not isinstance(part, dict):
                raise ValueError("Invalid content part")
            if part.get("type") == "text" and set(part) == {"type","text"} and isinstance(part["text"], str):
                continue
            if part.get("type") == "image_url" and set(part) == {"type","image_url"}:
                item = part["image_url"]
                if not isinstance(item, dict) or item.keys()-{"url","detail"} or item.get("detail","auto") not in {"auto","low","high"}:
                    raise ValueError("Invalid image")
                image_url(item["url"])
                images += 1
                if images > 4:
                    raise ValueError("At most four images per request")
                continue
            raise ValueError("Unsupported content part")


def transcription_parts(content_type, raw):
    if not content_type.startswith("multipart/form-data;") or "\r" in content_type or "\n" in content_type:
        raise ValueError("Expected multipart/form-data")
    msg = BytesParser(policy=policy.default).parsebytes(
        b"Content-Type: " + content_type.encode("ascii") + b"\r\nMIME-Version: 1.0\r\n\r\n" + raw)
    if not msg.is_multipart() or msg.defects:
        raise ValueError("Invalid multipart")
    fields, files = {}, {}
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        payload = part.get_payload(decode=True)
        if name == "file" and name not in files and part.get_filename() and payload:
            # Do not forward a client-supplied filesystem path.
            filename = part.get_filename().replace("\\","/").rsplit("/",1)[-1]
            if not filename or len(payload) > MAX_AUDIO:
                raise ValueError("Invalid audio file")
            files[name] = (filename, payload, part.get_content_type())
        elif name in {"model","language","prompt","response_format","temperature"} and name not in fields and not part.get_filename() and payload is not None:
            fields[name] = payload.decode("utf-8")
        else:
            raise ValueError("Unsupported or duplicate multipart field")
    if not files or "model" not in fields:
        raise ValueError("Model and audio file required")
    return fields, files


async def acquire():
    global waiting
    if applying:
        return error(503,"Model catalog activation is in progress")
    if waiting >= QUEUE_LIMIT:
        return error(429,"Inference queue full")
    waiting += 1
    try:
        await asyncio.wait_for(gate.acquire(),timeout=QUEUE_TIMEOUT)
    except TimeoutError:
        return error(503,"Inference queue timeout")
    finally:
        waiting -= 1
    return None


def gpu_status():
    try:
        result = subprocess.run(["nvidia-smi","--query-gpu=name,memory.total,memory.used,memory.free",
                                 "--format=csv,noheader,nounits"],capture_output=True,text=True,timeout=3,
                                check=True,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        rows = [line.rsplit(",",3) for line in result.stdout.strip().splitlines()]
        return [{"name":r[0].strip(),"total_mib":int(r[1]),"used_mib":int(r[2]),"free_mib":int(r[3])} for r in rows]
    except (OSError,subprocess.SubprocessError,ValueError,IndexError):
        return []


async def manage(req, catalog):
    global applying
    path = req.url.path
    if path.endswith("/status"):
        try:
            r = await HTTP.get("/system")
            r.raise_for_status()
            system = r.json()
            loaded = {v["id"] for v in system.get("loaded_models",[])}
        except (httpx.HTTPError, ValueError, KeyError):
            return error(503,"ModelDock runtime status unavailable")
        try:
            staged = models()
            pending = {"add":sorted(set(staged)-set(catalog)),"remove":sorted(set(catalog)-set(staged)),
                       "update":sorted(k for k in staged.keys() & catalog.keys() if staged[k] != catalog[k])}
        except (OSError,ValueError,KeyError):
            pending = None
        gpu = await asyncio.to_thread(gpu_status)
        return JSONResponse({"mode":os.environ.get("MODELDOCK_SERVING_MODE","unknown"),"engine":system.get("engine","unknown"),
            "busy":gate.locked(),"queued":waiting,"queue_limit":QUEUE_LIMIT,"queue_timeout_seconds":QUEUE_TIMEOUT,
            "available_ram_mib":psutil.virtual_memory().available//1048576,"gpu":gpu,"pending":pending,
            "models":[{"id":k,"capabilities":v.get("known_usecases",[]),"loaded":k in loaded,
                       "backend":v.get("backend"),"checkpoint":v.get("parameters",{}).get("model")} for k,v in catalog.items()],
            "staged_models":[{"id":k,"capabilities":v.get("known_usecases",[]),
                       "backend":v.get("backend"),"checkpoint":v.get("parameters",{}).get("model")}
                       for k,v in staged.items()] if pending is not None else []})
    if path.endswith("/apply"):
        try:
            if json.loads(await bounded_body(req,4096)) != {}:
                return error(400,"Expected an empty JSON object")
        except OverflowError:
            return error(413,"Request too large")
        except (ValueError,TypeError):
            return error(400,"Expected an empty JSON object")
        if applying or gate.locked() or waiting:
            return error(409,"Inference is active or queued")
        await gate.acquire()
        applying = True
        try:
            # Native hot activation keeps unchanged model workers alive.
            task=asyncio.create_task(HTTP.post("/catalog/apply",json={}))
            try:
                response=await asyncio.shield(task)
            except asyncio.CancelledError:
                await task
                raise
            if not response.is_success:
                return error(response.status_code,"Catalog activation failed. Check runtime/engine.log.")
            return JSONResponse({"success":True,"restart_required":False})
        except (OSError,httpx.HTTPError):
            return error(503,"Catalog activation failed")
        finally:
            applying = False
            gate.release()
    if path.endswith(("/register","/unregister")):
        try:
            body = json.loads(await bounded_body(req,16384))
            if applying:
                return error(409,"Catalog activation is in progress")
            if path.endswith("/register"):
                name = register_config(build_model_config(body))
            else:
                if not isinstance(body,dict) or set(body)!={"model"}: raise ValueError
                name = body["model"]
                unregister_config(name)
            return JSONResponse({"model":name,"restart_required":False,"apply_required":True},status_code=202)
        except OverflowError:
            return error(413,"Request too large")
        except (ValueError,TypeError,KeyError):
            return error(400,"Invalid model registration or missing local files")
        except OSError:
            return error(409,"Model catalog is busy or unavailable")
    try:
        body = json.loads(await bounded_body(req, 4096))
        if not isinstance(body,dict) or set(body)!={"model"} or body["model"] not in catalog:
            raise ValueError
    except (ValueError, TypeError, KeyError):
        return error(400,"Expected a registered model")
    except OverflowError:
        return error(413,"Request too large")
    # Do not interrupt an ongoing inference or jump ahead of queued requests.
    if gate.locked() or waiting:
        return error(409,"Inference is active or queued")
    await gate.acquire()
    try:
        if active_models().get(body["model"]) != catalog[body["model"]]:
            return error(409,"Model catalog changed. Refresh and retry.")
        target = "/backend/load" if path.endswith("/load") else "/backend/shutdown"
        r = await HTTP.post(target,json=body)
        if not r.is_success:
            return error(r.status_code,"ModelDock model operation failed")
        return JSONResponse({"model":body["model"],"action":"load" if path.endswith("/load") else "unload","success":True})
    except httpx.HTTPError:
        return error(503,"ModelDock runtime unavailable")
    finally:
        gate.release()


async def api(req: Request):
    auth = req.headers.get("authorization","").encode()
    path = req.url.path
    key = "management" if path in MANAGEMENT else "inference"
    if not KEYS.get(key) or not secrets.compare_digest(auth, ("Bearer "+KEYS[key]).encode()):
        return error(401,"Invalid API key")
    if applying:
        return error(503,"Model catalog activation is in progress")
    if path == "/readyz":
        try:
            r = await HTTP.get("/readyz")
            return JSONResponse({"ready":r.is_success,"engine":"modeldock-native"},status_code=r.status_code)
        except httpx.HTTPError:
            return error(503,"ModelDock runtime unavailable")
    catalog = active_models()
    if path in MANAGEMENT:
        return await manage(req,catalog)
    if path == "/v1/models":
        r = await HTTP.get(path)
        if not r.is_success: return error(503,"ModelDock model list unavailable")
        actual = {m["id"] for m in r.json()["data"]}
        return JSONResponse({"object":"list","data":[{"id":k,"object":"model","owned_by":"local",
            "capabilities":v.get("known_usecases",[])} for k,v in catalog.items() if k in actual]})
    saved, aliases = voices()
    if path == "/v1/audio/voices":
        entries = [{k:v for k,v in item.items() if k in {"id","name","aliases","language","gender","description"}}
                   | {"models":[k for k,v in catalog.items() if "tts" in v.get("known_usecases",[])],"default":item["id"]==saved.get("default")}
                   for item in saved["voices"]]
        return JSONResponse({"data":entries})
    try:
        is_audio = path.endswith("/transcriptions")
        raw = await bounded_body(req, MAX_AUDIO + 65536 if is_audio else 16*1024*1024)
        if is_audio:
            body, files = transcription_parts(req.headers.get("content-type",""),raw)
        else:
            body = json.loads(raw)
        if not isinstance(body,dict): raise ValueError
        model = catalog[body["model"]]
        if is_audio:
            if "transcript" not in model.get("known_usecases",[]):
                return error(400,"Unsupported transcription model")
            body["audio_b64"] = base64.b64encode(files["file"][1]).decode("ascii")
        elif path.endswith("/ocr"):
            if "vision" not in model.get("known_usecases",[]) or body.keys()-{"model","image"}:
                return error(400,"OCR requires a registered vision model")
            body = {"model":body["model"],"messages":[{"role":"user","content":[
                {"type":"text","text":"Transcribe all visible text verbatim in reading order. Preserve line breaks. Do not infer missing text or add commentary."},
                {"type":"image_url","image_url":{"url":image_url(body["image"])}}]}],"stream":False,"temperature":0}
        elif path.endswith("/speech"):
            if "tts" not in model.get("known_usecases",[]) or body.keys()-SPEECH:
                return error(400,"Unsupported speech model or parameters")
            if not isinstance(body.get("input"),str) or not body["input"].strip():
                return error(400,"Speech input required")
            if body.get("response_format","wav") not in ("wav","mp3") or (body.get("stream") and body.get("response_format","wav")!="wav"):
                return error(400,"Streaming requires WAV. Buffered formats are WAV and MP3.")
            voice = body.get("voice") or saved.get("default")
            if voice:
                entry = aliases.get(voice.casefold())
                if not entry: return error(404,"Unknown voice preset")
                body["voice"] = entry["id"]
        else:
            if "chat" not in model.get("known_usecases",[]) or body.keys()-CHAT:
                return error(400,"Unsupported chat model or parameters")
            validate_messages(body["messages"],"vision" in model.get("known_usecases",[]))
            if len(raw)>1024*1024 and "vision" not in model.get("known_usecases",[]):
                return error(413,"Text request exceeds 1 MiB")
    except OverflowError:
        return error(413,"Request too large")
    except (ValueError,TypeError,KeyError,AttributeError,binascii.Error):
        return error(400,"Invalid model or request")
    rejected = await acquire()
    if rejected: return rejected
    try:
        if active_models().get(body["model"]) != model:
            gate.release()
            return error(409,"Model catalog changed. Retry with the current model list.")
        target = "/v1/chat/completions" if path.endswith("/ocr") else path
        upstream = await HTTP.send(HTTP.build_request("POST",target,json=body),stream=True)
        if not upstream.is_success:
            try:
                await upstream.aread()
            finally:
                await upstream.aclose()
            gate.release()
            return error(upstream.status_code,"ModelDock could not complete the request. Check model status or worker logs.")
    except httpx.HTTPError:
        gate.release()
        return error(503,"ModelDock runtime unavailable")
    except BaseException:
        gate.release()
        raise
    if path.endswith("/ocr"):
        try:
            await upstream.aread()
            content = upstream.json()["choices"][0]["message"]["content"]
            if not isinstance(content,str): raise ValueError
            return JSONResponse({"model":body["model"],"text":content})
        except (httpx.HTTPError,ValueError,KeyError,IndexError,TypeError):
            return error(502,"Invalid OCR response from model")
        finally:
            await upstream.aclose()
            gate.release()
    async def relay():
        try:
            async for block in upstream.aiter_bytes(): yield block
        finally:
            with anyio.CancelScope(shield=True):
                try:
                    await upstream.aclose()
                finally:
                    gate.release()
    return StreamingResponse(relay(),media_type=upstream.headers.get("content-type"))


app = Starlette(routes=[Route(path,api,methods=[method]) for method,path in (
    ("GET","/readyz"),("GET","/v1/models"),("GET","/v1/audio/voices"),("POST","/v1/audio/speech"),
    ("POST","/v1/chat/completions"),("POST","/v1/ocr"),("POST","/v1/audio/transcriptions"),
    ("GET","/v1/manage/status"),("POST","/v1/manage/load"),("POST","/v1/manage/unload"),
    ("POST","/v1/manage/register"),("POST","/v1/manage/unregister"),("POST","/v1/manage/apply"))])

