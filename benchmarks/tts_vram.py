"""Read comparable per-process dedicated VRAM on Windows WDDM and device VRAM."""
import ctypes as ct
import os
import re
import statistics
import threading
import time
from ctypes import wintypes as win

MIB = 1024**2


class Value(ct.Structure):
    _fields_ = [("status", win.DWORD), ("bytes", ct.c_longlong)]


class Item(ct.Structure):
    _fields_ = [("name", win.LPWSTR), ("value", Value)]


class DeviceMemory(ct.Structure):
    _fields_ = [(name, ct.c_ulonglong) for name in ("total", "free", "used")]


class VramMonitor:
    def __init__(self):
        self.pdh = pdh = ct.WinDLL("pdh")
        self.query = win.HANDLE()
        self.counter = win.HANDLE()
        pdh.PdhOpenQueryW.argtypes = [win.LPCWSTR, ct.c_size_t, ct.POINTER(win.HANDLE)]
        pdh.PdhAddEnglishCounterW.argtypes = [win.HANDLE, win.LPCWSTR, ct.c_size_t, ct.POINTER(win.HANDLE)]
        pdh.PdhCollectQueryData.argtypes = [win.HANDLE]
        pdh.PdhCloseQuery.argtypes = [win.HANDLE]
        pdh.PdhGetFormattedCounterArrayW.argtypes = [
            win.HANDLE, win.DWORD, ct.POINTER(win.DWORD), ct.POINTER(win.DWORD), ct.c_void_p,
        ]
        if pdh.PdhOpenQueryW(None, 0, ct.byref(self.query)):
            raise RuntimeError("Cannot open Windows performance counters")
        if pdh.PdhAddEnglishCounterW(self.query, r"\GPU Process Memory(*)\Dedicated Usage", 0,
                                     ct.byref(self.counter)):
            raise RuntimeError("Cannot read Windows dedicated GPU memory counter")
        self.pid_prefix = re.compile(fr"^pid_{os.getpid()}_")
        self.nvml = nvml = ct.WinDLL("nvml.dll")
        self.device = ct.c_void_p()
        nvml.nvmlDeviceGetHandleByIndex_v2.argtypes = [ct.c_uint, ct.POINTER(ct.c_void_p)]
        nvml.nvmlDeviceGetMemoryInfo.argtypes = [ct.c_void_p, ct.POINTER(DeviceMemory)]
        if nvml.nvmlInit_v2() or nvml.nvmlDeviceGetHandleByIndex_v2(0, ct.byref(self.device)):
            raise RuntimeError("Cannot open NVIDIA GPU 0")
        self.lock = threading.Lock()
        self.phase = "baseline"
        self.samples = {}
        self.done = threading.Event()
        self.thread = threading.Thread(target=self._poll)
        self.thread.start()

    def _snapshot(self):
        pdh = self.pdh
        size, count = win.DWORD(), win.DWORD()
        dedicated = []
        if not pdh.PdhCollectQueryData(self.query):
            status = pdh.PdhGetFormattedCounterArrayW(self.counter, 0x400, ct.byref(size), ct.byref(count), None)
            if status & 0xffffffff == 0x800007d2 and size.value:
                buffer = ct.create_string_buffer(size.value)
                if not pdh.PdhGetFormattedCounterArrayW(
                    self.counter, 0x400, ct.byref(size), ct.byref(count), buffer
                ):
                    items = ct.cast(buffer, ct.POINTER(Item))
                    dedicated = [item.value.bytes for item in items[:count.value]
                                 if item.value.status in (0,1) and self.pid_prefix.match(item.name)]
        memory = DeviceMemory()
        status = self.nvml.nvmlDeviceGetMemoryInfo(self.device, ct.byref(memory))
        return (sum(dedicated) / MIB if dedicated else None,
                None if status else memory.used / MIB)

    def _poll(self):
        while not self.done.wait(0.025):
            with self.lock:
                self.samples.setdefault(self.phase, []).append(self._snapshot())

    def mark(self, phase):
        with self.lock:
            self.phase = phase

    def settle(self, phase, delay=0.4):
        self.mark(phase)
        time.sleep(delay)

    def close(self):
        self.done.set()
        self.thread.join()
        self.pdh.PdhCloseQuery(self.query)
        self.nvml.nvmlShutdown()

    def results(self):
        data = {}
        for phase, samples in self.samples.items():
            own = [x for x, _ in samples if x is not None]
            all_gpu = [x for _, x in samples if x is not None]
            data[phase] = dict(samples=len(samples),
                               process_dedicated_peak_mib=max(own, default=None),
                               device_peak_mib=max(all_gpu, default=None),
                               device_median_mib=statistics.median(all_gpu) if all_gpu else None)
        return data

