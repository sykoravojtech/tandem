import asyncio, tempfile, urllib.request, wave
from pathlib import Path
from tandemd import config

CLI = "/opt/homebrew/bin/whisper-cli"
MODEL = "ggml-large-v3-turbo-q5_0.bin"
URL = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/" + MODEL


def model_path() -> Path:
    p = config.HOME / "models" / MODEL
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".part")
        urllib.request.urlretrieve(URL, tmp)  # about 550 MB, once
        tmp.rename(p)
    return p


class Engine:
    """Local whisper.cpp. No partials: it buffers the audio and transcribes in finish()."""
    def __init__(self, cfg):
        self.lang, self.buf = cfg["stt"].get("language") or "en", bytearray()

    async def start(self, on_partial):
        self.buf.clear()
        await asyncio.to_thread(model_path)  # download on first use

    async def feed(self, pcm):
        self.buf += pcm

    async def finish(self):
        if not self.buf:
            return ""
        with tempfile.TemporaryDirectory() as d:
            wav = Path(d) / "a.wav"
            with wave.open(str(wav), "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
                w.writeframes(bytes(self.buf))
            p = await asyncio.create_subprocess_exec(
                CLI, "-m", str(model_path()), "-f", str(wav), "-l", self.lang, "-nt", "-np",
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
            out, _ = await p.communicate()
        self.buf.clear()
        return " ".join(out.decode().split())
