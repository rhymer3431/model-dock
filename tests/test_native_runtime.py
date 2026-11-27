import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import native_runtime as native


class FakeWorker:
    def __init__(self,name):
        self.name=name
        self.alive=False
        self.last_used=time.monotonic()
        self.closed=0

    async def start(self):
        self.alive=True

    async def close(self):
        self.closed+=1
        self.alive=False


class SchedulerTest(unittest.IsolatedAsyncioTestCase):
    def scheduler(self,mode="single",idle=10):
        s=native.Scheduler(mode,idle,.9,FakeWorker)
        s.catalog={"a":{"name":"a"},"b":{"name":"b"},"c":{"name":"c"}}
        return s

    async def test_single_reuse_and_switch(self):
        s=self.scheduler()
        a=await s.ensure("a")
        self.assertIs(await s.ensure("a"),a)
        b=await s.ensure("b")
        self.assertEqual(a.closed,1)
        self.assertEqual(s.workers,{"b":b})

    async def test_resident_and_idle(self):
        s=self.scheduler("resident")
        a=await s.ensure("a")
        b=await s.ensure("b")
        a.last_used-=30
        await s.sweep()
        self.assertEqual(a.closed,1)
        self.assertEqual(s.workers,{"b":b})

    async def test_dynamic_lru(self):
        s=self.scheduler("dynamic")
        with patch.object(native,"gpu_fraction",return_value=.1):
            a=await s.ensure("a")
            b=await s.ensure("b")
        a.last_used-=20
        with patch.object(native,"gpu_fraction",side_effect=[.95,.5]):
            c=await s.ensure("c")
        self.assertEqual(a.closed,1)
        self.assertEqual(s.workers,{"b":b,"c":c})

    async def test_hot_apply_preserves_unchanged_worker(self):
        s=self.scheduler("resident")
        a=await s.ensure("a")
        b=await s.ensure("b")
        from contextlib import nullcontext
        desired={"a":{"name":"a"},"c":{"name":"c"}}
        with tempfile.TemporaryDirectory() as folder:
            with patch.multiple(native,RUN=Path(folder),models=lambda:desired,catalog_lock=nullcontext):
                await s.activate()
                self.assertTrue((Path(folder)/"models.yaml").is_file())
        self.assertIs(s.workers["a"],a)
        self.assertEqual(b.closed,1)
        self.assertEqual(s.catalog,desired)

    async def test_crashed_worker_replaced(self):
        s=self.scheduler()
        a=await s.ensure("a")
        a.alive=False
        b=await s.ensure("a")
        self.assertIsNot(a,b)
        self.assertEqual(a.closed,1)

    def test_duration(self):
        self.assertEqual(native.seconds("10m"),600)
        self.assertEqual(native.seconds("0"),0)
        with self.assertRaises(ValueError):
            native.seconds("invalid")


if __name__=="__main__":
    unittest.main()
