import asyncio


class Engine:
    """The macOS built-in voice. cfg['tts']['voice'] picks a voice; empty uses the system voice."""
    def __init__(self, cfg):
        self.voice, self.proc = cfg["tts"].get("voice"), None

    async def speak(self, text):
        self.stop()
        args = ["say"] + (["-v", self.voice] if self.voice else []) + ["--", text]
        self.proc = await asyncio.create_subprocess_exec(*args)
        await self.proc.wait()

    def stop(self):
        if self.proc and self.proc.returncode is None:
            self.proc.terminate()
