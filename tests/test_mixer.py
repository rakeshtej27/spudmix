import numpy as np

from spudmix.audio_io import Ring
from spudmix.config import load, save
from spudmix.mixer import ALL_BUSES, Mixer

FS = 48000


def tone(frames=512, amp=0.5, f=440.0):
    t = np.arange(frames) / FS
    s = (amp * np.sin(2 * np.pi * f * t)).astype(np.float32)
    return np.stack([s, s], axis=1)


def run(m, x, blocks=6):
    ins = [None] * len(m.strips)
    ins[0] = x
    for _ in range(blocks):
        out = m.process(ins)
    return out


def test_default_route_a1_only():
    m = Mixer(FS)
    out = run(m, tone())
    assert np.abs(out[0]).max() > 0.3
    assert all(np.abs(o).max() == 0 for o in out[1:])


def test_routing_to_multiple_buses():
    m = Mixer(FS)
    m.set_route(0, "B2", True)
    out = run(m, tone())
    assert np.abs(out[ALL_BUSES.index("B2")]).max() > 0.3


def test_mute_and_solo():
    m = Mixer(FS)
    m.strips[0].mute = True
    assert np.abs(run(m, tone())[0]).max() < 1e-6
    m.strips[0].mute = False
    m.strips[1].solo = True
    assert np.abs(run(m, tone())[0]).max() < 1e-6


def test_gain_minus_6db_halves_level():
    m = Mixer(FS)
    m.strips[0].gain_db = -6.0
    out = run(m, tone(amp=0.8), blocks=10)[0]
    assert abs(np.abs(out).max() - 0.4) < 0.03


def test_pan_hard_left():
    m = Mixer(FS)
    m.strips[0].pan = -1.0
    out = run(m, tone(), blocks=10)[0]
    assert np.abs(out[:, 1]).max() < 1e-3 < np.abs(out[:, 0]).max()


def test_bus_mute_and_clip():
    m = Mixer(FS)
    m.strips[0].gain_db = 12
    out = run(m, tone(amp=1.0), blocks=10)[0]
    assert np.abs(out).max() <= 1.0
    m.buses[0].mute = True
    assert np.abs(run(m, tone())[0]).max() < 1e-6


def test_eq_boost_raises_bass_energy():
    m = Mixer(FS)
    base = run(m, tone(f=80.0, amp=0.2), blocks=20)[0]
    m2 = Mixer(FS)
    m2.strips[0].bass = 12.0
    boosted = run(m2, tone(f=80.0, amp=0.2), blocks=20)[0]
    assert np.abs(boosted).max() > 1.5 * np.abs(base).max()


def test_state_roundtrip(tmp_path):
    m = Mixer(FS)
    m.strips[2].gain_db = -9.5
    m.set_route(2, "A3", True)
    p = save({"mixer": m.to_dict()}, tmp_path / "s.json")
    m2 = Mixer(FS)
    m2.load_dict(load(p)["mixer"])
    assert m2.strips[2].gain_db == -9.5 and m2.strips[2].routes["A3"]


def test_load_missing_returns_empty(tmp_path):
    assert load(tmp_path / "nope.json") == {}


def test_ring_wraparound_and_overrun():
    r = Ring(8)
    r.write(np.ones((6, 2), np.float32))
    assert r.read(4).sum() == 8
    r.write(np.full((6, 2), 2, np.float32))
    out = r.read(8)
    assert (out[:2] == 1).all() and (out[2:] == 2).all()
    r.write(np.ones((20, 2), np.float32))
    assert r.count == 8
