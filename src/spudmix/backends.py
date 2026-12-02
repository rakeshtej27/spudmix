"""Audio backends: each one owns a hardware/OS stream and a DriftRing that bridges it to the mixer clock.

Backends never raise from start(): they record a state ("ok", "waiting", "error") and a human-readable message,
so one broken device can never take the rest of the mixer down.
"""
from __future__ import annotations

import atexit
import threading
import time
from dataclasses import dataclass

import numpy as np

from . import devices
from .dsp import LAYOUTS, Upmixer
from .ring import DriftRing


@dataclass(frozen=True)
class Config:
    fs: int = 48000
    block: int = 512
    in_blocks: float = 3.0       # input ring target, in blocks
    out_blocks: float = 3.0      # output ring target, in blocks
    dev_latency: float = 0.03    # latency requested from the device, seconds (0 = let PortAudio choose "high")
    bits: str = "float32"        # sample format when opening a device exclusively: float32 | int32 | int24 | int16
    exclusive: bool = False      # WASAPI exclusive mode (bit-perfect format, lower latency, locks the device)


class Backend:
    ring: DriftRing | None = None
    state = "starting"
    message = ""

    def start(self) -> None: ...
    def stop(self) -> None: ...


def friendly_error(exc: Exception) -> str:
    text = str(exc)
    for code, msg in (("-9985", "The device is busy (another app may be using it exclusively)"),
                      ("-9996", "The device was not found - is it connected and switched on?"),
                      ("-9997", "The device rejected the audio format"),
                      ("-9998", "The device doesn't offer that many channels. For surround, set the speaker layout in Windows "
                                 "(Sound > device > Configure)"),
                      ("-9999", "Windows reported an unexpected host error")):
        if code in text:
            return msg
    return text.splitlines()[0][:140] if text else exc.__class__.__name__


def _stereo(x: np.ndarray) -> np.ndarray:
    if x.shape[1] == 1:
        return np.repeat(x, 2, axis=1)
    return x[:, :2]


# ---- PortAudio via sounddevice: microphones and playback devices ------------------------------------
BITS = {"float32": "32-bit float", "int32": "32-bit", "int24": "24-bit", "int16": "16-bit"}


def _attempts(dev: devices.Device, kind: str, cfg: Config, want: int = 2):
    """Formats to try, best first: (rate, channels, wasapi settings, dtype, exclusive).

    Shared mode lets Windows resample (auto_convert), which is what Bluetooth needs. Exclusive mode asks for the
    exact rate / bit depth and falls back to shared mode if the device refuses.
    """
    import sounddevice as sd

    caps = dev.max_in if kind == "in" else dev.max_out
    ch = want if caps >= want else caps
    wasapi = "WASAPI" in dev.hostapi
    auto = sd.WasapiSettings(auto_convert=True) if wasapi else None
    out: list = []
    if cfg.exclusive and wasapi and kind == "out":
        out.append((cfg.fs, ch, sd.WasapiSettings(exclusive=True), cfg.bits, True))
    native = int(dev.rate)
    for rate, chans, extra in ((native, ch, auto), (cfg.fs, ch, auto), (native, ch, None), (cfg.fs, ch, None),
                               (native, 2, auto), (native, min(2, caps), None)):
        if chans > 0:
            out.append((rate, chans, extra, "float32", False))
    seen, uniq = set(), []
    for rate, chans, extra, dtype, excl in out:
        key = (rate, chans, extra is not None, dtype, excl)
        if key not in seen:
            seen.add(key)
            uniq.append((rate, chans, extra, dtype, excl))
    return uniq


def _latency(cfg: Config):
    return cfg.dev_latency if cfg.dev_latency > 0 else "high"


class _SdBackend(Backend):
    KIND = "in"
    WANT = 2

    def __init__(self, device: str, cfg: Config):
        self.device, self.cfg = device, cfg
        self.stream = None
        self.format = ""

    def _open(self, make_stream, make_ring):
        try:
            dev = devices.resolve(self.device, self.KIND)
        except Exception as e:           # PortAudio missing entirely
            self.state, self.message = "error", friendly_error(e)
            return
        if dev is None:
            self.state, self.message = "error", "Device not found - is it connected?"
            return
        last = None
        for rate, chans, extra, dtype, exclusive in _attempts(dev, self.KIND, self.cfg, self.WANT):
            try:
                ring = make_ring(rate)
                stream = make_stream(dev, rate, chans, extra, dtype, ring)
                stream.start()
                self.ring, self.stream = ring, stream
                note = f"{rate / 1000:g} kHz"
                if self.KIND == "out":
                    note += f" · {chans} ch" if chans > 2 else ""
                    note += f" · {BITS.get(dtype, dtype)} exclusive" if exclusive else ""
                self.state, self.message = "ok", note
                return
            except Exception as e:           # try the next format
                last = e
        self.state, self.message = "error", friendly_error(last) if last else "Could not open device"

    def stop(self) -> None:
        s, self.stream = self.stream, None
        if s is not None:
            try:
                s.stop()
                s.close()
            except Exception:
                pass
        self.state = "stopped"


class DeviceInput(_SdBackend):
    KIND = "in"

    def start(self) -> None:
        import sounddevice as sd

        cfg = self.cfg

        def make_ring(rate):
            r = DriftRing(rate, cfg.fs, int(cfg.block * cfg.in_blocks * rate / cfg.fs))
            r.prime(r.target)
            return r

        def make_stream(dev, rate, chans, extra, dtype, ring):
            def cb(indata, frames, t, status):
                ring.write(_stereo(indata))
            return sd.InputStream(device=dev.index, samplerate=rate, channels=chans, dtype="float32",
                                  latency=_latency(cfg), callback=cb, extra_settings=extra)

        self._open(make_stream, make_ring)


def _to_device(x: np.ndarray, dtype: str):
    """float32 (frames, channels) -> what the stream wants. int24 is returned as packed little-endian bytes."""
    if dtype == "float32":
        return x
    x = np.clip(x, -1.0, 1.0)
    if dtype == "int16":
        return (x * 32767.0).astype(np.int16)
    if dtype == "int32":
        return (x.astype(np.float64) * 2147483647.0).astype(np.int32)
    pcm = (x.astype(np.float64) * 8388607.0).astype("<i4")
    return pcm.view(np.uint8).reshape(len(x), x.shape[1], 4)[:, :, :3].reshape(-1)


class DeviceOutput(_SdBackend):
    KIND = "out"

    def __init__(self, device: str, cfg: Config, layout: str = "stereo", upmix: str = "matrix"):
        super().__init__(device, cfg)
        self.layout, self.upmix = layout, upmix
        self.WANT = LAYOUTS.get(layout, 2)

    def start(self) -> None:
        import sounddevice as sd

        cfg = self.cfg

        def make_ring(rate):
            r = DriftRing(cfg.fs, rate, int(cfg.block * cfg.out_blocks))
            r.prime(r.target)
            return r

        def make_stream(dev, rate, chans, extra, dtype, ring):
            up = Upmixer(chans, self.upmix, rate) if chans > 2 else None

            def cb(outdata, frames, t, status):
                blk = ring.read(frames)
                if chans == 1:
                    blk = blk.mean(axis=1, keepdims=True)
                elif up is not None:
                    blk = up.process(blk)
                elif chans > 2:
                    blk = np.pad(blk, ((0, 0), (0, chans - 2)))
                data = _to_device(blk, dtype)
                if dtype == "int24":
                    np.frombuffer(outdata, dtype=np.uint8)[: data.size] = data
                else:
                    outdata[:] = data
            return sd.OutputStream(device=dev.index, samplerate=rate, channels=chans, dtype=dtype,
                                   latency=_latency(cfg), callback=cb, extra_settings=extra)

        self._open(make_stream, make_ring)


# ---- Windows: system audio (WASAPI loopback) --------------------------------------------------------
_pa = None
_pa_lock = threading.Lock()


def _pyaudio():
    global _pa
    with _pa_lock:
        if _pa is None:
            import pyaudiowpatch as pyaudio

            _pa = pyaudio.PyAudio()
            atexit.register(lambda: _pa.terminate())
        return _pa


class LoopbackInput(Backend):
    """Everything that plays through one output device."""

    def __init__(self, device: str, cfg: Config):
        self.device, self.cfg = device, cfg
        self.stream = None

    def _find(self, pa):
        loops = list(pa.get_loopback_device_info_generator())
        if self.device:
            for d in loops:
                if self.device.lower() in d["name"].lower():
                    return d
            for d in loops:
                if devices.friendly(self.device)[0].lower() in d["name"].lower():
                    return d
            return None
        return pa.get_default_wasapi_loopback()

    def start(self) -> None:
        try:
            import pyaudiowpatch as pyaudio

            pa = _pyaudio()
            info = self._find(pa)
            if info is None:
                self.state, self.message = "error", "That output device is not available for system audio capture"
                return
            rate, chans = int(info["defaultSampleRate"]), max(1, int(info["maxInputChannels"]))
            cfg = self.cfg
            ring = DriftRing(rate, cfg.fs, int(cfg.block * cfg.in_blocks * rate / cfg.fs))
            ring.prime(ring.target)

            def cb(in_data, frame_count, time_info, status):
                x = np.frombuffer(in_data, dtype=np.float32).reshape(-1, chans)
                ring.write(_stereo(x))
                return None, pyaudio.paContinue

            self.stream = pa.open(format=pyaudio.paFloat32, channels=chans, rate=rate, input=True,
                                  input_device_index=info["index"], frames_per_buffer=512, stream_callback=cb)
            self.ring = ring
            self.state, self.message = "ok", "Capturing system audio"
        except ImportError:
            self.state, self.message = "error", "System audio capture needs Windows (PyAudioWPatch)"
        except Exception as e:
            self.state, self.message = "error", friendly_error(e)

    def stop(self) -> None:
        s, self.stream = self.stream, None
        if s is not None:
            try:
                s.stop_stream()
                s.close()
            except Exception:
                pass
        self.state = "stopped"


# ---- Windows: one application's audio (process loopback) --------------------------------------------
class AppInput(Backend):
    """Audio of a single app (and its helper processes). Attaches automatically whenever the app is running."""

    def __init__(self, exe: str, cfg: Config):
        self.exe, self.cfg = exe, cfg
        self._cap = None
        self._pid = None
        self._stop = threading.Event()
        self._thread = None

    def start(self) -> None:
        if not devices.apps_supported():
            self.state, self.message = "error", "Per-app capture needs Windows 10 (version 2004) or Windows 11"
            return
        cfg = self.cfg
        self.ring = DriftRing(cfg.fs, cfg.fs, int(cfg.block * cfg.in_blocks))
        self.ring.prime(self.ring.target)
        self.state, self.message = "waiting", f"Waiting for {devices.app_label(self.exe)}"
        self._stop.clear()
        self._thread = threading.Thread(target=self._watch, daemon=True, name=f"app-{self.exe}")
        self._thread.start()

    def _on_data(self, pcm: bytes, frames: int) -> None:
        x = np.frombuffer(pcm, dtype=np.float32)
        if x.size:
            self.ring.write(x.reshape(-1, 2))

    def _attach(self, pid: int) -> None:
        from proctap import ProcessAudioCapture

        cap = ProcessAudioCapture(pid, on_data=self._on_data)
        cap.start()
        self._cap, self._pid = cap, pid
        self.state, self.message = "ok", f"Capturing {devices.app_label(self.exe)}"

    def _detach(self) -> None:
        cap, self._cap, self._pid = self._cap, None, None
        if cap is not None:
            try:
                cap.stop()
            except Exception:
                pass

    def _watch(self) -> None:
        while not self._stop.is_set():
            try:
                pid = devices.find_app_pid(self.exe)
                if self._cap is not None and (pid != self._pid or not self._cap.is_running):
                    self._detach()
                if pid and self._cap is None:
                    self._attach(pid)
                elif not pid and self._cap is None:
                    self.state, self.message = "waiting", f"Waiting for {devices.app_label(self.exe)}"
            except ImportError:
                self.state, self.message = "error", "Per-app capture library (proc-tap) is not installed"
                return
            except Exception as e:
                self._detach()
                self.state, self.message = "error", friendly_error(e)
            self._stop.wait(1.5)

    def stop(self) -> None:
        self._stop.set()
        self._detach()
        self.state = "stopped"


def default_factory(slot: str, spec: dict, cfg: Config) -> Backend:
    if slot == "out":
        return DeviceOutput(spec.get("device", ""), cfg, spec.get("layout", "stereo"), spec.get("upmix", "matrix"))
    kind = spec["kind"]
    if kind == "mic":
        return DeviceInput(spec.get("device", ""), cfg)
    if kind == "system":
        return LoopbackInput(spec.get("device", ""), cfg)
    return AppInput(spec.get("app", ""), cfg)


__all__ = ["Backend", "Config", "default_factory", "time"]
