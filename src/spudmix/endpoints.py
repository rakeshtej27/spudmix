"""Take over the Windows sound path so everything goes through SpudMix.

Windows plays every app straight to its default device. SpudMix hears that sound through loopback capture and plays
its own mix, so without help you would hear both (the app directly, plus SpudMix's copy). Two things fix that:

* **Silence the original.** Loopback capture is taken before the device's mute and volume, so muting the device that
  is being captured silences the original sound but SpudMix still hears it. Only sound SpudMix routes is heard.
* **Make the faders absolute.** Every output device is held at 100 % with its mute off while SpudMix runs, so a
  fader at 0 dB means the device's full level instead of a share of whatever Windows volume happened to be set.

Everything touched is remembered in a small file and put back when the engine stops, the app closes, or on the next
start after a crash. A device that is both captured and played cannot be silenced (that would silence SpudMix too);
it is left alone and reported, and the fix is to make Windows default to a device that SpudMix does not play to.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from . import config


def _norm(name: str) -> str:
    return " ".join((name or "").lower().split())


def same_device(a: str, b: str) -> bool:
    a, b = _norm(a), _norm(b)
    return bool(a) and bool(b) and (a == b or a in b or b in a)


class WindowsBackend:
    """Render endpoints through pycaw/comtypes: id, friendly name, volume (0..1) and mute."""

    def __init__(self):
        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

        self._ctx, self._iface, self._util = CLSCTX_ALL, IAudioEndpointVolume, AudioUtilities
        self._enum = AudioUtilities.GetDeviceEnumerator()
        self._cache: dict[str, object] = {}

    def devices(self) -> list[tuple[str, str]]:
        out = []
        coll = self._enum.EnumAudioEndpoints(0, 1)                    # render, active
        for i in range(coll.GetCount()):
            dev = coll.Item(i)
            try:
                out.append((dev.GetId(), self._util.CreateDevice(dev).FriendlyName))
                self._cache[dev.GetId()] = dev
            except Exception:
                continue
        return out

    def default(self) -> str:
        try:
            return self._enum.GetDefaultAudioEndpoint(0, 1).GetId()
        except Exception:
            return ""

    def _volume(self, dev_id: str):
        from ctypes import POINTER, cast

        dev = self._cache.get(dev_id)
        if dev is None:
            self.devices()
            dev = self._cache[dev_id]
        return cast(dev.Activate(self._iface._iid_, self._ctx, None), POINTER(self._iface))

    def get(self, dev_id: str) -> tuple[float, bool]:
        v = self._volume(dev_id)
        return float(v.GetMasterVolumeLevelScalar()), bool(v.GetMute())

    def set(self, dev_id: str, volume: float | None = None, muted: bool | None = None) -> None:
        v = self._volume(dev_id)
        if volume is not None:
            v.SetMasterVolumeLevelScalar(max(0.0, min(1.0, volume)), None)
        if muted is not None:
            v.SetMute(1 if muted else 0, None)


def default_backend():
    if sys.platform != "win32":
        return None
    try:
        return WindowsBackend()
    except Exception:
        return None


class EndpointControl:
    def __init__(self, backend=None, state_path: Path | None = None):
        self.backend = backend if backend is not None else default_backend()
        self.path = state_path or config.config_path().with_name("endpoints.json")
        self.saved: dict[str, list] = self._read()                    # id -> [volume, muted] before we touched it
        self.notice = ""
        self._plan: tuple | None = None

    @property
    def available(self) -> bool:
        return self.backend is not None

    # -- crash safety -----------------------------------------------------------------------------------
    def _read(self) -> dict:
        try:
            return json.loads(self.path.read_text())
        except Exception:
            return {}

    def _write(self) -> None:
        try:
            if self.saved:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.write_text(json.dumps(self.saved))
            else:
                self.path.unlink(missing_ok=True)
        except Exception:
            pass

    def recover(self) -> None:
        """Put devices back after a run that never got to release them (crash, power cut)."""
        if self.saved and self.available:
            self.release()

    # -- the plan -----------------------------------------------------------------------------------------
    def plan(self, mixer, mute_original: bool = True, lock_volume: bool = True) -> dict:
        """Work out which endpoints to hold at 100 % and which to silence. Returns ids and any conflict names."""
        devs = self.backend.devices()
        default_id = self.backend.default()

        def ids_for(name: str) -> set[str]:
            if not name:
                return {default_id} if default_id else set()
            return {i for i, n in devs if same_device(n, name)}

        play: set[str] = set()
        for o in mixer.outputs.values():
            if o.kind == "group":
                for sp in o.speakers.values():
                    play |= ids_for(sp.get("device", ""))
            else:
                play |= ids_for(o.device)
        heard: set[str] = set()                                       # devices whose sound SpudMix is picking up
        for s in mixer.sources.values():
            if s.kind == "system":
                heard |= ids_for(s.device)
            elif s.kind == "app":
                heard |= {default_id} if default_id else set()        # apps play to the Windows default device
        names = dict(devs)
        silence = (heard - play) if mute_original else set()
        conflict = sorted(names[i] for i in (heard & play) if i in names) if mute_original else []
        return {"lock": sorted(play) if lock_volume else [], "silence": sorted(silence), "conflict": conflict}

    # -- apply / undo -------------------------------------------------------------------------------------------
    def engage(self, mixer, mute_original: bool = True, lock_volume: bool = True) -> None:
        if not self.available:
            return
        try:
            plan = self.plan(mixer, mute_original, lock_volume)
            key = (tuple(plan["lock"]), tuple(plan["silence"]), tuple(plan["conflict"]))
            for dev_id in (*plan["lock"], *plan["silence"]):
                if dev_id not in self.saved:
                    vol, muted = self.backend.get(dev_id)
                    self.saved[dev_id] = [vol, muted]
                    self._write()
            for dev_id in plan["lock"]:                               # held every pass: a volume key cannot undo it
                self.backend.set(dev_id, volume=1.0, muted=False)
            for dev_id in plan["silence"]:
                self.backend.set(dev_id, muted=True)
            if self._plan is not None and key != self._plan:          # a device left the plan: give it back
                gone = (set(self._plan[0]) | set(self._plan[1])) - set(key[0]) - set(key[1])
                for dev_id in gone:
                    self._restore(dev_id)
            self._plan = key
            self.notice = ("Cannot silence " + ", ".join(plan["conflict"]) + " (it is also an output): set another "
                           "device as the Windows default") if plan["conflict"] else ""
        except Exception as e:
            self.notice = f"Windows volume control unavailable ({type(e).__name__})"

    def _restore(self, dev_id: str) -> None:
        vol, muted = self.saved.pop(dev_id, (None, None))
        if vol is None:
            return
        try:
            self.backend.set(dev_id, volume=vol, muted=muted)
        except Exception:
            pass

    def release(self) -> None:
        if not self.available or (not self.saved and self._plan is None):
            return
        for dev_id in list(self.saved):
            self._restore(dev_id)
        self.saved = {}
        self._plan = None
        self.notice = ""
        self._write()
