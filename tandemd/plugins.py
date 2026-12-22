"""Every swappable part is a module tandemd/<kind>/<name>.py that exposes a class `Engine(cfg)`.
kind is one of: stt, tts, router, brain. The name comes from config, so a new engine needs no other change."""
import importlib
from typing import Awaitable, Callable, Optional, Protocol

Event = Callable[[dict], None]  # engines report progress as small dicts, for example {"type": "partial", "text": "..."}


class STT(Protocol):
    async def start(self, on_partial: Callable[[str], None]) -> None: ...
    async def feed(self, pcm: bytes) -> None: ...  # 16 kHz, mono, signed 16-bit little-endian
    async def finish(self) -> str: ...  # the final text; "" if nothing was said


class TTS(Protocol):
    async def speak(self, text: str) -> None: ...  # returns when speech ends or stop() is called
    def stop(self) -> None: ...


class Router(Protocol):
    async def route(self, text: str, mode: str) -> Optional[dict]: ...
    # None = send to the brain. Otherwise {"id": str, "confidence": float, "run": [argv], "say": str}.


class Brain(Protocol):
    async def ask(self, text: str, mode: str, on_event: Event) -> str: ...  # mode: "ask" | "control"; returns the text to speak
    async def close(self) -> None: ...


def load(kind: str, cfg: dict):
    name = cfg[kind]["engine"]
    return importlib.import_module(f"tandemd.{kind}.{name}").Engine(cfg)
