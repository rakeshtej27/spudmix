# Changelog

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
