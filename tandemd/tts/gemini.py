"""Gemini text to speech. Key name: GEMINI_API_KEY. Settings under "tts": model, voice, style."""
import asyncio, base64, json
import aiohttp
import threading, time

import sounddevice as sd

from .. import audio
from tandemd import config

URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:streamGenerateContent?alt=sse"
RATE = 24000  # the API returns 24 kHz mono s16le


class Engine:
    def __init__(self, cfg):
        self.key = config.secret("GEMINI_API_KEY", cfg)
        self.model = cfg["tts"].get("model") or "gemini-3.8-flash-lite-tts"
        self.voice = cfg["tts"].get("voice") or "Kore"
        self.style = cfg["tts"].get("style") or ""  # a [tag] before the text. Not reliable: the voice sometimes reads the tag aloud (seen 2026-12-18), so the default is empty
        self.out, self.stopped = None, False

    async def chunks(self, text):
        body = {"contents": [{"parts": [{"text": f"[{self.style}] {text}" if self.style else text}]}],
                "generationConfig": {"responseModalities": ["AUDIO"],
                                     "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": self.voice}}}}}
        async with aiohttp.ClientSession() as s, s.post(URL.format(model=self.model), json=body,
                                                        headers={"x-goog-api-key": self.key}) as r:
            if r.status != 200:
                raise RuntimeError(f"Gemini TTS {r.status}: {(await r.text())[:200]}")
            async for line in r.content:
                if line.startswith(b"data: "):
                    for c in json.loads(line[6:]).get("candidates", []):
                        for p in c.get("content", {}).get("parts", []):
                            if "inlineData" in p:
                                yield base64.b64decode(p["inlineData"]["data"])

    async def speak(self, text):
        self.stop()
        self.stopped = False
        self.out = out = sd.RawOutputStream(samplerate=RATE, channels=1, dtype="int16")
        out.start()
        audio.outs += 1
        busy = threading.Lock()  # a close during a write in the worker thread crashes the daemon (seen 2026-12-21)

        def write(pcm):
            with busy:  # write only what fits: a blocking write on an aborted stream never returns
                while pcm and not self.stopped:
                    n = min(len(pcm), out.write_available * 2)  # 2 bytes per frame
                    if n:
                        out.write(pcm[:n]); pcm = pcm[n:]
                    else:
                        time.sleep(0.02)  # the queue is full: speech plays as it arrives

        try:
            async for pcm in self.chunks(text):
                if self.stopped:
                    return
                await asyncio.to_thread(write, pcm)
        finally:
            if not self.stopped:
                out.stop()  # waits for the tail to play
            with busy:  # a cancelled speak leaves its last write running: wait for it (abort ends it at once)
                out.close()
            audio.outs -= 1
            self.out = None

    def stop(self):
        self.stopped = True
        if self.out:
            self.out.abort()
