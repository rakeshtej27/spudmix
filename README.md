<div align="center">

# SpudMix

**A virtual audio mixer for Windows.** Send any mix of microphones, running apps and system audio to any speakers, headphones or Bluetooth device, with a 10-band equalizer on every channel.

![SpudMix](assets/screenshot.png)

<sub>With your own background picture:</sub>

![SpudMix with a custom background](assets/screenshot-custom-background.png)

<sub>Screenshot of version 0.7.0, rendered offscreen with synthetic levels.</sub>

</div>

## Features

- **Any input to any output**: every input card has a "Send to" chip for each output, so one input can feed several outputs and several inputs can share one output
- **Inputs**: microphones, **system audio** (WASAPI loopback) and **individual apps** (the apps currently playing sound are listed first)
- **Outputs**: speakers, headphones and Bluetooth devices, with a **Test** button per output
- **10-band equalizer** on every input and output, with a live response curve and presets
- Gain, pan, mute and solo per input; gain and mute per output; peak meters
- **Change a device without stopping**: swapping, adding or removing one input or output reopens only that stream
- **Resizes with the window**: the whole interface scales up and down on any monitor, including full screen (F11)
- **Audio format**: 44.1 kHz up to 384 kHz, 16 / 24 / 32-bit or 32-bit float, optional WASAPI exclusive mode
- **Surround**: per-output 4.0, 5.1 or 7.1, with the stereo mix spread over the extra speakers
- **Custom surround system**: assign each speaker to a different output device (gear menu > Build a surround system), with per-speaker delay, level and a test tone
- **Performance window**: live buffer, latency and glitch numbers for every stream
- **Routing screen**: choose which app plays on which output, with a level and a left/right choice for each pair
- **Only what you allow**: while the engine runs, the original Windows sound is silenced and output devices are held at 100%, so only the mix you build is heard and the faders are absolute (restored when you stop or close)
- **Your own look**: six built-in colourways, your own background picture (colours are picked from it automatically) or any colour from the colour picker (gear menu > Look)
- **About window**: click the SpudMix badge in the top left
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

Install Python 3.12 (64-bit) from python.org and tick **Add python.exe to PATH**. Then double-click `build_windows.bat` (or run it from Command Prompt to keep the output). It creates a build environment, installs the dependencies, builds the exe, checks that it starts, and leaves the window open with a clear message either way.

The result is `dist\SpudMix.exe`. Pushing a tag such as `v0.7.0` also builds and publishes a release automatically via GitHub Actions, so you do not need Python on your own machine for that route.

## Streaming on Discord or OBS

If a stream or recording hears everything twice, it is hearing both the app and SpudMix's copy of it. Two ways to fix it:

- Share a single window (with its audio) instead of your whole screen, so only that app's sound is captured.
- Turn on **Keep streams from hearing the original app too** (gear menu > Windows sound). It mutes the apps SpudMix captures at the app itself. Turn it off again if an app goes silent in SpudMix.

For a fully clean split, set your Windows default device to one SpudMix does not play to (a monitor's HDMI output works well) and send SpudMix's outputs to your real speakers.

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
- **Troubleshooting**: `spudmix --diagnose` lists the devices SpudMix can see and which capture features work. `spudmix --selftest` plays a test tone through the default output with no window at all and reports glitches, which separates engine problems from everything else. `spudmix --demo` runs the app with pretend devices.
- **Which version is running**: it is in the window title and at the bottom of the gear menu.
- **Custom surround system**: each device in it is its own stream with its own clock. Use the per-speaker delay to line up devices that lag (a Bluetooth speaker usually needs the others delayed by 100-250 ms). Editing a surround system reopens only that system.
- **Crackle or delay**: the audio engine runs in its own high-priority process, so the window cannot interrupt it. Open *Performance...* to see where the time goes. Bluetooth headphones add 100-300 ms of delay themselves. Pick the buffer under *Audio format and buffer*. *Low delay* is about 40 ms but can crackle on a busy PC; *Safe* never should. If a stream runs dry, SpudMix enlarges its buffer by itself (shown as `buffer +N` next to the engine switch).
- **Sample rate and bit depth**: in normal (shared) mode Windows fixes what a device runs at, and SpudMix converts. Turn on *Exclusive mode* to force the chosen values; other apps then cannot use that device. 192 kHz and above need a device that supports it and a fast CPU.
- **Surround**: set the device to 5.1 / 7.1 in Windows first, then choose the layout from the output's ... menu. Inputs are mixed in stereo, so the extra speakers get a synthesised upmix.
- **Dolby Atmos**: SpudMix cannot make or pass through native Atmos (that needs a Dolby licence). If Dolby Atmos for Headphones or Windows Sonic is enabled for the device in Windows, a 7.1 output from SpudMix is spatialised by Windows (not in exclusive mode).

## Development

```bash
pip install -e .[dev]
ruff check .
pytest
```

The mixing core (`mixer.py`, `dsp.py`, `ring.py`, `engine.py`) has no GUI or audio-device dependencies and is covered by headless tests. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE)
