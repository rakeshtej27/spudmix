<div align="center">

# SpudMix

**A virtual audio mixer for Windows.** Send any mix of microphones, running apps and system audio to any speakers, headphones or Bluetooth device, with a 10-band equalizer on every channel.

![SpudMix](assets/screenshot.png)

<sub>Screenshot rendered offscreen with synthetic levels.</sub>

</div>

## Features

- **Any input to any output**: every input card has a "Send to" chip for each output, so one input can feed several outputs and several inputs can share one output
- **Inputs**: microphones, **system audio** (WASAPI loopback) and **individual apps** (the apps currently playing sound are listed first)
- **Outputs**: speakers, headphones and Bluetooth devices, with a **Test** button per output
- **10-band equalizer** on every input and output, with a live response curve and presets
- Gain, pan, mute and solo per input; gain and mute per output; peak meters
- **Change a device without stopping**: swapping, adding or removing one input or output reopens only that stream
- **Resizes with the window**: the whole interface scales up and down on any monitor, including full screen (F11)
- Forest, Waves or Dark background (settings menu)
- Settings and routing are restored on launch

Faders and EQ bands: drag, scroll the mouse wheel, or double-click to reset.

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

## Using it

1. Switch the **Engine** on (top right). It starts automatically on later launches.
2. **Add input**: pick an app that is playing, a microphone, or *System audio*.
3. **Add output**: pick where it should play. Use **Test** to check the device.
4. On each input card, tap the output chips under **Send to** to choose where it goes.
5. Open **EQ** on any card for the equalizer.

To feed a call or recording app with the mix, install a virtual cable such as [VB-Cable](https://vb-audio.com/Cable/), add *CABLE Input* as an output, and pick *CABLE Output* as that app's microphone. SpudMix does not install a driver.

Settings are stored in `%APPDATA%\spudmix\settings.json`.

## Notes and limits

- **Bluetooth**: devices are opened at their own sample rate and resampled internally. If audio crackles, choose **Safe (best for Bluetooth)** under the settings menu. Entries marked *calls only* are the headset's hands-free profile, which is low quality; pick the stereo entry instead.
- **App capture** needs Windows 10 build 20348 or newer / Windows 11. On older Windows, use *System audio*.
- **Feedback**: if you send system audio to the output it is playing from, you will hear an echo. Route it to a different device or use per-app inputs.
- **Troubleshooting**: run `spudmix --diagnose` to print the devices SpudMix can see and which capture features are available.
- Latency is a few tens of milliseconds, depending on the buffer setting.

## Development

```bash
pip install -e .[dev]
ruff check .
pytest
```

The mixing core (`mixer.py`, `dsp.py`, `ring.py`, `engine.py`) has no GUI or audio-device dependencies and is covered by headless tests. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE)
