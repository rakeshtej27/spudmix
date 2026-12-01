<div align="center">

# SpudMix

**A virtual audio mixer for Windows.** Route microphones, apps and virtual cables to any number of outputs, with EQ, gate and compression on every channel.

![SpudMix](assets/screenshot.png)

<sub>Screenshot rendered with synthetic test tones.</sub>

</div>

## Features

- **8 input strips**: 5 hardware (HW1–5) and 3 virtual (VIRT1–3)
- **8 output buses**: 5 hardware (A1–A5) and 3 virtual (B1–B3), with a one-click routing matrix on every strip
- **Per-strip processing**: gain, pan, 3-band EQ, noise gate, compressor, mute / solo / mono
- **Per-bus control**: gain, mute, mono, clip protection
- Segmented peak meters with peak hold
- Settings and device choices are restored on launch

Faders, knobs: drag, scroll the mouse wheel, or double-click to reset.

## Install

### Download (recommended)

Get `SpudMix.exe` from the [Releases](../../releases) page and run it. No Python required.

Windows SmartScreen may warn on first launch because the executable is not code-signed. Choose **More info → Run anyway**.

### From source

```bash
git clone https://github.com/<you>/spudmix.git
cd spudmix
pip install -e .
spudmix
```

Requires Python 3.10+.

### Build the executable

```bat
build_windows.bat
```

The result is `dist\SpudMix.exe`. Pushing a tag such as `v0.1.0` builds and publishes a release automatically via GitHub Actions.

## Setup

SpudMix mixes audio between devices that already exist on your system. It does not install a driver. To get virtual inputs and outputs, install a virtual audio cable such as [VB-Cable](https://vb-audio.com/Cable/).

1. Open **Devices…** and pick a microphone for **HW1** and your speakers or headphones for **A1**.
2. To capture an app, set that app's output to *CABLE Input* and choose *CABLE Output* as **VIRT1**.
3. To feed a call or recording app with the mix, choose *CABLE Input* for **B1** and select *CABLE Output* as that app's microphone.
4. Click **Start engine**, then use the A1–A5 / B1–B3 buttons on each strip to route it.

Prefer the **WASAPI** entry for each device. Keep all devices at the same sample rate (48 kHz).

Settings are stored in `%APPDATA%\spudmix\settings.json`.

## Latency

The first selected output drives the engine clock; other devices are buffered. Expect roughly 10–30 ms at the default 512-frame buffer. Lower it in **Devices…** if your hardware allows.

## Development

```bash
pip install -e .[dev]
ruff check .
pytest
```

The mixing engine (`mixer.py`, `dsp.py`) has no GUI or audio-device dependencies and is covered by headless tests. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE)
