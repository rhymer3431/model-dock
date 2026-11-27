"""Bindings use the C declarations from the exact source that produced the DLL."""
import hashlib
import io
import os
import re
import wave
from collections import OrderedDict
from pathlib import Path

import cffi
import numpy as np

from llama import RUN, MODELS


class Omni:
    def __init__(self, model, codec):
        build = RUN / "omni-build"
        cuda = Path((RUN / "cuda-path.txt").read_text(encoding="utf-8-sig").strip())
        self.search = [os.add_dll_directory(str(p)) for p in (build, cuda / "bin")]
        header = (RUN / "omni/src/omnivoice.h").read_text()
        header = header[header.index("OV_API const char * ov_version"):header.rindex("#ifdef __cplusplus")]
        self.ffi = ffi = cffi.FFI()
        ffi.cdef(re.sub(r"//[^\n]*", "", header).replace("OV_API", ""))
        self.lib = lib = ffi.dlopen(str(build / "omnivoice.dll"))
        p = ffi.new("struct ov_init_params *")
        lib.ov_init_default_params(p)
        model_b, codec_b, device = [ffi.new("char[]", v.encode()) for v in (str(model), str(codec), "CUDA0")]
        p.model_path, p.codec_path, p.device, p.use_fa = model_b, codec_b, device, True
        self.ctx = lib.ov_init(p)
        if self.ctx == ffi.NULL:
            raise RuntimeError("OmniVoice CUDA initialization failed")
        self.refs = OrderedDict()

    def reference(self, path):
        wav = path.read_bytes()
        key = hashlib.sha256(wav).digest()
        if key in self.refs:
            self.refs.move_to_end(key)
            return self.refs[key]
        with wave.open(io.BytesIO(wav)) as w:
            if w.getsampwidth() != 2:
                raise ValueError("Reference requires 16-bit PCM WAV")
            x = np.frombuffer(w.readframes(w.getnframes()), "<i2").astype("float32")
            x = x.reshape(-1, w.getnchannels()).mean(axis=1) / 32768
            rate = w.getframerate()
            if rate != 24000:
                x = np.interp(np.arange(0, len(x), rate / 24000), np.arange(len(x)), x).astype("float32")
        ref = self.ffi.new("struct ov_voice_ref *")
        if self.lib.ov_extract_voice_ref(self.ctx, self.ffi.from_buffer("float[]", x), len(x), ref):
            raise ValueError("Reference encoding failed")
        if len(self.refs) >= 16:
            self.lib.ov_voice_ref_free(self.refs.popitem(last=False)[1])
        self.refs[key] = ref
        return ref

    def synth(self, req, active, chunk=None):
        ffi, lib = self.ffi, self.lib
        p = ffi.new("struct ov_tts_params *")
        lib.ov_tts_default_params(p)
        strings = [ffi.new("char[]", v.encode()) for v in
                   (req.text, req.language, req.instructions, req.params.get("ref_text", ""))]
        p.text, p.lang, p.instruct, p.ref_text = strings
        if req.voice:
            path = Path(req.voice).resolve()
            if not any(path.is_relative_to(root.resolve()) for root in
                       (RUN / "data/voice-profiles", MODELS / "voices")) or path.suffix.lower() != ".wav":
                raise ValueError("Expected a saved voice profile")
            if not req.params.get("ref_text", "").strip():
                raise ValueError("Reference transcript required")
            ref = self.reference(path)
            p.ref_audio_tokens, p.ref_T = ref.ref_codes, ref.ref_T
        cancel = ffi.callback("ov_cancel_cb", lambda _: not active())
        p.cancel = cancel
        def pcm(samples, count):
            values = np.frombuffer(ffi.buffer(samples, count * 4), "<f4")
            return (np.clip(values, -1, 1) * 32767).astype("<i2").tobytes()
        if chunk is not None:
            def emit(samples, count, _):
                if active():
                    chunk(pcm(samples, count))
                return active()
            callback = ffi.callback("ov_audio_chunk_cb", emit)
            p.on_chunk = callback
        out = ffi.new("struct ov_audio *")
        try:
            if lib.ov_synthesize(self.ctx, p, out):
                raise RuntimeError("OmniVoice synthesis failed")
            if chunk is None:
                return pcm(out.samples, out.n_samples)
        finally:
            lib.ov_audio_free(out)

    def close(self):
        for ref in self.refs.values():
            self.lib.ov_voice_ref_free(ref)
        self.lib.ov_free(self.ctx)

