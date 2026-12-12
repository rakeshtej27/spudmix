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
import threading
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
        import comtypes
        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

        self._com = comtypes
        self._ctx, self._iface, self._util = CLSCTX_ALL, IAudioEndpointVolume, AudioUtilities
        self._enum = AudioUtilities.GetDeviceEnumerator()
        self._cache: dict[str, object] = {}
        self._sessions: dict[str, object] = {}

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

    def sessions(self) -> list[tuple[str, str]]:
        """Running audio sessions as ("session:<pid>", "<exe name>")."""
        out = []
        for ses in self._util.GetAllSessions():
            try:
                name = ses.Process.name() if ses.Process else ""
                if name and ses.ProcessId:
                    out.append((f"session:{ses.ProcessId}", name))
                    self._sessions[f"session:{ses.ProcessId}"] = ses
            except Exception:
                continue
        return out

    def get_session(self, key: str) -> bool:
        return bool(self._sessions[key].SimpleAudioVolume.GetMute())

    def set_session(self, key: str, muted: bool) -> None:
        self._sessions[key].SimpleAudioVolume.SetMute(1 if muted else 0, None)

    def close(self) -> None:
        """Drop every COM object before the thread's COM apartment is torn down, so nothing is freed afterwards."""
        import gc

        self._cache.clear()
        self._sessions.clear()
        self._enum = None
        gc.collect()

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


def snapshot(mixer) -> dict:
    """The few facts the plan needs, copied out of the mixer so a worker thread never touches live GUI objects."""
    outs = []
    for o in mixer.outputs.values():
        if o.kind == "group":
            outs += [sp.get("device", "") for sp in o.speakers.values()]
        else:
            outs.append(o.device)
    return {"outputs": outs, "sources": [(s.kind, s.device) for s in mixer.sources.values()],
            "apps": sorted({s.app.lower() for s in mixer.sources.values() if s.kind == "app" and s.app})}


class EndpointControl:
    """Windows volume control. `apply()` hands the work to one background thread, so a slow or stuck Bluetooth
    device can never freeze the window. Tests call engage()/release() directly with a fake backend instead."""

    def __init__(self, backend=None, state_path: Path | None = None, threaded: bool = False, isolated: bool = False):
        self._threaded = threaded
        self._isolated = isolated                       # the real app: all Windows audio objects live in a child process
        self._proc = None
        self._conn = None
        self.backend = backend if backend is not None else (None if (threaded or isolated) else default_backend())
        self._want = None
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self._alive = False
        self.path = state_path or config.config_path().with_name("endpoints.json")
        self.saved: dict[str, list] = self._read()                    # id -> [volume, muted] before we touched it
        self.notice = ""
        self._plan: tuple | None = None

    @property
    def available(self) -> bool:
        return self.backend is not None

    # -- the helper process -------------------------------------------------------------------------------------
    def _start_process(self) -> None:
        import multiprocessing as mp

        ctx = mp.get_context("spawn")
        parent, child = ctx.Pipe()
        self._proc = ctx.Process(target=_child_main, args=(child, str(self.path)), name="spudmix-endpoints", daemon=True)
        self._proc.start()
        child.close()
        self._conn = parent

    def _send(self, msg) -> None:
        try:
            if self._proc is None or not self._proc.is_alive():
                self._conn = None
                self._start_process()
            self._conn.send(msg)
            while self._conn.poll():                      # notices coming back (e.g. a device that cannot be silenced)
                kind, value = self._conn.recv()
                if kind == "notice":
                    self.notice = value
        except Exception:
            pass

    # -- the worker thread --------------------------------------------------------------------------------------
    def apply(self, mixer, mute_original: bool, lock_volume: bool, hide_apps: bool = False) -> None:
        """Ask for the takeover to match the mixer (or, with every option off, to be undone). Never blocks."""
        any_on = mute_original or lock_volume or hide_apps
        want = (snapshot(mixer), mute_original, lock_volume, hide_apps) if any_on else None
        if self._isolated:
            if want is None and self._proc is None and not self.saved:
                return
            self._send(("want", want))
            return
        with self._lock:
            self._want = want
        if want is None and self._thread is None and not self.saved:
            return
        if self._thread is None:
            self._alive = True
            self._thread = threading.Thread(target=self._run, name="spudmix-endpoints", daemon=True)
            self._thread.start()
        self._wake.set()

    def _run(self) -> None:
        try:
            if self.backend is None:
                self.backend = default_backend()
            while self._alive:
                with self._lock:
                    want = self._want
                try:
                    if want is None:
                        self.release()
                    else:
                        self.engage(*want)
                except Exception:
                    pass
                self._wake.wait(1.0)
                self._wake.clear()
        finally:
            try:
                self.release()
            except Exception:
                pass
            close = getattr(self.backend, "close", None)
            if close:
                try:
                    close()
                except Exception:
                    pass
            self.backend = None

    def shutdown(self) -> None:
        """Undo everything and stop the helper (waits briefly so the levels are back before the app exits)."""
        if self._isolated:
            if self._proc is not None:
                self._send(("stop", None))
                self._proc.join(5.0)
                if self._proc.is_alive():
                    self._proc.terminate()                # the saved file lets the next start put the levels back
                self._proc = None
            return
        with self._lock:
            self._want = None
        self._alive = False
        self._wake.set()
        t, self._thread = self._thread, None
        if t is not None:
            t.join(4.0)
        elif self.available:
            self.release()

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
    def plan(self, snap: dict, mute_original: bool = True, lock_volume: bool = True) -> dict:
        """Work out which endpoints to hold at 100 % and which to silence. Returns ids and any conflict names."""
        devs = self.backend.devices()
        default_id = self.backend.default()

        def ids_for(name: str) -> set[str]:
            if not name:
                return {default_id} if default_id else set()
            return {i for i, n in devs if same_device(n, name)}

        play: set[str] = set()
        for name in snap["outputs"]:
            play |= ids_for(name)
        heard: set[str] = set()                                       # devices whose sound SpudMix is picking up
        for kind, device in snap["sources"]:
            if kind == "system":
                heard |= ids_for(device)
            elif kind == "app":
                heard |= {default_id} if default_id else set()        # apps play to the Windows default device
        names = dict(devs)
        silence = (heard - play) if mute_original else set()
        conflict = sorted(names[i] for i in (heard & play) if i in names) if mute_original else []
        return {"lock": sorted(play) if lock_volume else [], "silence": sorted(silence), "conflict": conflict}

    # -- apply / undo -------------------------------------------------------------------------------------------
    def engage(self, snap: dict, mute_original: bool = True, lock_volume: bool = True, hide_apps: bool = False) -> None:
        if not self.available:
            return
        try:
            plan = self.plan(snap, mute_original, lock_volume)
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
            self._hide_apps(snap, hide_apps)
            self.notice = ("Cannot silence " + ", ".join(plan["conflict"]) + " (it is also an output): set another "
                           "device as the Windows default") if plan["conflict"] else ""
        except Exception as e:
            self.notice = f"Windows volume control unavailable ({type(e).__name__})"

    def _hide_apps(self, snap: dict, on: bool) -> None:
        """Mute the apps SpudMix is capturing at the app itself, so a stream or recording that listens to the
        whole PC hears SpudMix's copy only. Sessions come and go, so this runs on every pass."""
        want: set[str] = set()
        if on and snap.get("apps"):
            names = set(snap["apps"])
            want = {key for key, name in self.backend.sessions() if name.lower() in names}
        for key in want - set(self.saved):
            self.saved[key] = [None, self.backend.get_session(key)]
            self._write()
            self.backend.set_session(key, True)
        for key in [k for k in self.saved if k.startswith("session:") and k not in want]:
            self._restore(key)

    def _restore(self, dev_id: str) -> None:
        vol, muted = self.saved.pop(dev_id, (None, None))
        try:
            if dev_id.startswith("session:"):
                self.backend.set_session(dev_id, bool(muted))
            elif vol is not None:
                self.backend.set(dev_id, volume=vol, muted=muted)
        except Exception:
            pass                                      # the app or device is gone: nothing left to put back

    def release(self) -> None:
        if not self.available or (not self.saved and self._plan is None):
            return
        for dev_id in list(self.saved):
            self._restore(dev_id)
        self.saved = {}
        self._plan = None
        self.notice = ""
        self._write()


def serve(conn, backend, path) -> None:
    """The helper's loop: keep the Windows volumes matching the latest request, tell the app about problems."""
    ec = EndpointControl(backend, Path(path))
    want, last = None, ""
    while True:
        try:
            if conn.poll(1.0):
                kind, value = conn.recv()
                if kind == "stop":
                    break
                want = value
        except (EOFError, OSError):
            break
        try:
            ec.release() if want is None else ec.engage(*want)
        except Exception:
            pass
        if ec.notice != last:
            last = ec.notice
            try:
                conn.send(("notice", last))
            except Exception:
                break
    try:
        ec.release()
    except Exception:
        pass


def _child_main(conn, path: str) -> None:
    backend = default_backend()
    try:
        serve(conn, backend, path)
    finally:
        # leave without a tidy-up: freeing Windows audio objects during interpreter shutdown is what crashes
        import os

        os._exit(0)
