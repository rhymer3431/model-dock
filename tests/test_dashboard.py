import sys
import unittest
from pathlib import Path

import httpx

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import dashboard


class DashboardTest(unittest.IsolatedAsyncioTestCase):
    async def test_console_only_exposes_model_routes(self):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=dashboard.app),
                                     base_url="http://127.0.0.1:18081") as client:
            r = await client.get("/app")
            self.assertEqual(r.status_code,200)
            self.assertIn("ModelDock",r.text)
            self.assertIn("frame-ancestors 'none'",r.headers["content-security-policy"])
            for path in ("/api/chats","/api/agents","/api/skills","/backend/load"):
                self.assertEqual((await client.get(path,headers={"Authorization":"Bearer test"})).status_code,404)
            self.assertEqual((await client.get("/v1/manage/status")).status_code,401)
            self.assertEqual((await client.post("/v1/manage/register",headers={"Origin":"https://external.test"},json={})).status_code,403)


if __name__ == "__main__":
    unittest.main()
