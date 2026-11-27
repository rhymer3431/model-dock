import json
import contextlib
import os
import re
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / "runtime"
BASE = "http://127.0.0.1:18080"
PUBLIC = "http://127.0.0.1:8080"
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}\Z")


def keys():
    return json.loads((RUN / "keys.json").read_text())


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as tmp:
        tmp.write(data)
        tmp.flush()
        os.fsync(tmp.fileno())
    try:
        os.replace(tmp.name,path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def models():
    result = {}
    for folder in (ROOT / "configs/models", RUN / "models"):
        for path in sorted(folder.glob("*.yaml")):
            config = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
            name = config["name"]
            if folder == ROOT / "configs/models" and (RUN / "disabled-models" / path.name).exists():
                continue
            if not ID.fullmatch(name) or name in result: raise ValueError(f"Invalid or duplicate model {name}")
            if config.get("backend") not in {"cloud-proxy","llama.cpp","omnivoice-cpp","whisper"}:
                raise ValueError(f"Unsupported backend for {name}")
            for value in filter(None,[config["parameters"]["model"],config.get("draft_model"),config.get("mmproj")]):
                relative = Path(value)
                allowed = {".bin",".gguf"} if config.get("backend")=="whisper" else {".gguf"}
                if relative.is_absolute() or ".." in relative.parts or relative.suffix.lower() not in allowed:
                    raise ValueError(f"Invalid checkpoint path for {name}")
                file = (ROOT / "models" / value).resolve()
                if not file.is_relative_to((ROOT/"models").resolve()) or not file.is_file():
                    raise ValueError(f"Missing local checkpoint for {name}")
            if "vision" in config.get("known_usecases", []) and not config.get("mmproj") and config.get("backend") in {"cloud-proxy","llama.cpp"}:
                raise ValueError(f"Vision model {name} requires a compatible mmproj")
            result[name] = config
    return result


def active_models():
    """The currently active ModelDock catalog; staged edits are separate."""
    return {config["name"]:config for config in
            yaml.safe_load((RUN/"models.yaml").read_text(encoding="utf-8-sig"))}


@contextlib.contextmanager
def catalog_lock():
    """Serialize edits from both the local CLI and the management API."""
    import msvcrt
    with (RUN/"catalog.lock").open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        try:
            yield
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)


def register_config(config):
    name = config["name"]
    if not isinstance(name,str) or not ID.fullmatch(name):
        raise ValueError("Invalid model ID")
    with catalog_lock():
        if name in models():
            raise ValueError("Duplicate model ID")
        backend = config["backend"]
        if backend not in {"cloud-proxy","llama.cpp","omnivoice-cpp","whisper"}:
            raise ValueError("Unsupported built-in adapter")
        if backend == "cloud-proxy":
            proxy = config.get("proxy",{})
            if proxy.get("provider") != "openai" or proxy.get("mode") != "passthrough" or proxy.get("upstream_url") != "http://127.0.0.1":
                raise ValueError("Only the local passthrough proxy is supported")
        if backend == "whisper" and not (ROOT/"models/stt/whisper.cpp/whisper-cli.exe").is_file():
            raise ValueError("Missing whisper.cpp binary")
        dest = RUN/"models"/(name+".yaml")
        atomic(dest,yaml.safe_dump(config,allow_unicode=True))
        try:
            models()
        except BaseException:
            dest.unlink(missing_ok=True)
            raise
    return name


def unregister_config(name):
    if not isinstance(name,str) or not ID.fullmatch(name):
        raise ValueError("Invalid model ID")
    with catalog_lock():
        path = RUN/"models"/(name+".yaml")
        if name not in models():
            raise ValueError("Unknown model ID")
        if path.is_file():
            path.unlink()
        else:
            # Preserve the distributed configuration and the checkpoint.
            for base in (ROOT/"configs/models").glob("*.yaml"):
                if yaml.safe_load(base.read_text(encoding="utf-8-sig"))["name"] == name:
                    atomic(RUN/"disabled-models"/base.name, "disabled\n")
                    return
            raise ValueError("Unknown model configuration")


def build_model_config(body):
    """Construct a restricted configuration from an operator's request."""
    if not isinstance(body,dict) or body.keys()-{"name","backend","model","draft_model","mmproj","tokenizer"}:
        raise ValueError("Unsupported registration fields")
    if any(not isinstance(v,str) or not v.strip() for v in body.values()):
        raise ValueError("Expected nonempty string fields")
    name, backend, model = body["name"],body["backend"],body["model"]
    config = {"name":name,"backend":backend,"parameters":{"model":model}}
    if backend in {"cloud-proxy","llama.cpp"}:
        if "tokenizer" in body or ("draft_model" in body and "mmproj" in body):
            raise ValueError("Unexpected or mutually exclusive model options")
        config["known_usecases"] = ["chat"]
        if backend == "cloud-proxy":
            config["proxy"] = {"provider":"openai","mode":"passthrough",
                               "upstream_url":"http://127.0.0.1","upstream_model":name}
        if "mmproj" in body:
            config["known_usecases"].append("vision")
            config["known_input_modalities"] = ["text","image"]
            config["mmproj"] = body["mmproj"]
        if "draft_model" in body:
            config["draft_model"] = body["draft_model"]
    elif backend == "whisper":
        if set(body)!={"name","backend","model"}:
            raise ValueError("Unexpected STT options")
        config["known_usecases"] = ["transcript"]
    elif backend == "omnivoice-cpp":
        if set(body)!={"name","backend","model","tokenizer"}:
            raise ValueError("OmniVoice tokenizer required")
        # OmniVoice resolves the codec beside its model, not in an arbitrary path.
        tokenizer = body["tokenizer"]
        if Path(tokenizer).name != tokenizer or not tokenizer.endswith(".gguf"):
            raise ValueError("Expected a tokenizer filename")
        model_dir = (ROOT/"models"/model).resolve().parent
        codec = (model_dir/tokenizer).resolve()
        if not codec.is_relative_to((ROOT/"models").resolve()) or not codec.is_file():
            raise ValueError("Missing OmniVoice tokenizer")
        config["known_usecases"] = ["tts"]
        config["tts"] = {"voice_cloning":True}
        config["options"] = ["tokenizer:"+tokenizer,"use_fa:true"]
    else:
        raise ValueError("Unsupported adapter")
    return config


def voice_reference(entry):
    """Resolve only operator-configured references inside models/voices."""
    path = Path(entry["reference"])
    root = (ROOT/"models/voices").resolve()
    resolved = (root/path).resolve()
    if path.is_absolute() or not resolved.is_relative_to(root) or resolved.suffix.lower() != ".wav" or not resolved.is_file():
        raise ValueError("Invalid voice reference WAV")
    transcript = entry.get("transcript")
    if not isinstance(transcript,str) or not transcript.strip():
        raise ValueError("Reference transcript required")
    return resolved, transcript


def voices():
    path = RUN / "voices.yaml"
    data = yaml.safe_load((path if path.exists() else ROOT/"configs/voices.yaml").read_text(encoding="utf-8-sig"))
    names = {}
    for voice in data["voices"]:
        if not ID.fullmatch(voice["id"]): raise ValueError("Invalid voice ID")
        voice_reference(voice)
        for name in [voice["id"],voice["name"],*voice.get("aliases",[])]:
            if not name.strip() or len(name)>100 or name.casefold() in names:
                raise ValueError("Duplicate or empty voice name")
            names[name.casefold()] = voice
    if data.get("default") and data["default"] not in [v["id"] for v in data["voices"]]:
        raise ValueError("Missing default preset")
    return data,names

