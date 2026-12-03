# Changelog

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
