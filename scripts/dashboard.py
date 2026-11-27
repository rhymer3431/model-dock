"""ModelDock console: static assets plus the explicitly allowlisted ModelDock API."""
from pathlib import Path

import httpx
from starlette.applications import Starlette
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response, StreamingResponse
from starlette.routing import Route

from shared import PUBLIC

HERE = Path(__file__).parent
HOSTS = {"127.0.0.1:18081", "localhost:18081"}
SECURITY = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; media-src blob:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
}
API = {
    "/v1/manage/status": "GET", "/v1/manage/register": "POST", "/v1/manage/unregister": "POST",
    "/v1/manage/load": "POST", "/v1/manage/unload": "POST", "/v1/manage/apply": "POST",
    "/v1/models": "GET", "/v1/audio/voices": "GET", "/v1/chat/completions": "POST",
    "/v1/ocr": "POST", "/v1/audio/speech": "POST", "/v1/audio/transcriptions": "POST", "/readyz": "GET",
}


def failure(message, status):
    return JSONResponse({"error": {"message": message}}, status, headers=SECURITY)


def local(req):
    host = req.headers.get("host", "").lower()
    origin = req.headers.get("origin")
    return host in HOSTS and (origin is None or origin == "http://" + host)


async def page(req):
    if not local(req):
        return failure("Invalid console origin", 403)
    name, media = {
        "/": ("dashboard.html", "text/html"), "/app": ("dashboard.html", "text/html"),
        "/dashboard.css": ("dashboard.css", "text/css"),
        "/dashboard.js": ("dashboard.js", "text/javascript"),
    }[req.url.path]
    return FileResponse(HERE / name, media_type=media, headers=SECURITY)


async def health(req):
    if not local(req):
        return failure("Invalid console origin", 403)
    return JSONResponse({"service": "ModelDock", "ready": True}, headers=SECURITY)


async def forward(req: Request):
    if not local(req):
        return failure("Invalid console origin", 403)
    path = req.url.path
    if API.get(path) != req.method or req.url.query:
        return failure("Unknown ModelDock API route", 404)
    authorization = req.headers.get("authorization")
    if not authorization:
        return failure("API key required", 401)
    # Only the browser's explicit inference or management token is sent.
    # No private runtime token, arbitrary upstream, or credential injection.
    headers = {"Authorization": authorization, "Accept-Encoding": "identity"}
    if req.method == "POST" and req.headers.get("content-type"):
        headers["Content-Type"] = req.headers["content-type"]
    client = httpx.AsyncClient(base_url=PUBLIC, trust_env=False, timeout=httpx.Timeout(600, connect=5))
    try:
        upstream = await client.send(client.build_request(req.method, path, headers=headers,
            content=req.stream() if req.method == "POST" else None), stream=True)
    except httpx.HTTPError:
        await client.aclose()
        return failure("ModelDock API unavailable", 503)
    except BaseException:
        await client.aclose()
        raise

    async def relay():
        try:
            async for chunk in upstream.aiter_bytes():
                yield chunk
        finally:
            await upstream.aclose()
            await client.aclose()

    return StreamingResponse(relay(), status_code=upstream.status_code,
                             media_type=upstream.headers.get("content-type"), headers=SECURITY)


app = Starlette(routes=[Route(p, page, methods=["GET"]) for p in ("/", "/app", "/dashboard.css", "/dashboard.js")]
    + [Route("/healthz", health), Route("/{path:path}", forward, methods=["GET", "POST", "PUT", "DELETE", "PATCH"])])
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
