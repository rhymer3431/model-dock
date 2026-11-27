"""Install verified, pinned vision projector, optional VLM and STT assets."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import hashlib
import shutil
import zipfile

import requests
from shared import ROOT, RUN

HF = "https://huggingface.co/"
QWEN = HF + "Qwen/Qwen3-VL-2B-Instruct-GGUF/resolve/52d6c8ffea26cc873ac5ad116f8631268d7eb503/"
WHISPER = HF + "ggerganov/whisper.cpp/resolve/5359861c739e955e79d9a303bcbc70fb988958b1/"
QWEN38_PROJECTOR = (
    ROOT/"models/llm/qwen3.8/mmproj-F16.gguf",
    HF+"DavidAU/Qwen3.8-27B-TURBO-Fable-Cold-Fusion-735-882-Heretic-Uncensored-NEO-CODER-MAX-MTP-GGUF/resolve/c5d70cf08a2b0e4671e17cf2cc0ce3d822eae83a/mmproj-F16.gguf",
    "82e620db8cb83267e9775e5aad3e8d8aa5af7ace825e94c52d3d730eb35af88a",
)
FILES = [
    (ROOT/"models/vlm/Qwen3VL-2B-Instruct-Q4_K_M.gguf",QWEN+"Qwen3VL-2B-Instruct-Q4_K_M.gguf","089d75c52f4b7ffc56ba998ffc50aae89fcafc755f9e7208aacca281dca6c2ae"),
    (ROOT/"models/vlm/mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf",QWEN+"mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf","f9a68fabba69c3b81e153367b2c7521030b0fa8bb0de400c9599c8e6725f9c82"),
    (ROOT/"models/stt/ggml-small-q5_1.bin",WHISPER+"ggml-small-q5_1.bin","ae85e4a935d7a567bd102fe55afc16bb595bdb618e11b2fc7591bc08120411bb"),
    (RUN/"whisper-bin-x64.zip","https://github.com/ggml-org/whisper.cpp/releases/download/v1.8.3/whisper-bin-x64.zip","d824b1e37599f882b396e73f1ee0bfd5d0529f700314c48311dcbd00b803321d"),
]


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def download(item):
    path,url,digest = item
    if path.is_file() and sha(path)==digest:
        print("Verified",path.name,flush=True)
        return
    path.parent.mkdir(parents=True,exist_ok=True)
    partial = path.with_suffix(path.suffix+".partial")
    # Resume interrupted downloads only if the server honors the Range request.
    start = partial.stat().st_size if partial.exists() else 0
    with requests.get(url,stream=True,timeout=(20,60),headers={"Range":f"bytes={start}-"} if start else {}) as r:
        if r.status_code == 416 and start and sha(partial)==digest:
            partial.replace(path)
            print("Verified",path.name,flush=True)
            return
        r.raise_for_status()
        with partial.open("ab" if start and r.status_code==206 else "wb") as f:
            for block in r.iter_content(1024*1024):
                f.write(block)
    if sha(partial)!=digest:
        partial.unlink(missing_ok=True)
        raise RuntimeError(f"SHA256 mismatch for {path.name}")
    partial.replace(path)
    print("Verified",path.name,flush=True)


def extract_whisper():
    dest = ROOT/"models/stt/whisper.cpp"
    dest.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(RUN/"whisper-bin-x64.zip") as z:
        for entry in z.infolist():
            name = Path(entry.filename).name
            if not entry.is_dir() and Path(name).suffix.lower() in {".exe",".dll"}:
                with z.open(entry) as src,(dest/name).open("wb") as out:
                    shutil.copyfileobj(src,out)
    if not (dest/"whisper-cli.exe").is_file():
        raise RuntimeError("Missing whisper-cli.exe in verified archive")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--qwen38-vision-only",action="store_true",help="Install the verified Qwen3.8 projector only")
    args = parser.parse_args()
    if args.qwen38_vision_only:
        download(QWEN38_PROJECTOR)
    else:
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(download,FILES))
        extract_whisper()
