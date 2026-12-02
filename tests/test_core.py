import time

import numpy as np

from spudmix.backends import Backend, Config
from spudmix.devices import Device, app_label, dedupe, friendly, is_bluetooth
from spudmix.dsp import BANDS, PRESETS, GraphicEQ, response_for
from spudmix.engine import Engine
from spudmix.mixer import Mixer
from spudmix.ring import DriftRing

FS = 48000


def tone(frames=512, amp=0.5, f=440.0, start=0):
    t = (np.arange(frames) + start) / FS
    s = (amp * np.sin(2 * np.pi * f * t)).astype(np.float32)
    return np.stack([s, s], axis=1)


def run(m, inputs, blocks=8):
    for _ in range(blocks):
        out = m.process(inputs, 512)
    return out


# ---- dsp -------------------------------------------------------------------------------------------
def test_eq_hits_requested_gain_at_band_centre():
    for i, f in enumerate(BANDS):
        g = np.zeros(len(BANDS))
        g[i] = 6.0
        assert abs(response_for(g, np.array([f]))[0] - 6.0) < 0.1


def test_eq_flat_is_bypass_and_presets_are_valid():
    eq = GraphicEQ(FS)
    x = tone()
    assert eq.process(x) is x
    assert all(len(v) == len(BANDS) for v in PRESETS.values())


def test_eq_changes_the_signal():
    eq = GraphicEQ(FS)
    eq.set_gains([0, 0, 0, 0, 0, 9, 0, 0, 0, 0])
    y = np.concatenate([eq.process(tone(512, 0.1, 1000.0, i * 512)) for i in range(20)])
    assert np.abs(y[-2048:]).max() > 0.25


# ---- ring buffer -----------------------------------------------------------------------------------
def test_ring_converts_44k1_to_48k_without_changing_pitch():
    ring = DriftRing(44100, FS, 2048)
    ring.prime(2048)
    t = np.arange(44100 * 2) / 44100
    x = np.sin(2 * np.pi * 1000 * t).astype(np.float32)
    out = []
    for i in range(0, len(x) - 441, 441):
        ring.write(np.stack([x[i:i + 441]] * 2, axis=1))
        out.append(ring.read(480))
    y = np.concatenate(out)[:, 0][12000:]
    zc = np.where(np.diff(np.signbit(y)))[0]
    est = (len(zc) - 1) / 2 / (zc[-1] - zc[0]) * FS
    assert abs(est - 1000) < 5


def test_ring_absorbs_clock_drift():
    ring = DriftRing(FS, FS, 1536)
    ring.prime(1536)
    for _ in range(400):                       # producer 0.3 % faster than the consumer
        ring.write(tone(513))
        ring.read(512)
    assert 700 < ring.fill < 3500


def test_ring_underrun_returns_silence_not_garbage():
    ring = DriftRing(FS, FS, 512)
    assert np.abs(ring.read(512)).max() == 0


# ---- mixer: many-to-many routing ---------------------------------------------------------------------
def make_mixer():
    m = Mixer(FS)
    o1, o2 = m.add_output("Speakers"), m.add_output("Headphones")
    a, b = m.add_source("mic", "Mic"), m.add_source("app", "Chrome", app="chrome.exe")
    return m, a, b, o1, o2


def test_new_source_routes_to_first_output():
    m, a, b, o1, o2 = make_mixer()
    assert m.sources[a].routes == [o1]


def test_many_inputs_into_one_output_and_one_input_to_many():
    m, a, b, o1, o2 = make_mixer()
    m.set_route(a, o2, True)
    m.set_route(b, o2, True)
    out = run(m, {a: tone(f=300), b: tone(f=700)})
    assert np.abs(out[o2]).max() > 0.7          # both inputs summed in Headphones
    assert np.abs(out[o1]).max() > 0.3          # input a also still in Speakers
    m.set_route(a, o1, False)
    m.set_route(b, o1, False)
    assert np.abs(run(m, {a: tone(), b: tone()})[o1]).max() < 1e-6


def test_mute_solo_gain_pan_and_output_controls():
    m, a, b, o1, o2 = make_mixer()
    m.sources[a].mute = True
    assert np.abs(run(m, {a: tone()})[o1]).max() < 1e-6
    m.sources[a].mute = False
    m.sources[b].solo = True
    assert np.abs(run(m, {a: tone()})[o1]).max() < 1e-6
    m.sources[b].solo = False
    m.sources[a].gain_db = -6
    assert abs(np.abs(run(m, {a: tone(amp=0.8)}, 12)[o1]).max() - 0.4) < 0.03
    m.sources[a].gain_db, m.sources[a].pan = 0, -1
    y = run(m, {a: tone()}, 12)[o1]
    assert np.abs(y[:, 1]).max() < 1e-3 < np.abs(y[:, 0]).max()
    m.outputs[o1].mute = True
    assert np.abs(run(m, {a: tone()})[o1]).max() < 1e-6


def test_removing_output_cleans_routes_and_persistence_roundtrips():
    m, a, b, o1, o2 = make_mixer()
    m.set_route(a, o2, True)
    m.sources[a].eq[3] = 4.5
    data = m.to_dict()
    m2 = Mixer(FS)
    m2.load_dict(data)
    assert m2.sources[a].routes == [o1, o2] and m2.sources[a].eq[3] == 4.5
    m2.remove_output(o2)
    assert m2.sources[a].routes == [o1]
    assert m2.add_source("mic", "x") not in (a, b)          # ids keep increasing after a reload


# ---- devices ---------------------------------------------------------------------------------------
def dev(name, api, **kw):
    return Device(name, *friendly(name), api, kw.get("i", 0), kw.get("o", 2), 48000.0, 0)


def test_dedupe_prefers_wasapi_and_hides_mappers():
    devs = [dev("Speakers (Realtek(R) Audio)", "MME"), dev("Speakers (Realtek(R) Audio)", "Windows WASAPI"),
            dev("Speakers (Realtek(R) Audio)", "Windows DirectSound"), dev("Microsoft Sound Mapper - Output", "MME")]
    out = dedupe(devs)
    assert len(out) == 1 and out[0].hostapi == "Windows WASAPI"


def test_friendly_names_and_bluetooth_detection():
    assert friendly("Headphones (WH-1000XM4 Stereo)") == ("Headphones", "WH-1000XM4 Stereo")
    assert friendly("Speakers") == ("Speakers", "")
    assert is_bluetooth("Headset (Jabra Hands-Free)") == (True, True)
    assert is_bluetooth("Speakers (Realtek)") == (False, False)
    assert app_label("msedge.exe") == "Edge" and app_label("some_app.exe") == "Some App"


# ---- engine: hot swapping with fake devices ----------------------------------------------------------
class FakeIn(Backend):
    def __init__(self, spec, cfg):
        self.cfg, self.spec = cfg, spec
        self.ring = DriftRing(FS, FS, 1024)
        self.state, self.message = "ok", "fake"
        self.stopped = False

    def start(self):
        self.ring.prime(1024)
        self.thread_run = True

    def stop(self):
        self.stopped = True


class FakeOut(FakeIn):
    pass


def fake_factory(slot, spec, cfg):
    return (FakeOut if slot == "out" else FakeIn)(spec, cfg)


def wait(cond, timeout=3.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def feed(engine, sid, stop):
    n = 0
    while not stop.is_set():
        be = engine._src.get(sid).backend if sid in engine._src else None
        if be is not None and be.ring.fill < 3000:
            be.ring.write(tone(512, 0.5, 440.0, n))
            n += 512
        time.sleep(0.004)


def test_engine_hot_swap_keeps_everything_else_running():
    import threading

    m = Mixer(FS)
    o1 = m.add_output("Speakers", "spk")
    a = m.add_source("mic", "Mic", "mic1")
    eng = Engine(m, fake_factory)
    eng.start()
    assert wait(lambda: eng.status(o1)[0] == "ok" and eng.status(a)[0] == "ok")
    stop = threading.Event()
    threading.Thread(target=feed, args=(eng, a, stop), daemon=True).start()
    out_be = eng._out[o1].backend
    assert wait(lambda: out_be.ring.fill > 2000)
    mix_thread = eng._mix_thread

    # add a second output and a second input while running
    o2 = m.add_output("Headphones", "hp")
    b = m.add_source("system", "System", "spk")
    eng.sync()
    assert wait(lambda: eng.status(o2)[0] == "ok" and eng.status(b)[0] == "ok")
    # change the first input's device: only that stream is replaced
    old_in = eng._src[a].backend
    m.sources[a].device = "mic2"
    eng.sync()
    assert wait(lambda: old_in.stopped and eng._src[a].backend is not old_in and eng._src[a].backend is not None)
    # remove the second output
    hp_be = eng._out[o2].backend
    m.remove_output(o2)
    eng.sync()
    assert wait(lambda: hp_be.stopped)
    assert eng._out[o1].backend is out_be and not out_be.stopped        # untouched through all of it
    assert eng._mix_thread is mix_thread and eng.running
    stop.set()
    eng.stop()


def test_engine_reports_failed_device_without_stopping():
    class Broken(Backend):
        def __init__(self, *a):
            self.state, self.message = "starting", ""

        def start(self):
            self.state, self.message = "error", "Device busy"

        def stop(self):
            pass

    def factory(slot, spec, cfg):
        return Broken() if spec.get("device") == "bad" else FakeOut(spec, cfg)

    m = Mixer(FS)
    good, bad = m.add_output("Good", "ok"), m.add_output("Bad", "bad")
    eng = Engine(m, factory)
    eng.start()
    assert wait(lambda: eng.status(good)[0] == "ok" and eng.status(bad)[0] == "error")
    assert eng.status(bad)[1] == "Device busy" and eng.running
    eng.stop()


def test_config_is_hashable():
    assert Config() == Config()


# ---- surround, formats, adaptive buffer --------------------------------------------------------------
def test_upmixer_layouts():
    import numpy as np

    from spudmix.dsp import Upmixer

    t = np.arange(4800) / 48000.0
    left = np.sin(2 * np.pi * 1000 * t).astype(np.float32)
    x = np.stack([left, 0.5 * left], axis=1)
    for n in (4, 6, 8):
        for mode in ("front", "mirror", "matrix"):
            y = Upmixer(n, mode, 48000).process(x)
            assert y.shape == (4800, n) and np.isfinite(y).all()
            assert np.allclose(y[:, :2], x)
    front = Upmixer(8, "front", 48000).process(x)
    assert np.abs(front[:, 4:]).max() == 0 and np.abs(front[:, 2]).max() == 0
    mirror = Upmixer(8, "mirror", 48000).process(x)
    assert np.allclose(mirror[:, 4:6], x) and np.allclose(mirror[:, 6:8], x)
    # the LFE channel keeps bass and drops a 1 kHz tone
    bass = np.sin(2 * np.pi * 50 * t).astype(np.float32)[:, None].repeat(2, axis=1)
    lfe_bass = np.abs(Upmixer(6, "matrix", 48000).process(bass)[2400:, 3]).max()
    lfe_hi = np.abs(Upmixer(6, "matrix", 48000).process(x)[2400:, 3]).max()
    assert lfe_bass > 0.5 and lfe_hi < 0.05
    # streaming in small blocks equals one big block (filter and delay state carried over)
    up1, up2 = Upmixer(6, "matrix", 48000), Upmixer(6, "matrix", 48000)
    whole = up1.process(x)
    parts = np.concatenate([up2.process(x[i:i + 480]) for i in range(0, 4800, 480)])
    assert np.allclose(whole, parts, atol=1e-5)


def test_bit_depth_conversion():
    import numpy as np

    from spudmix.backends import _to_device

    x = np.array([[1.0, -1.0], [0.0, 0.5], [2.0, -2.0]], dtype=np.float32)    # last row clips
    assert _to_device(x, "float32") is x
    assert _to_device(x, "int16").dtype == np.int16 and _to_device(x, "int16")[0, 0] == 32767
    assert _to_device(x, "int32")[0, 0] == 2147483647 and _to_device(x, "int32")[2, 1] == -2147483647
    packed = _to_device(x, "int24")
    assert packed.dtype == np.uint8 and packed.size == x.size * 3
    first = int.from_bytes(bytes(packed[:3]), "little", signed=True)
    assert first == 8388607


def test_block_length_is_constant_across_rates():
    m = Mixer(48000)
    eng = Engine(m, fake_factory)
    assert eng.block == 512
    for rate in (44100, 96000, 192000, 384000):
        m.set_rate(rate)
        assert abs(eng.block / rate - 0.0107) < 0.0035
    eng.latency = "safe"
    assert eng.block / 384000 > 0.015


def test_set_format_reopens_streams_with_new_rate():
    m = Mixer(48000)
    o = m.add_output("Speakers", "spk")
    a = m.add_source("mic", "Mic", "mic1")
    seen = []

    def factory(slot, spec, cfg):
        seen.append((slot, cfg.fs, cfg.bits, cfg.exclusive))
        return fake_factory(slot, spec, cfg)

    eng = Engine(m, factory)
    eng.start()
    assert wait(lambda: eng.status(o)[0] == "ok" and eng.status(a)[0] == "ok")
    first = eng._out[o].backend
    eng.set_format(rate=96000, bits="int24", exclusive=True)
    assert wait(lambda: first.stopped and eng._out[o].backend is not first and eng._out[o].backend is not None)
    assert m.fs == 96000
    assert ("out", 96000, "int24", True) in seen
    eng.stop()


def test_output_layout_change_only_reopens_that_output():
    m = Mixer(FS)
    o1, o2 = m.add_output("A", "a"), m.add_output("B", "b")
    eng = Engine(m, fake_factory)
    eng.start()
    assert wait(lambda: eng.status(o1)[0] == "ok" and eng.status(o2)[0] == "ok")
    b1, b2 = eng._out[o1].backend, eng._out[o2].backend
    m.outputs[o1].layout = "7.1"
    eng.sync()
    assert wait(lambda: b1.stopped and eng._out[o1].backend is not b1 and eng._out[o1].backend is not None)
    assert eng._out[o2].backend is b2 and not b2.stopped
    eng.stop()


def test_buffer_grows_after_underruns():
    m = Mixer(FS)
    o = m.add_output("A", "a")
    eng = Engine(m, fake_factory)
    eng.start()
    assert wait(lambda: eng.status(o)[0] == "ok")
    ring = eng._out[o].backend.ring
    before = ring.target
    ring.underruns += 3                          # pretend the device ran dry
    assert wait(lambda: ring.target > before, timeout=4)
    assert eng.stats()[0] >= 3 and eng.stats()[1] >= 1
    eng.stop()


def test_layout_persists():
    m = Mixer(FS)
    o = m.add_output("A", "a")
    m.outputs[o].layout, m.outputs[o].upmix = "5.1", "mirror"
    m2 = Mixer(FS)
    m2.load_dict(m.to_dict())
    assert m2.outputs[o].layout == "5.1" and m2.outputs[o].upmix == "mirror"
