"""Buffers captured audio and translates it to English with faster-whisper."""
import glob
import os
import sys
import threading

import numpy as np

from audio_capture import resample

WHISPER_RATE = 16000


def _add_cuda_dlls():
    """On Windows, make the pip-installed NVIDIA libraries (cuBLAS, cuDNN) findable."""
    if sys.platform != "win32":
        return
    for site in sys.path:
        for bin_dir in glob.glob(os.path.join(site, "nvidia", "*", "bin")):
            try:
                os.add_dll_directory(bin_dir)
                os.environ["PATH"] = bin_dir + os.pathsep + os.environ.get("PATH", "")
            except OSError:
                pass


_add_cuda_dlls()
from faster_whisper import WhisperModel  # noqa: E402  (must come after the DLL setup)


class Transcriber:
    def __init__(self, model_size="large-v3", device="cuda", compute_type="float16",
                 chunk_seconds=6.0, silence_rms=0.005):
        print(f"[whisper] Loading {model_size} on {device} ({compute_type})...")
        self.model = WhisperModel(model_size, device=device, compute_type=compute_type)
        print("[whisper] Ready.")
        self.chunk_samples = int(chunk_seconds * WHISPER_RATE)
        self.silence_rms = silence_rms
        self._buf = np.zeros(0, dtype=np.float32)
        self._lock = threading.Lock()

    def push(self, samples: np.ndarray, rate: int):
        """Called from the capture thread with int16 (frames, channels)."""
        mono = samples.astype(np.float32).mean(axis=1) / 32768.0
        mono = resample(mono, rate, WHISPER_RATE)
        with self._lock:
            self._buf = np.concatenate([self._buf, mono])
            # Never let the buffer grow past 30 s (e.g. if the GPU falls behind).
            max_len = WHISPER_RATE * 30
            if len(self._buf) > max_len:
                self._buf = self._buf[-max_len:]

    def take_chunk(self):
        """Return the next chunk of audio, cut at a quiet moment so words don't get split."""
        with self._lock:
            if len(self._buf) < self.chunk_samples:
                return None
            cut = self._quiet_cut_point(self._buf[: self.chunk_samples])
            chunk, self._buf = self._buf[:cut], self._buf[cut:]
            return chunk

    def _quiet_cut_point(self, audio: np.ndarray) -> int:
        # Look in the last 1.5 s of the chunk for the quietest 100 ms window.
        win = WHISPER_RATE // 10
        search_start = max(0, len(audio) - int(1.5 * WHISPER_RATE))
        best, best_energy = len(audio), float("inf")
        for start in range(search_start, len(audio) - win, win // 2):
            energy = float(np.mean(audio[start:start + win] ** 2))
            if energy < best_energy:
                best, best_energy = start + win // 2, energy
        return best

    def translate(self, audio: np.ndarray):
        """Returns (language, probability, english_text) or None if there's nothing to say."""
        if float(np.sqrt(np.mean(audio ** 2))) < self.silence_rms:
            return None
        segments, info = self.model.transcribe(
            audio,
            task="translate",           # any language -> English
            vad_filter=True,            # skip music-only / silent parts
            beam_size=5,
            condition_on_previous_text=False,
        )
        text = " ".join(s.text.strip() for s in segments).strip()
        if not text:
            return None
        return info.language, info.language_probability, text
