"""Local neural voice worker. The parent can terminate its audio at any time."""

from __future__ import annotations

import io
import json
from functools import lru_cache
from pathlib import Path
import sys
import wave


VOICE_NAME = "Dave · Piper (español)"
VOICE_DIR = Path(__file__).resolve().parents[1] / "runtime" / "tts"
MODEL_PATH = VOICE_DIR / "es_ES-davefx-medium.onnx"
CONFIG_PATH = MODEL_PATH.with_suffix(".onnx.json")
PACKAGES = VOICE_DIR / "packages"
SYNTHESIS_FAILED = 2


def is_installed() -> bool:
    return (MODEL_PATH.is_file() and CONFIG_PATH.is_file()
            and (PACKAGES / "piper" / "__init__.py").is_file()
            and (PACKAGES / "onnxruntime" / "__init__.py").is_file())


@lru_cache(maxsize=1)
def load_voice():
    sys.path.insert(0, str(PACKAGES))
    from onnxruntime import InferenceSession, SessionOptions
    from piper import PiperVoice
    from piper.config import PiperConfig

    options = SessionOptions()
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    return PiperVoice(
        session=InferenceSession(str(MODEL_PATH), sess_options=options, providers=["CPUExecutionProvider"]),
        config=PiperConfig.from_dict(json.loads(CONFIG_PATH.read_text(encoding="utf-8"))),
    )


def synthesize(text: str, rate: int, volume: int) -> bytes:
    voice = load_voice()
    from piper import SynthesisConfig

    settings = SynthesisConfig(length_scale=0.90 / (1.05 ** rate), volume=volume / 100)
    audio = io.BytesIO()
    with wave.open(audio, "wb") as output:
        voice.synthesize_wav(text, output, syn_config=settings)
        if not output.getnframes():
            raise RuntimeError("Piper no generó audio.")
    return audio.getvalue()


def play(request: dict) -> dict:
    try:
        audio = synthesize(request["text"], request["rate"], request["volume"])
    except Exception as exc:
        return {"code": SYNTHESIS_FAILED, "error": str(exc)}

    try:
        import winsound

        winsound.PlaySound(audio, winsound.SND_MEMORY | winsound.SND_NODEFAULT)
    except Exception as exc:
        return {"code": 1, "error": str(exc)}
    return {"code": 0}


def serve() -> None:
    # Load while Helio prepares its own engine. Requests then reuse this session.
    failed = None
    try:
        load_voice()
    except Exception as exc:
        failed = {"code": SYNTHESIS_FAILED, "error": str(exc)}
    for line in sys.stdin.buffer:
        result = failed or play(json.loads(line))
        print(json.dumps(result), flush=True)
        if failed:
            return


if __name__ == "__main__":
    serve()
