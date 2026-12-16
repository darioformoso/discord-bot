"""Captures whatever is playing on the PC (Windows WASAPI loopback) and fans it out to listeners."""
import threading

import numpy as np
import pyaudiowpatch as pyaudio


def resample(x: np.ndarray, src_rate: int, dst_rate: int) -> np.ndarray:
    """Linear resample along axis 0. Good enough for speech and casual listening."""
    if src_rate == dst_rate or len(x) == 0:
        return x
    n_out = int(round(len(x) * dst_rate / src_rate))
    src_idx = np.linspace(0, len(x) - 1, num=n_out)
    if x.ndim == 1:
        return np.interp(src_idx, np.arange(len(x)), x).astype(x.dtype)
    return np.stack(
        [np.interp(src_idx, np.arange(len(x)), x[:, c]) for c in range(x.shape[1])], axis=1
    ).astype(x.dtype)


class LoopbackCapture:
    """Reads the default speaker's loopback stream on a background thread.

    Each listener is called as fn(samples, rate) where samples is an int16 array
    shaped (frames, channels).
    """

    def __init__(self, device_match: str | None = None):
        """device_match: part of a device name to capture instead of the default speakers,
        e.g. "CABLE" for VB-Audio Virtual Cable, or the name of a second output device."""
        self._listeners = []
        self._stop = threading.Event()
        self._thread = None
        self.device_name = None
        self.device_match = (device_match or "").strip() or None

    def add_listener(self, fn):
        self._listeners.append(fn)

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="loopback-capture", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    def _find_loopback(self, p):
        wasapi = p.get_host_api_info_by_type(pyaudio.paWASAPI)

        if self.device_match:
            m = self.device_match.lower()
            # 1) Loopback of a specific output device (e.g. the output your media apps play to)
            for lb in p.get_loopback_device_info_generator():
                if m in lb["name"].lower():
                    return lb
            # 2) A regular input device, e.g. "CABLE Output (VB-Audio Virtual Cable)"
            for d in list_wasapi_devices(p):
                if d["maxInputChannels"] > 0 and not d.get("isLoopbackDevice") and m in d["name"].lower():
                    return d
            names = ", ".join(d["name"] for d in list_wasapi_devices(p))
            raise RuntimeError(f"No audio device matching CAPTURE_DEVICE='{self.device_match}'. Found: {names}")

        speakers = p.get_device_info_by_index(wasapi["defaultOutputDevice"])
        if speakers.get("isLoopbackDevice"):
            return speakers
        for lb in p.get_loopback_device_info_generator():
            if speakers["name"] in lb["name"]:
                return lb
        raise RuntimeError(
            "Couldn't find a loopback device for your default speakers. "
            "Check Windows Sound settings for the right output device."
        )

    def _run(self):
        p = pyaudio.PyAudio()
        try:
            dev = self._find_loopback(p)
            rate = int(dev["defaultSampleRate"])
            channels = int(dev["maxInputChannels"])
            frames = rate // 50  # 20 ms blocks
            self.device_name = dev["name"]
            print(f"[capture] Listening to: {dev['name']} ({rate} Hz, {channels} ch)")

            stream = p.open(
                format=pyaudio.paInt16,
                channels=channels,
                rate=rate,
                input=True,
                input_device_index=dev["index"],
                frames_per_buffer=frames,
            )
            try:
                while not self._stop.is_set():
                    # Note: WASAPI loopback only delivers data while something is playing.
                    data = stream.read(frames, exception_on_overflow=False)
                    samples = np.frombuffer(data, dtype=np.int16).reshape(-1, channels)
                    for fn in self._listeners:
                        try:
                            fn(samples, rate)
                        except Exception as e:  # keep capturing even if one listener breaks
                            print(f"[capture] listener error: {e}")
            finally:
                stream.stop_stream()
                stream.close()
        finally:
            p.terminate()


def list_wasapi_devices(p):
    wasapi = p.get_host_api_info_by_type(pyaudio.paWASAPI)
    return [
        p.get_device_info_by_index(i)
        for i in range(p.get_device_count())
        if p.get_device_info_by_index(i)["hostApi"] == wasapi["index"]
    ]


if __name__ == "__main__":
    # Run `python audio_capture.py` to see which devices you can use for CAPTURE_DEVICE.
    p = pyaudio.PyAudio()
    try:
        print("Devices you can put in CAPTURE_DEVICE (any part of the name works):\n")
        for d in list_wasapi_devices(p):
            if d["maxInputChannels"] > 0:
                kind = "output (loopback)" if d.get("isLoopbackDevice") else "input"
                print(f"  [{kind:17}] {d['name']}")
    finally:
        p.terminate()
