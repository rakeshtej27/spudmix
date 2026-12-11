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
    status = 0
    try:
        import proctap  # noqa: F401

        if devices.apps_supported():
            from proctap.backends.windows import WindowsBackend  # noqa: F401
        print("available" if devices.apps_supported() else "Windows only")
    except Exception as e:
        print(f"unavailable ({e})")
        status = 1 if devices.apps_supported() else 0
    if devices.apps_supported():
        print("\nApps with an audio session:")
        for a in devices.list_apps():
            print(f"  - {a.label} ({a.exe}) {'PLAYING' if a.playing else 'silent'}")
    return status


def selftest(device: str = "", seconds: int = 20) -> int:
    """Run the audio engine with no window at all and report glitches. Tells engine problems from window problems."""
    import time

    from .mixer import Mixer
    from .remote import RemoteEngine

    m = Mixer()
    out = m.add_output(device or "Default output", device)
    eng = RemoteEngine(m)
    print(f"Self-test: tone through '{device or 'the default output'}' for {seconds} s, engine in its own process...")
    eng.start()
    end = time.time() + 10
    while time.time() < end and eng.status(out)[0] != "ok":
        time.sleep(0.2)
    state, msg = eng.status(out)
    if state != "ok":
        print(f"Could not open the output: {msg or state}")
        eng.close()
        return 1
    eng.test_tone(out, seconds)
    for _ in range(seconds):
        time.sleep(1.0)
    rows, (glitches, extra), (gap, cost) = eng.stream_stats(), eng.stats(), eng.mix_stats()
    eng.close()
    for r in rows:
        print(f"  {r['name']}: {r['message']} | buffer {r['fill_ms']:.0f}/{r['target_ms']:.0f} ms | device "
              f"{r['device_ms']:.0f} ms | callback max {r['callback_ms']:.2f} ms | glitches {r['underruns']}")
    print(f"  mix thread: longest wait {gap:.0f} ms, longest block {cost:.1f} ms; extra buffer {extra:.0f} ms")
    if glitches == 0:
        print("Result: clean, no glitches. If the app still crackles, the cause is an input or setting, not the engine.")
    else:
        print(f"Result: {glitches} glitches. Copy this text and send it along.")
    return 0 if glitches == 0 else 2
