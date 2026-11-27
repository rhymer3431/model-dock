import asyncio
import base64
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import gateway


PNG = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n").decode()
CATALOG = {"text":{"known_usecases":["chat"]},
           "vision":{"known_usecases":["chat","vision"]},
           "whisper":{"known_usecases":["transcript"]}}


class GatewayTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.original = gateway.HTTP
        self.upstream_calls = []
        def handler(req):
            self.upstream_calls.append(req)
            if req.url.path == "/system":
                return httpx.Response(200,json={"loaded_models":[{"id":"text"}]})
            if req.url.path == "/v1/chat/completions":
                return httpx.Response(200,json={"choices":[{"message":{"content":"hello"}}]})
            return httpx.Response(200,json={"text":"hello"})
        gateway.HTTP = httpx.AsyncClient(base_url="http://test",transport=httpx.MockTransport(handler))
        gateway.gate = asyncio.Lock()
        gateway.waiting = 0
        gateway.applying = False
        self.context = patch.multiple(gateway,KEYS={"inference":"infer","management":"manage"},
                                     active_models=lambda:CATALOG,voices=lambda:({"voices":[]},{}))
        self.context.start()
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway.app),base_url="http://test")

    async def asyncTearDown(self):
        await self.client.aclose()
        await gateway.HTTP.aclose()
        gateway.HTTP = self.original
        self.context.stop()

    def headers(self,key="infer"):
        return {"Authorization":"Bearer "+key}

    async def test_management_isolation_and_load(self):
        path = "/v1/manage/status"
        self.assertEqual((await self.client.get(path,headers=self.headers())).status_code,401)
        result = await self.client.get(path,headers=self.headers("manage"))
        self.assertEqual(result.status_code,200)
        self.assertTrue(result.json()["models"][0]["loaded"])
        result = await self.client.post("/v1/manage/load",json={"model":"text"},headers=self.headers("manage"))
        self.assertEqual(result.status_code,200)
        self.assertEqual(self.upstream_calls[-1].url.path,"/backend/load")
        self.assertEqual((await self.client.get("/v1/models",headers=self.headers("manage"))).status_code,401)

    async def test_management_does_not_interrupt(self):
        await gateway.gate.acquire()
        try:
            r = await self.client.post("/v1/manage/unload",json={"model":"text"},headers=self.headers("manage"))
            self.assertEqual(r.status_code,409)
            r = await self.client.post("/v1/manage/apply",json={},headers=self.headers("manage"))
            self.assertEqual(r.status_code,409)
        finally:
            gateway.gate.release()

    async def test_activation_isolation(self):
        r = await self.client.post("/v1/manage/apply",json={},headers=self.headers())
        self.assertEqual(r.status_code,401)
        r = await self.client.post("/v1/manage/apply",json={"mode":"shell"},headers=self.headers("manage"))
        self.assertEqual(r.status_code,400)
        gateway.applying = True
        try:
            r = await self.client.get("/v1/models",headers=self.headers())
            self.assertEqual(r.status_code,503)
        finally:
            gateway.applying = False

    async def test_vision_and_ocr(self):
        msg = [{"role":"user","content":[{"type":"image_url","image_url":{"url":PNG}}]}]
        for name,status in (("text",400),("vision",200)):
            r = await self.client.post("/v1/chat/completions",json={"model":name,"messages":msg},headers=self.headers())
            self.assertEqual(r.status_code,status)
        r = await self.client.post("/v1/ocr",json={"model":"vision","image":PNG},headers=self.headers())
        self.assertEqual(r.json(),{"model":"vision","text":"hello"})
        r = await self.client.post("/v1/ocr",json={"model":"vision","image":"http://127.0.0.1/private"},headers=self.headers())
        self.assertEqual(r.status_code,400)
        self.assertFalse(gateway.gate.locked())

    async def test_audio_upload(self):
        r = await self.client.post("/v1/audio/transcriptions",data={"model":"whisper"},
                                   files={"file":("audio.wav",b"RIFFdata","audio/wav")},headers=self.headers())
        self.assertEqual(r.status_code,200)
        self.assertEqual(self.upstream_calls[-1].url.path,"/v1/audio/transcriptions")
        r = await self.client.post("/v1/audio/transcriptions",data={"model":"text"},
                                   files={"file":("audio.wav",b"RIFFdata","audio/wav")},headers=self.headers())
        self.assertEqual(r.status_code,400)


if __name__ == "__main__":
    unittest.main()
