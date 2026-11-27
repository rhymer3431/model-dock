"""Run each engine in its own Windows process with the same reference and workload."""
import argparse
import hashlib
import json
import math
import os
import platform
import statistics
import subprocess
import sys
import time
import wave
from pathlib import Path

from tts_vram import VramMonitor

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / "runtime"
WORK = RUN / "tts-bench"
REFERENCE = WORK / "reference.wav"
REFERENCE_TEXT = "오늘 아침에는 따뜻한 차를 마시고 천천히 산책을 했습니다."
TEXT = "해가 저물 무렵, 우리는 강가에 앉아 조용히 흐르는 물소리를 들었습니다."
LANGUAGE = "ko"
STEPS = 32
DURATION = 6.0
SEED = 42
WARMUPS = 3
REPEATS = 10


class CppEngine:
    def __init__(self):
        from omni import Omni

        model = ROOT / "models/tts"
        self.core = Omni(model / "omnivoice-base-Q8_0.gguf", model / "omnivoice-tokenizer-Q8_0.gguf")
        self.ffi = ffi = self.core.ffi
        self.lib = lib = self.core.lib
        self.identification = dict(version=ffi.string(lib.ov_version()).decode(), device="CUDA0",
                                   precision="Q8_0 model + Q8_0 codec", attention="Flash Attention", cuda_graphs=True)
        self.text = [ffi.new("char[]", v.encode()) for v in (TEXT, LANGUAGE, REFERENCE_TEXT)]

    def prepare(self):
        ref = self.core.reference(REFERENCE)
        self.identification["reference_frames"] = ref.ref_T
        self.identification["target_frames"] = self.lib.ov_duration_sec_to_tokens(self.core.ctx, DURATION)
        return ref

    def synthesize(self, ref):
        ffi, lib = self.ffi, self.lib
        p = ffi.new("struct ov_tts_params *")
        lib.ov_tts_default_params(p)
        p.text, p.lang, p.ref_text = self.text
        p.mg_num_step, p.mg_seed = STEPS, SEED
        p.ref_audio_tokens, p.ref_T = ref.ref_codes, ref.ref_T
        p.T_override = lib.ov_duration_sec_to_tokens(self.core.ctx, DURATION)
        out = ffi.new("struct ov_audio *")
        try:
            if lib.ov_synthesize(self.core.ctx, p, out):
                raise RuntimeError(ffi.string(lib.ov_last_error()).decode())
            if out.n_samples <= 0:
                raise RuntimeError("No audio produced")
            return bytes(ffi.buffer(out.samples, out.n_samples * 4)), out.sample_rate
        finally:
            lib.ov_audio_free(out)

    def close(self):
        self.core.close()


class TorchEngine:
    def __init__(self):
        import torch
        from omnivoice import OmniVoice
        import transformers

        self.torch = torch
        torch.cuda.manual_seed_all(SEED)
        if not torch.cuda.is_available() or torch.cuda.get_device_capability() != (12,0):
            raise RuntimeError("Expected RTX 5070 Ti CUDA device")
        self.model = OmniVoice.from_pretrained(str(WORK / "pytorch"), device_map="cuda:0",
                                              dtype=torch.float16, attn_implementation="sdpa",
                                              local_files_only=True)
        self.model.eval()
        if any(p.device.type != "cuda" for p in self.model.parameters()):
            raise RuntimeError("PyTorch backbone and codec must both be on CUDA")
        torch.cuda.synchronize()
        self.identification = dict(version=torch.__version__, transformers=transformers.__version__,
                                   device=str(self.model.device),
                                   attention=self.model.llm.config._attn_implementation,
                                   model_revision="3fc979d1cd72492cd679c5ac2611e0d7ac047ba1",
                                   target_frames=int(DURATION * self.model.audio_tokenizer.config.frame_rate),
                                   backbone_dtype=str(self.model.dtype),
                                   codec_dtype=str(self.model.audio_tokenizer.dtype),
                                   cuda=torch.version.cuda)

    def prepare(self):
        with self.torch.inference_mode():
            ref = self.model.create_voice_clone_prompt(ref_audio=str(REFERENCE), ref_text=REFERENCE_TEXT)
        self.torch.cuda.synchronize()
        self.identification["reference_frames"] = ref.ref_audio_tokens.shape[-1]
        return ref

    def synthesize(self, ref):
        torch = self.torch
        torch.manual_seed(SEED)
        with torch.inference_mode():
            audio = self.model.generate(text=TEXT, language=LANGUAGE, voice_clone_prompt=ref,
                                        duration=DURATION, num_step=STEPS)[0]
        torch.cuda.synchronize()
        if not audio.size:
            raise RuntimeError("No audio produced")
        return audio.astype("<f4", copy=False).tobytes(), self.model.sampling_rate

    def close(self):
        self.model = None


def main(kind):
    assert sys.platform == "win32"
    if not REFERENCE.is_file():
        raise RuntimeError("Create the benchmark reference WAV first")
    # Import bindings outside the model initialization timer in both workers.
    if kind == "pytorch":
        os.environ["HF_HUB_OFFLINE"] = "1"
        sys.path[:0] = [str(WORK / "python-deps"), str(RUN / "omnivoice-pytorch")]
        from omnivoice import OmniVoice
    else:
        sys.path.insert(0, str(ROOT / "backends"))
        from omni import Omni
    monitor = VramMonitor()
    engine = None
    try:
        monitor.settle("baseline", 1)
        monitor.mark("load")
        start = time.perf_counter()
        engine = (CppEngine if kind == "cpp" else TorchEngine)()
        load = time.perf_counter() - start
        monitor.settle("resident")
        monitor.mark("reference")
        start = time.perf_counter()
        ref = engine.prepare()
        reference = time.perf_counter() - start
        monitor.settle("reference")
        monitor.mark("first_synthesis")
        warmup, samples = [], []
        for i in range(WARMUPS + REPEATS):
            phase = "first_synthesis" if i == 0 else ("warmup" if i < WARMUPS else "warm_synthesis")
            monitor.mark(phase)
            start = time.perf_counter()
            raw, sample_rate = engine.synthesize(ref)
            elapsed = time.perf_counter() - start
            audio_seconds = len(raw) / 4 / sample_rate
            (warmup if i < WARMUPS else samples).append(dict(seconds=elapsed, audio_seconds=audio_seconds,
                                                           rtf=elapsed / audio_seconds))
        monitor.settle("post_synthesis")
        import numpy as np
        audio = np.frombuffer(raw, "<f4")
        if not np.isfinite(audio).all() or np.max(np.abs(audio)) < .01:
            raise RuntimeError("Invalid generated audio")
        with wave.open(str(WORK / f"{kind}.wav"), "wb") as out:
            out.setparams((1, 2, sample_rate, 0, "NONE", ""))
            out.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
        monitor.close()
        timings = sorted(row["seconds"] for row in samples)
        result = dict(
            runtime=platform.platform(), engine=kind, identification=engine.identification,
            nvidia_gpu=subprocess.check_output(["nvidia-smi", "-i", "0",
                "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader"], text=True).strip(),
            reference_sha256=hashlib.sha256(REFERENCE.read_bytes()).hexdigest(), reference_text=REFERENCE_TEXT,
            text=TEXT, language=LANGUAGE, steps=STEPS, seed=SEED, target_seconds=DURATION,
            source_commit=subprocess.check_output(
                ["git", "-C", str(RUN / ("omni" if kind == "cpp" else "omnivoice-pytorch")), "rev-parse", "HEAD"],
                text=True).strip(),
            load_seconds=load, encode_reference_seconds=reference,
            warmup=warmup, samples=samples, p50_seconds=statistics.median(timings),
            p95_nearest_rank_seconds=timings[math.ceil(.95 * len(timings)) - 1],
            median_rtf=statistics.median(row["rtf"] for row in samples),
            vram=monitor.results(),
        )
        if kind == "pytorch":
            result["torch_allocator"] = dict(peak_allocated_mib=engine.torch.cuda.max_memory_allocated()/2**20,
                                             peak_reserved_mib=engine.torch.cuda.max_memory_reserved()/2**20)
        (WORK / f"{kind}.json").write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
        print(f"{kind} P50 {result['p50_seconds']:.3f}s RTF {result['median_rtf']:.3f}", flush=True)
    finally:
        if monitor.thread.is_alive():
            monitor.close()
        if engine:
            engine.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=("cpp","pytorch"))
    main(parser.parse_args().engine)

