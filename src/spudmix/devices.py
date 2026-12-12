"""Device and app discovery: one clean entry per physical device, friendly names, running-app lookup."""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass

_HOST_RANK = {"Windows WASAPI": 0, "Core Audio": 0, "ALSA": 1, "PulseAudio": 0, "JACK Audio Connection Kit": 2,
              "Windows DirectSound": 3, "MME": 4, "Windows WDM-KS": 9}
_SKIP = ("sound mapper", "primary sound", "microsoft sound")
_PAREN = re.compile(r"^(.*?)\s*\((.*)\)\s*$")


@dataclass(frozen=True)
class Device:
    name: str            # full system name, used as identity ("" = default device)
    label: str           # short friendly label, e.g. "Speakers"
    detail: str          # what was in the brackets, e.g. "Realtek(R) Audio"
    hostapi: str
    max_in: int
    max_out: int
    rate: float
    index: int           # current PortAudio index (never persisted)
    bluetooth: bool = False
    calls_only: bool = False


def friendly(raw: str) -> tuple[str, str]:
    m = _PAREN.match(raw)
    if m and m.group(1):
        return m.group(1).strip(), m.group(2).strip()
    return raw.strip(), ""


def is_bluetooth(raw: str) -> tuple[bool, bool]:
    low = raw.lower()
    calls = any(k in low for k in ("hands-free", "hands free", "handsfree", "hfp", "ag audio"))
    return calls or "bluetooth" in low or any(k in low for k in ("airpods", "buds", "wh-1000", "wf-1000")), calls


def _key(name: str) -> str:
    return re.sub(r"\W+", "", name.lower())[:28]      # MME truncates names to 31 chars


def dedupe(devices: list[Device]) -> list[Device]:
    """Keep one entry per physical device. On Windows only WASAPI is listed (MME, DirectSound and WDM-KS show the
    same hardware again under different names); elsewhere the best host API wins."""
    if any(d.hostapi == "Windows WASAPI" for d in devices):
        devices = [d for d in devices if d.hostapi == "Windows WASAPI"]
    best: dict[str, Device] = {}
    for d in devices:
        if any(s in d.name.lower() for s in _SKIP):
            continue
        k = _key(d.name)
        cur = best.get(k)
        if cur is None or _HOST_RANK.get(d.hostapi, 5) < _HOST_RANK.get(cur.hostapi, 5):
            best[k] = d
    return list(best.values())


def display_labels(devs: list[Device]) -> dict[str, str]:
    """name -> label shown to the person. Two devices that would both read 'Speakers' get their detail added, and any
    that are still identical get a number, so no two entries ever look the same."""
    count: dict[str, int] = {}
    for d in devs:
        count[d.label.lower()] = count.get(d.label.lower(), 0) + 1
    out: dict[str, str] = {}
    seen: dict[str, int] = {}
    for d in devs:
        label = d.label if count[d.label.lower()] == 1 or not d.detail else f"{d.label} ({d.detail})"
        n = seen[label.lower()] = seen.get(label.lower(), 0) + 1
        out[d.name] = label if n == 1 else f"{label} {n}"
    return out


def _query() -> list[Device]:
    import sounddevice as sd

    apis = [a["name"] for a in sd.query_hostapis()]
    out = []
    for i, d in enumerate(sd.query_devices()):
        bt, calls = is_bluetooth(d["name"])
        label, detail = friendly(d["name"])
        out.append(Device(d["name"], label, detail, apis[d["hostapi"]], d["max_input_channels"],
                          d["max_output_channels"], float(d["default_samplerate"]), i, bt, calls))
    return out


def list_devices(kind: str) -> list[Device]:
    """kind: 'in' or 'out'. Default device first, call-quality Bluetooth endpoints last."""
    raw = [d for d in _query() if (d.max_in if kind == "in" else d.max_out) > 0]
    devs = dedupe(raw)
    default = default_name(kind)
    devs.sort(key=lambda d: (d.calls_only, d.name != default, d.label.lower()))
    return devs


def default_name(kind: str) -> str:
    try:
        import sounddevice as sd

        idx = sd.default.device[0 if kind == "in" else 1]
        return sd.query_devices(idx)["name"] if idx is not None and idx >= 0 else ""
    except Exception:
        return ""


def resolve(name: str, kind: str) -> Device | None:
    """Find the current device for a saved name. '' means the system default."""
    allowed = [d for d in _query() if (d.max_in if kind == "in" else d.max_out) > 0]
    if not allowed:
        return None
    target = name or default_name(kind)
    pool = sorted(allowed, key=lambda d: _HOST_RANK.get(d.hostapi, 5))
    for pred in (lambda d: d.name == target, lambda d: _key(d.name) == _key(target),
                 lambda d: bool(target) and _key(target)[:20] in _key(d.name)):
        for d in pool:
            if pred(d):
                return d
    return pool[0] if not name else None


# ---- apps that are playing audio (Windows) ---------------------------------------------------------
_NICE = {"msedge": "Edge", "chrome": "Chrome", "firefox": "Firefox", "brave": "Brave", "opera": "Opera",
         "spotify": "Spotify", "vlc": "VLC", "discord": "Discord", "teams": "Teams", "ms-teams": "Teams",
         "zoom": "Zoom", "obs64": "OBS", "steam": "Steam", "wmplayer": "Media Player", "foobar2000": "foobar2000"}


@dataclass(frozen=True)
class AppInfo:
    exe: str
    label: str
    playing: bool
    pid: int


def app_label(exe: str) -> str:
    stem = exe[:-4] if exe.lower().endswith(".exe") else exe
    return _NICE.get(stem.lower(), stem.replace("_", " ").replace("-", " ").title())


def apps_supported() -> bool:
    return sys.platform == "win32"


def list_apps() -> list[AppInfo]:
    """Apps that currently hold an audio session; the ones producing sound right now come first."""
    if not apps_supported():
        return []
    try:
        from pycaw.pycaw import AudioUtilities
    except Exception:
        return []
    found: dict[str, AppInfo] = {}
    try:
        sessions = AudioUtilities.GetAllSessions()
    except Exception:
        return []
    for s in sessions:
        try:
            proc = s.Process
            if proc is None or not s.ProcessId:
                continue
            exe = proc.name()
            playing = int(s.State) == 1
            key = app_label(exe).lower()                     # helper executables of one app read the same
            prev = found.get(key)
            if prev is None or (playing and not prev.playing):
                found[key] = AppInfo(exe, app_label(exe), playing, root_pid(proc))
        except Exception:
            continue
    return sorted(found.values(), key=lambda a: (not a.playing, a.label.lower()))


def root_pid(proc) -> int:
    """Top-most ancestor with the same executable name: capturing that process tree includes helper processes."""
    try:
        name = proc.name()
        cur = proc
        while True:
            parent = cur.parent()
            if parent is None or parent.name() != name:
                return cur.pid
            cur = parent
    except Exception:
        return proc.pid


def find_app_pid(exe: str) -> int | None:
    """Root process of an app: one cheap pass over the process list (name and parent come from a single snapshot)."""
    if not apps_supported():
        return None
    try:
        import psutil
    except Exception:
        return None
    want = exe.lower()
    match: dict[int, int | None] = {}
    for p in psutil.process_iter(["name", "ppid"]):
        try:
            info = p.info
            if (info.get("name") or "").lower() == want:
                match[p.pid] = info.get("ppid")
        except Exception:
            continue
    if not match:
        return None
    roots = [pid for pid, parent in match.items() if parent not in match]      # helpers have a same-named parent
    return min(roots) if roots else min(match)
