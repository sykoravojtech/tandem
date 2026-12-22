"""Microphone capture. The stream is open only between start() and stop()."""
import asyncio
import sounddevice as sd

RATE = 16000


outs = 0  # open speech streams (tts), counted on the event loop

class Mic:
    def __init__(self, on_pcm, on_dead=None):  # on_pcm: async callable(bytes), 16 kHz mono s16le; on_dead(): 1.5 s of pure zeros
        self.on_pcm, self.stream, self.task = on_pcm, None, None
        self.on_dead, self.dead = on_dead, True

    async def start(self):
        loop, q = asyncio.get_running_loop(), asyncio.Queue()
        if not outs:  # a restart of PortAudio frees every open stream: a write to an open speech stream then crashes the daemon
            sd._terminate(); sd._initialize()  # read the device list again: a headset plugged in after the start is the new default
        self.stream = sd.RawInputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=1600,
                                        callback=lambda data, *_: loop.call_soon_threadsafe(q.put_nowait, bytes(data)))
        self.stream.start()

        async def pump():
            n = 0
            while (chunk := await q.get()) is not None:
                n += 1
                self.dead = self.dead and not any(chunk)  # a muted microphone gives only zeros (a closed laptop lid does this)
                if n == 15 and self.dead and self.on_dead:
                    self.on_dead()
                await self.on_pcm(chunk)
        self.q, self.task = q, asyncio.create_task(pump())

    async def stop(self):
        if self.stream:
            self.stream.stop(); self.stream.close(); self.stream = None
            self.q.put_nowait(None)  # drain what is queued, then end the pump
            await self.task
