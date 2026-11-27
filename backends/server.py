"""Legacy LocalAI gRPC adapter retained for reference; not used by ModelDock."""
import argparse
import json
import queue
import struct
import sys
import threading
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import grpc
from llama import Llama, MODELS, ROOT, RUN

sys.path.insert(0, str(RUN))
import backend_pb2 as pb
import backend_pb2_grpc as rpc


def checkpoint(value):
    path = (MODELS / value).resolve()
    if not path.is_relative_to(MODELS.resolve()) or path.suffix.lower() != ".gguf" or not path.is_file():
        raise ValueError("Invalid checkpoint")
    return path


class Backend(rpc.BackendServicer):
    def __init__(self, kind):
        self.kind = kind
        self.engine = None
        self.lock = threading.Lock()

    def Health(self, request, context):
        return pb.Reply(message=b"OK")

    def Status(self, request, context):
        state = pb.StatusResponse
        return state(state=state.BUSY if self.lock.locked() else state.READY if self.engine else state.UNINITIALIZED)

    def LoadModel(self, request, context):
        with self.lock:
            if self.engine is not None:
                return pb.Result(success=True)
            if self.kind == "whisper":
                from whisper import Whisper
                model = (MODELS / (request.ModelFile or request.Model)).resolve()
                if not model.is_relative_to(MODELS.resolve()) or model.suffix.lower() not in {".bin",".gguf"} or not model.is_file():
                    raise ValueError("Invalid whisper checkpoint")
                self.engine = Whisper(model)
                return pb.Result(success=True)
            model = checkpoint(request.ModelFile or request.Model)
            if self.kind == "cloud-proxy":
                draft = checkpoint(request.DraftModel) if request.DraftModel else None
                projector = checkpoint(request.MMProj) if request.MMProj else None
                self.engine = Llama(model, draft, projector=projector,
                                    name=request.Proxy.upstream_model or "qwen3.8")
            else:
                from omni import Omni
                opts = dict(v.split(":",1) for v in request.Options if ":" in v)
                self.engine = Omni(model, checkpoint(model.parent / opts["tokenizer"]))
            return pb.Result(success=True)

    def Free(self, request, context):
        with self.lock:
            if self.engine:
                self.engine.close()
                self.engine = None
        return pb.Result(success=True)

    def Forward(self, requests, context):
        with self.lock:
            body = json.loads(b"".join(item.body_chunk for item in requests))
            # LocalAI serializes unset function/tool options as null.
            body = {k:v for k,v in body.items() if v is not None}
            # Each process serves exactly one model; use the alias known by llama-server.
            body["model"] = self.engine.name
            with self.engine.http.post(self.engine.url + "/v1/chat/completions", json=body,
                                       stream=True, timeout=(5,600)) as response:
                yield pb.ForwardReply(status=response.status_code, headers=[
                    pb.ForwardHeader(name="Content-Type",value=response.headers["Content-Type"])])
                if body.get("stream"):
                    for line in response.iter_lines(chunk_size=1):
                        if not context.is_active(): return
                        yield pb.ForwardReply(body_chunk=line + b"\n")
                else:
                    yield pb.ForwardReply(body_chunk=response.content)

    def TTS(self, req, context):
        dest = Path(req.dst).resolve()
        if dest.parent != (RUN / "generated/audio").resolve() or dest.suffix != ".wav":
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Invalid output location")
        with self.lock:
            pcm = self.engine.synth(req, context.is_active)
            with wave.open(str(dest),"wb") as out:
                out.setparams((1,2,24000,0,"NONE","not compressed"))
                out.writeframes(pcm)
        return pb.Result(success=True)

    def AudioTranscription(self, req, context):
        with self.lock:
            if self.kind != "whisper" or self.engine is None:
                context.abort(grpc.StatusCode.FAILED_PRECONDITION,"Transcription model not loaded")
            result = self.engine.transcribe(req, context.is_active)
            return pb.TranscriptResult(**result)

    def TTSStream(self, req, context):
        with self.lock:
            chunks = queue.SimpleQueue()
            def run():
                try:
                    self.engine.synth(req, context.is_active, chunks.put)
                except Exception as exc:
                    chunks.put(exc)
                finally:
                    chunks.put(None)
            thread = threading.Thread(target=run)
            thread.start()
            try:
                header = struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 0xffffffff,b"WAVE",b"fmt ",16,1,1,24000,48000,2,16,b"data",0xffffffff)
                yield pb.Reply(audio=header, message=header)
                while (part := chunks.get()) is not None:
                    if isinstance(part, Exception): raise part
                    yield pb.Reply(audio=part,message=part)
            finally:
                thread.join()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--addr", required=True)
    parser.add_argument("--kind", required=True, choices=["cloud-proxy","omnivoice-cpp","whisper"])
    args = parser.parse_args()
    host, port = args.addr.rsplit(":",1)
    if host not in ("127.0.0.1","localhost"): raise ValueError("Expected loopback")
    server = grpc.server(ThreadPoolExecutor(max_workers=4))
    rpc.add_BackendServicer_to_server(Backend(args.kind),server)
    server.add_insecure_port("127.0.0.1:"+port)
    server.start()
    server.wait_for_termination()

