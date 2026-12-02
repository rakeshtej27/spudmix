# Contributing

1. Fork and create a branch.
2. `pip install -e .[dev]`
3. `ruff check .` and `pytest` must pass.
4. Open a pull request describing the change.

The DSP/mixing engine (`mixer.py`, `dsp.py`) must stay free of GUI and audio-device imports so it remains testable headlessly.
