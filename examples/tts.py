import argparse
import os
from pathlib import Path

from openai import OpenAI


def main():
    parser = argparse.ArgumentParser(description="Generate speech using the local OmniVoice model.")
    parser.add_argument("text")
    parser.add_argument("--voice", default="", help="Optional registered voice preset")
    parser.add_argument("--output", type=Path, default=Path("output.wav"))
    args = parser.parse_args()

    response_format = args.output.suffix.lower().lstrip(".")
    if response_format not in {"wav", "mp3"}:
        parser.error("--output must end in .wav or .mp3")

    client = OpenAI(
        base_url=os.environ.get("OPENAI_BASE_URL", "http://127.0.0.1:8080/v1"),
        api_key=os.environ.get("MODELDOCK_API_KEY") or os.environ["LOCALAI_API_KEY"],
    )
    with client.audio.speech.with_streaming_response.create(
        model="omnivoice",
        input=args.text,
        voice=args.voice,
        response_format=response_format,
    ) as speech:
        speech.stream_to_file(args.output)


if __name__ == "__main__":
    main()
