"""Local whisper.cpp CLI adapter. Install the matching binary and weights first."""
import json
import subprocess
import tempfile
import wave
from pathlib import Path

from llama import MODELS, RUN


def transcript_result(data, duration, language):
    # whisper.cpp emits millisecond offsets; LocalAI's protobuf fields are
    # Go time.Duration values (nanoseconds).
    limit = round(duration*1_000_000_000)
    segments = []
    for i,v in enumerate(data["transcription"]):
        start = max(0,min(limit,int(v["offsets"]["from"])*1_000_000))
        end = max(start,min(limit,int(v["offsets"]["to"])*1_000_000))
        segments.append({"id":i,"start":start,"end":end,"text":v["text"]})
    return {"text":"".join(v["text"] for v in segments).strip(),"segments":segments,
            "language":data.get("result",{}).get("language",language),"duration":duration}


class Whisper:
    def __init__(self, model):
        self.model = model
        self.binary = MODELS / "stt/whisper.cpp/whisper-cli.exe"
        if not self.binary.is_file():
            raise RuntimeError("Missing whisper.cpp executable")

    def transcribe(self, req, active):
        source = Path(req.dst).resolve()
        if not source.is_file():
            raise ValueError("Missing audio input")
        with tempfile.TemporaryDirectory(dir=RUN) as temp:
            dest = Path(temp) / "transcript"
            audio = Path(temp) / "input.wav"
            # Normalize to the 16 kHz mono PCM input accepted by whisper.cpp.
            subprocess.run(["ffmpeg","-nostdin","-v","error","-i",str(source),
                            "-ac","1","-ar","16000","-c:a","pcm_s16le",str(audio)],
                           check=True,timeout=120,capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW)
            with wave.open(str(audio),"rb") as wav:
                duration = wav.getnframes()/wav.getframerate()
            args = [str(self.binary),"-m",str(self.model),"-f",str(audio),"-oj","-of",str(dest),
                    "-l",req.language or "auto","-t",str(max(1,min(req.threads or 4,16))),
                    "--no-gpu","--temperature",str(req.temperature)]
            if req.prompt: args.extend(["--prompt",req.prompt])
            if req.translate: args.append("--translate")
            if req.diarize: raise ValueError("Diarization is not supported by this adapter")
            with subprocess.Popen(args,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                                  creationflags=subprocess.CREATE_NO_WINDOW) as proc:
                try:
                    for _ in range(1200):
                        if not active(): raise RuntimeError("Transcription cancelled")
                        try:
                            code = proc.wait(.5)
                            if code: raise RuntimeError(f"whisper.cpp exited with code {code}")
                            break
                        except subprocess.TimeoutExpired:
                            continue
                    else:
                        raise TimeoutError("Transcription timed out")
                finally:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait()
            data = json.loads(dest.with_suffix(".json").read_text(encoding="utf-8-sig"))
            return transcript_result(data,duration,req.language)

    def close(self):
        pass
