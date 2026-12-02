"""`spudmix --diagnose`: print what the audio system looks like, to help debug device problems."""
from __future__ import annotations

import sys

from . import devices


def diagnose() -> int:
    print(f"Python {sys.version.split()[0]} on {sys.platform}")
    try:
        import sounddevice as sd

        print(f"PortAudio: {sd.get_portaudio_version()[1]}")
        for kind, title in (("in", "Inputs"), ("out", "Outputs")):
            print(f"\n{title}:")
            for d in devices.list_devices(kind):
                tag = " [Bluetooth hands-free: call quality only]" if d.calls_only else " [Bluetooth]" if d.bluetooth else ""
                print(f"  - {d.name}  ({d.hostapi}, {d.rate:.0f} Hz){tag}")
    except Exception as e:
        print(f"Could not list devices: {e}")
    print("\nSystem audio capture:", end=" ")
    try:
        import pyaudiowpatch  # noqa: F401
        print("available")
    except Exception as e:
        print(f"unavailable ({e})")
    print("Per-app capture:", end=" ")
    try:
        import proctap  # noqa: F401
        print("available" if devices.apps_supported() else "Windows only")
    except Exception as e:
        print(f"unavailable ({e})")
    if devices.apps_supported():
        print("\nApps with an audio session:")
        for a in devices.list_apps():
            print(f"  - {a.label} ({a.exe}) {'PLAYING' if a.playing else 'silent'}")
    return 0
