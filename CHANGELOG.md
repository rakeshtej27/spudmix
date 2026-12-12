# Changelog

## 0.7.0
- Your own background: gear menu > Look > Upload your own background. The picture is copied next to the settings and
  the theme colours are picked from it automatically, with a dark veil so the glass stays readable.
- Theme colour picker: choose any colour and the whole look follows it.
- Click the SpudMix badge in the top left for the About window: what it is, what it does, a quick start.
- Streaming: new option "Keep streams from hearing the original app too" mutes the captured apps at the app itself,
  so Discord/OBS do not hear both the app and SpudMix's copy.
- New screenshots in the README and assets.

## 0.5.3
- Fix for the crash (access violation while freeing a Windows audio object): all Windows volume control now runs in
  its own helper process, like the audio engine, so the main window never creates or frees those objects.

## 0.5.2
- Stability: the Windows volume takeover now runs on its own background thread with its own COM session, so a slow
  or stuck device (Bluetooth especially) can never freeze or crash the window, and everything is released cleanly
  before the app exits.
- A crash log is now kept at %LOCALAPPDATA%\SpudMix\crash.log: hard crashes and uncaught errors are written there.

## 0.5.1
- Every button is now the same pill shape (chips, dialog buttons, tabs), and button text shrinks to fit instead of being cut off.
- Card titles shrink a little before they are shortened.
- New Settings section "Windows sound": silences the original sound of the devices SpudMix captures, so only what SpudMix
  routes is heard, and holds output devices at 100% so the faders are absolute and no longer a share of the Windows volume.
  Levels are put back when the engine stops, when the app closes, and after a crash.

## 0.5.0

- New routing screen: choose which app, mic or system audio plays on which output, with a level and a left / right / mono side for every route.
- Duplicate names are gone: the same hardware is listed once (WASAPI only on Windows), devices with the same name get their detail added, apps already on the mixer are not offered again, and cards never share a name.
- New look: clear liquid glass over calm scenes (Cobalt, Ember, Graphite, Meadow, Blush, Dusk). Pick one from the settings menu. Faders, meters and buttons were simplified.

## 0.4.4

- Fix: `build_windows.bat` had a misplaced label that made it stop right after Python was detected.

## 0.4.3

- Fix: the per-app capture library's compiled Windows part is now bundled explicitly, and the build stops with a clear message if the Python in use has no compiled version.
- The audio engine process opts out of Windows 11 efficiency mode, which was starving the mixer thread.

## 0.4.2

- Fix: the packaged exe now bundles the per-app capture library (it was reported as not installed). The real load error is shown instead of a generic message, and `--diagnose` checks the Windows backend.

## 0.4.1

- `build_windows.bat` rewritten: finds Python through the `py` launcher, runs from its own folder, prints clear errors and always waits before closing.

## 0.4.0
- **The audio engine now runs in its own process.** Nothing the window does (repainting, resizing, dialogs) can make
  the audio thread late any more. The window sends it edits and reads back meters and status. If the engine process
  ever dies it is restarted automatically and the window says so.
- Under a test load that caused 10 glitches per output and 94 ms stalls when engine and window shared a process, the
  separate engine had 0 glitches and a worst wait of 13 ms.
- `spudmix --selftest` runs the engine with no window and reports glitches; `spudmix --demo` runs with pretend devices.
- The version is shown in the window title and the gear menu.
- Everything from 0.3.x is kept: bit depths, custom multi-device surround systems, the Performance window.

## 0.3.2
- Per-app capture no longer scans the whole process list every 1.5 s while it is capturing (that burst of Python work
  stalled the audio thread, which showed up as regular glitches on every output). It now checks only that the process
  still exists, and finds the app's root process in a single cheap pass.
- Mixing is paced by the first output device's own clock instead of a separate timer, so it can't drift away from
  the sound card. If that device stops asking for data, the other outputs keep playing.
- The automatic extra buffer is capped at +100 ms (was 400 ms) and is given back after 5 glitch-free seconds per
  10 ms step (was 5 ms per 30 s), so delay returns to normal within a minute.
- After a glitch a stream pauses only briefly while it refills, instead of waiting for its whole margin.
- Performance window shows how long the mix thread waited for a turn and how long mixing a block took.

## 0.3.1
- Crackle and delay: a stream that runs dry now rebuilds its safety margin instead of glitching again and again,
  and system / app capture (which goes quiet while nothing plays) no longer inflates the buffer. Extra buffer is
  handed back after 30 quiet seconds.
- Performance window (gear menu): live buffer, device latency, glitch counts and estimated delay per stream, with a
  Copy button for bug reports.
- Bit depth: 8, 16, 20, 24, 32-bit and 32-bit float, always selectable (applied with dither in normal mode, by the
  device in exclusive mode).
- Custom surround system: give every speaker (front, centre, subwoofer, rear, side) its own output device, with a
  per-speaker delay, level and channel, and a Test button for each speaker.

## 0.3.0
- Fixes for crackle and delay: no more "high latency" device buffers, constant-length mix blocks at any sample
  rate, a real-time priority mix thread, and a safety net that enlarges a stream's buffer by itself when it runs dry.
- Audio format dialog: sample rate from 44.1 kHz up to 384 kHz, 16/24/32-bit and 32-bit float, WASAPI exclusive mode.
- Surround output per device: 4.0, 5.1 and 7.1 with three ways to fill the extra speakers.
- Buffer size choice: Low delay, Balanced, Safe.
- Note on Dolby Atmos: works through Windows spatial sound on the device; native Atmos is not supported.

## 0.2.0
- System audio capture (WASAPI loopback) and per-app capture, with a list of apps currently playing sound.
- Many-to-many routing: any input to any output.
- 10-band equalizer with response curve and presets on every input and output.
- Simpler device lists: one entry per device, friendly names, no host-API duplicates.
- Bluetooth: open at native sample rate, internal resampling, test tone, hands-free endpoints flagged.
- Hot-swap: changing a device only reopens that stream.
- Interface scales with the window size on any monitor; Forest, Waves and Dark backgrounds.
- `spudmix --diagnose`.

## 0.1.0
- Initial release.
