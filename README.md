# ModelDock

Unified local AI model serving for Windows. ModelDock directly manages
llama.cpp, OmniVoice.cpp and whisper.cpp using its own inference runtime. The public
inference API is at `http://127.0.0.1:8080/v1`; the minimal white model console
is at `http://127.0.0.1:18081/app`. The private runtime stays at
`127.0.0.1:18080` and exposes only authenticated model lifecycle and inference routes.
LocalAI, its executable, protobuf and gRPC adapters are not required by the
active runtime. Existing downloads remain on disk for reference; the legacy
adapter in `backends/server.py` is not started.

## Models

| Model ID | Capability | Engine |
| --- | --- | --- |
| qwen3.8 | Text chat, image analysis, OCR | llama.cpp, IQ3_M + MTP + FP16 projector |
| omnivoice | TTS, voice cloning | omnivoice.cpp, CUDA |
| qwen3-vl-2b | Image analysis, OCR, text chat | llama.cpp, Q4_K_M + Q8_0 projector |
| whisper-small | Multilingual STT | whisper.cpp CPU, Small Q5_1 |

The first two are built-in model configurations; the latter two are optional
local registrations. OCR is a VLM transcription task, not a dedicated document
layout engine. Images must be inline PNG/JPEG data URLs; video files should be
sampled into frames by the caller.

## Start

Use PowerShell in the repository root. Existing checkpoints and llama.cpp
executables must be in the paths specified in `configs/models` and
`configs/llama.json`.

```powershell
.\scripts\setup.ps1
.\scripts\start.ps1
. .\scripts\use-env.ps1
.\scripts\status.ps1
```

Setup installs the pinned Qwen3.8 FP16 vision projector (about 928 MB).
For existing installations, run
`runtime\venv\Scripts\python.exe scripts\install-extra-models.py --qwen38-vision-only`
before starting or applying the updated model configuration. The existing text
and MTP GGUF files are reused. The installed llama.cpp build must support MTP
with multimodal input (verified with b10435 / 9e40df63b). Older builds may require
an upgrade or a text-only / vision-only configuration.

Install optional models with pinned SHA-256 verified downloads (about 1.75 GB):

```powershell
.\runtime\venv\Scripts\python.exe .\scripts\install-extra-models.py
.\runtime\venv\Scripts\python.exe .\scripts\control.py register --config .\examples\qwen3-vl-2b.yaml
.\runtime\venv\Scripts\python.exe .\scripts\control.py register --config .\examples\whisper-model.yaml
.\scripts\restart.ps1
```

Register only once for each model ID. Use Models → Apply changes in the
console (or POST /v1/manage/apply with the management key) to activate a staged
catalog while idle. No engine restart is needed; only removed or changed workers
are unloaded. Unchanged model workers, gateway and console remain running.
A full host restart is also supported. Removal only deletes
the registration, including default configurations (which are marked disabled);
checkpoint files are never deleted. To restore a default model, register its
original YAML via the CLI. Model files and credentials are excluded from Git.
FFmpeg on PATH is required for the whisper.cpp adapter and MP3 output.
The setup script installs the Python dependencies and builds OmniVoice.cpp;
it does not fetch LocalAI or generate protobuf sources.

## API and access

- Inference API key: `MODELDOCK_API_KEY`; load it with `scripts/use-env.ps1`.
- Management API key: `MODELDOCK_MANAGEMENT_KEY`; load it with
  `scripts/use-management-env.ps1` only for trusted operators.
- Both scripts also set the former LOCALAI_* variables for existing clients.
- Both use `Authorization: Bearer <key>`. The private runtime admin key is not
  needed by clients.
- Both listeners bind to loopback. Access from other computers requires an
  intentionally configured authenticated tunnel or proxy.

See [the agent integration guide](docs/agent-integration.md) for API examples.
The console requires the management key and optionally the inference key for
single-request tests. It does not store keys in localStorage or use the upstream
admin token. No chat history, agent builder, skill editor, or project workspace
is included. Function calling remains part of model inference for external clients.

The console supports Korean and English. Use the language selector in the
upper-right corner to switch instantly. The first visit follows the browser's
language (Korean for ko, English otherwise); only the language preference is
saved locally. Model IDs, API payloads, paths and generated responses remain
unchanged.

## Runtime architecture and scheduling

```text
Public API (gateway.py) -> ModelDock runtime (native_runtime.py)
                       -> per-model authenticated worker (backends/worker.py)
                       -> llama.cpp / OmniVoice.cpp / whisper.cpp
```

The runtime owns the active model catalog, lazy loading, lifecycle, and idle
watchdog. A worker is isolated in a dedicated Windows Job Object; all its
native child processes are terminated on unload or runtime shutdown.
The worker protocol is local HTTP, not LocalAI's gRPC protocol. Existing native
C++/CUDA inference kernels and GGUF checkpoints are reused; ModelDock does
not implement new tensor kernels. The current control plane is Python.

`configs/server.yaml` controls the active backend limit, idle timeout, memory
reclaimer threshold, queue limit and queue timeout. Default mode `single`
keeps one worker active, with one inference at a time. `dynamic` reclaims
least-recently-used workers above the configured device-wide VRAM threshold;
if a load fails with other workers present, it evicts those workers and retries
once. `resident` permits multiple loaded workers, while inference stays
serialized. The idle watchdog applies to all modes (zero disables it).
Explicit management load/unload/apply
requests return HTTP 409 while inference is active or queued.

The management status endpoint reports observed GPU memory (including other
applications), available system RAM, loaded backends, pending registrations and
queue state. It does not estimate memory requirements or evict unrelated GPU
processes. Whisper uses CPU to avoid additional GPU memory pressure; its CLI
loads model weights per request, so a loaded Whisper worker is not a guarantee
that model weights reside in memory.

Voice presets are configured in `configs/voices.yaml` (or the runtime override
`runtime/voices.yaml`). Place an authorized 16-bit PCM WAV under
`models/voices`, and set its relative `reference`, exact `transcript`, ID,
name and optional aliases. Legacy LocalAI profile IDs alone are not supported.
The public API exposes only aliases and metadata, not the reference file path.

## Validation

```powershell
.\runtime\venv\Scripts\python.exe -m unittest discover -s tests -v
.\runtime\venv\Scripts\python.exe .\tests\smoke_live.py --image .\runtime\vision-smoke.png --audio .\runtime\omnivoice-localai-ko.wav --tts --llm
```

The live test requires a PNG and a Korean WAV fixture at the supplied paths.
It performs real inference and can temporarily switch the active model.
Use `--vision-model qwen3.8` to exercise the 27B model's image and OCR paths.
