import asyncio, base64, json
import websockets
from tandemd import config

URL = "wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent?key="
MODEL = "gemini-3.5-transcribe-live"  # a transcribe-only live model: no answer is generated, so it costs the least
QUIET = 0.8  # seconds without a message after the audio ends: the transcript is complete


class Transcript:
    """Builds the text from server messages. An interim message holds the whole text of the current speech segment."""
    def __init__(self):
        self.done, self.live = [], ""

    def add(self, msg: dict) -> bool:
        """Returns True when the visible text may have changed."""
        sc = msg.get("serverContent", {})
        if msg.get("voiceActivity", {}).get("type") == "ACTIVITY_START" and self.live:
            self.done.append(self.live); self.live = ""  # a new segment starts: keep the old one
        if "interimInputTranscription" in sc:
            self.live = sc["interimInputTranscription"].get("text", "").strip()
            return True
        if "inputTranscription" in sc:  # the final text of a segment replaces the interim one
            self.done.append(sc["inputTranscription"].get("text", "").strip()); self.live = ""
            return True
        return False

    @property
    def text(self) -> str:
        return " ".join(p for p in self.done + [self.live] if p)


class Engine:
    """Gemini Live, input transcription only. cfg['stt']['model'] overrides the model."""
    def __init__(self, cfg):
        self.cfg, self.model = cfg, cfg["stt"].get("model") or MODEL
        self.ws, self.t, self.on_partial, self.reader, self.last = None, Transcript(), None, None, 0.0

    async def start(self, on_partial):
        self.on_partial, self.t = on_partial, Transcript()
        self.ws = await websockets.connect(URL + config.secret("GEMINI_API_KEY", self.cfg), max_size=None)
        await self.ws.send(json.dumps({"setup": {
            "model": f"models/{self.model}",
            "generationConfig": {"responseModalities": ["TEXT"]},
            "inputAudioTranscription": {},
        }}))
        await self.ws.recv()  # setupComplete
        self.reader = asyncio.create_task(self._read())

    async def _read(self):
        try:
            async for raw in self.ws:
                self.last = asyncio.get_running_loop().time()
                msg = json.loads(raw)
                if self.cfg.get("debug_stt"):  # off by default: it stores every word
                    config.log("stt", {"type": "raw", "msg": msg, "text_after": None})
                if self.t.add(msg) and self.on_partial:
                    self.on_partial(self.t.text)
        except websockets.ConnectionClosed:
            pass

    async def feed(self, pcm):
        if self.ws:
            data = base64.b64encode(pcm).decode()
            await self.ws.send(json.dumps({"realtimeInput": {"audio": {"data": data, "mimeType": "audio/pcm;rate=16000"}}}))

    async def finish(self):
        if not self.ws:
            return ""
        loop = asyncio.get_running_loop()
        try:
            await self.ws.send(json.dumps({"realtimeInput": {"audioStreamEnd": True}}))
            self.last = loop.time()
            while loop.time() - self.last < QUIET and not self.reader.done():
                await asyncio.sleep(0.05)
        except websockets.ConnectionClosed:
            pass
        self.reader.cancel()
        await self.ws.close()
        self.ws = None
        return self.t.text
