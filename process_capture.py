"""Captures audio from specific apps only, using Windows' built-in per-process loopback
(Windows 10 2004+ / Windows 11). No virtual cable needed.

Two modes:
- A fixed list of apps, e.g. ["chrome.exe", "spotify.exe"]
- ["media"]: follow Windows' current media session (the "now playing" app that shows in
  the volume flyout / Wallpaper Engine) and capture only that app.

Has the same interface as LoopbackCapture: listeners get fn(samples, rate) with int16
samples shaped (frames, 2).
"""
import asyncio
import threading
import time

import numpy as np
import psutil
import proctap

# proc-tap has renamed things between versions, so look the names up instead of assuming.
ProcTap = getattr(proctap, "ProcessAudioTap", None) or getattr(proctap, "ProcTap", None)
StreamConfig = getattr(proctap, "StreamConfig", None)
if ProcTap is None:
    raise ImportError(
        "Couldn't find the capture class in proc-tap. It exports: "
        + ", ".join(n for n in dir(proctap) if not n.startswith("_"))
    )

RATE = 48000
BLOCK = RATE // 50                 # 20 ms of frames
BLOCK_BYTES = BLOCK * 2 * 4        # stereo float32
MAX_BUFFER_BYTES = BLOCK_BYTES * 25  # keep at most ~0.5 s per app so we stay real time


def _current_media_session():
    """Returns (app_id, "Title — Artist") for Windows' current media session, or (None, None)."""
    from winrt.windows.media.control import (
        GlobalSystemMediaTransportControlsSessionManager as MediaManager,
    )

    async def query():
        manager = await MediaManager.request_async()
        session = manager.get_current_session()
        if session is None:
            return None, None
        app_id = session.source_app_user_model_id or ""
        title = None
        try:
            props = await session.try_get_media_properties_async()
            if props and props.title:
                title = f"{props.title} — {props.artist}" if props.artist else props.title
        except Exception:
            pass
        return app_id, title

    return asyncio.run(query())


def _exe_for_app_id(app_id: str):
    """Match a media session's app id (e.g. "Spotify.exe", "Chrome", "MSEdge",
    "SpotifyAB.SpotifyMusic_...!Spotify") to a running process name."""
    if not app_id:
        return None
    aid = app_id.lower()
    best = None
    for p in psutil.process_iter(["name"]):
        name = (p.info["name"] or "").lower()
        stem = name[:-4] if name.endswith(".exe") else name
        if len(stem) >= 3 and stem in aid and (best is None or len(stem) > len(best[:-4])):
            best = name
    return best


class ProcessCapture:
    def __init__(self, app_names):
        names = [a.strip().lower() for a in app_names if a.strip()]
        self.follow_media = names == ["media"]
        self.app_names = [] if self.follow_media else names
        self.now_playing = None  # "Title — Artist" in media mode
        self.device_name = "Windows media session" if self.follow_media else "apps: " + ", ".join(names)
        self._listeners = []
        self._taps = {}   # pid -> ProcTap
        self._bufs = {}   # pid -> bytearray of float32 stereo PCM
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._started = False

    def add_listener(self, fn):
        self._listeners.append(fn)

    def start(self):
        if self._started:
            return
        self._started = True
        self._stop.clear()
        print(f"[capture] Listening only to: {self.device_name}")
        threading.Thread(target=self._watch_apps, name="app-watcher", daemon=True).start()
        threading.Thread(target=self._mix_loop, name="app-mixer", daemon=True).start()

    def stop(self):
        self._stop.set()
        for tap in list(self._taps.values()):
            try:
                tap.close()
            except Exception:
                pass
        self._taps.clear()

    # --- finding the apps -------------------------------------------------

    def _root_pids(self):
        """One PID per running app: the top process of each app's process tree.
        (Browsers play audio from a child process, so we capture the whole tree.)"""
        roots = {}
        for p in psutil.process_iter(["pid", "name", "ppid"]):
            name = (p.info["name"] or "").lower()
            if name not in self.app_names:
                continue
            try:
                parent_name = psutil.Process(p.info["ppid"]).name().lower()
            except (psutil.Error, ValueError):
                parent_name = ""
            if parent_name != name:
                roots[p.info["pid"]] = name
        return roots

    def _watch_apps(self):
        # Re-check every few seconds so apps opened (or restarted) later are picked up.
        while not self._stop.is_set():
            if self.follow_media:
                self._update_media_app()
            roots = self._root_pids() if self.app_names else {}

            for pid, name in roots.items():
                if pid in self._taps:
                    continue
                with self._lock:
                    self._bufs[pid] = bytearray()
                try:
                    if StreamConfig is not None:
                        tap = ProcTap(pid, StreamConfig(), on_data=self._make_callback(pid))
                    else:
                        tap = ProcTap(pid, on_data=self._make_callback(pid))
                    tap.start()
                    self._taps[pid] = tap
                    fmt = ""
                    try:
                        fmt = f" format={tap.get_format()}"
                    except Exception:
                        pass
                    print(f"[capture] Hooked {name} (pid {pid}){fmt}")
                except Exception as e:
                    print(f"[capture] Couldn't hook {name} (pid {pid}): {e}")
                    with self._lock:
                        self._bufs.pop(pid, None)

            for pid in list(self._taps):
                if pid not in roots:  # app closed
                    tap = self._taps.pop(pid)
                    try:
                        tap.close()
                    except Exception:
                        pass
                    with self._lock:
                        self._bufs.pop(pid, None)
                    print(f"[capture] App with pid {pid} closed")

            self._stop.wait(2 if self.follow_media else 5)

    def _update_media_app(self):
        try:
            app_id, title = _current_media_session()
        except Exception as e:
            print(f"[capture] Couldn't read the Windows media session: {e}")
            return
        self.now_playing = title
        exe = _exe_for_app_id(app_id) if app_id else None
        new = [exe] if exe else []
        if new != self.app_names:
            if exe:
                print(f"[capture] Media session is now {app_id} -> capturing {exe}")
            elif app_id:
                print(f"[capture] Media session app '{app_id}' isn't a running process I can find")
            else:
                print("[capture] No media playing")
            self.app_names = new

    def _make_callback(self, pid):
        def on_data(pcm: bytes, frames: int = 0):
            if not pcm:
                return
            # Normalise to float32 stereo. proc-tap versions differ: 8 bytes/frame means
            # float32 stereo, 4 bytes/frame means int16 stereo.
            if frames and len(pcm) // frames == 4:
                data = (np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768).tobytes()
            else:
                data = pcm
            with self._lock:
                buf = self._bufs.get(pid)
                if buf is None:
                    return
                buf.extend(data)
                if len(buf) > MAX_BUFFER_BYTES:
                    del buf[: len(buf) - MAX_BUFFER_BYTES]
        return on_data

    # --- mixing all apps into one stream -----------------------------------

    def _mix_loop(self):
        next_tick = time.perf_counter()
        while not self._stop.is_set():
            next_tick += 0.02
            mixed = None
            with self._lock:
                for buf in self._bufs.values():
                    if len(buf) >= BLOCK_BYTES:
                        chunk = np.frombuffer(bytes(buf[:BLOCK_BYTES]), dtype=np.float32)
                        del buf[:BLOCK_BYTES]
                        mixed = chunk.copy() if mixed is None else mixed + chunk

            if mixed is not None:
                samples = (np.clip(mixed, -1.0, 1.0) * 32767).astype(np.int16).reshape(-1, 2)
                for fn in self._listeners:
                    try:
                        fn(samples, RATE)
                    except Exception as e:
                        print(f"[capture] listener error: {e}")

            delay = next_tick - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
            else:
                next_tick = time.perf_counter()  # fell behind; resync
