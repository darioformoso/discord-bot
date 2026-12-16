"""A discord.py AudioSource fed live from the loopback capture."""
import threading

import discord
import numpy as np

from audio_capture import resample

DISCORD_RATE = 48000
FRAME_BYTES = 3840  # 20 ms of 48 kHz stereo 16-bit PCM
MAX_BUFFER_FRAMES = 25  # cap at ~0.5 s so the voice stream stays close to real time


class LivePCMSource(discord.AudioSource):
    def __init__(self):
        self._buf = bytearray()
        self._lock = threading.Lock()

    def push(self, samples: np.ndarray, rate: int):
        """Called from the capture thread with int16 (frames, channels)."""
        if samples.shape[1] == 1:
            samples = np.repeat(samples, 2, axis=1)
        elif samples.shape[1] > 2:
            samples = samples[:, :2]
        samples = resample(samples, rate, DISCORD_RATE)
        data = np.ascontiguousarray(samples, dtype=np.int16).tobytes()

        with self._lock:
            self._buf.extend(data)
            limit = FRAME_BYTES * MAX_BUFFER_FRAMES
            if len(self._buf) > limit:
                del self._buf[: len(self._buf) - limit]

    def read(self) -> bytes:
        with self._lock:
            if len(self._buf) >= FRAME_BYTES:
                frame = bytes(self._buf[:FRAME_BYTES])
                del self._buf[:FRAME_BYTES]
                return frame
        # Nothing playing: send silence instead of ending playback.
        return b"\x00" * FRAME_BYTES

    def is_opus(self) -> bool:
        return False
