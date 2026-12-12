import sys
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
    assert eng.stats()[0] >= 3 and eng.stats()[1] > 0
    eng.stop()


def test_layout_persists():
    m = Mixer(FS)
    o = m.add_output("A", "a")
    m.outputs[o].layout, m.outputs[o].upmix = "5.1", "mirror"
    m2 = Mixer(FS)
    m2.load_dict(m.to_dict())
    assert m2.outputs[o].layout == "5.1" and m2.outputs[o].upmix == "mirror"


def test_ring_rebuilds_margin_after_a_gap():
    ring = DriftRing(FS, FS, 1024)
    ring.prime(1024)
    for _ in range(4):
        ring.read(512)
    assert ring.underruns >= 1 and ring.holding
    ring.write(tone(512))                       # audio resumes, but not enough margin yet
    assert np.abs(ring.read(256)).max() == 0 and ring.underruns == 1
    ring.write(tone(1024))
    assert np.abs(ring.read(256)).max() > 0.1 and not ring.holding
    assert ring.fill > 512                      # margin restored, so the next jitter won't glitch


def test_quiet_capture_does_not_grow_the_buffer():
    class Quiet(FakeIn):
        continuous = False

    m = Mixer(FS)
    s = m.add_source("system", "System")
    eng = Engine(m, lambda slot, spec, cfg: Quiet(spec, cfg))
    eng.start()
    assert wait(lambda: eng.status(s)[0] == "ok")
    ring = eng._src[s].backend.ring
    before = ring.target
    ring.underruns += 5
    time.sleep(1.6)
    assert ring.target == before and eng.stats()[1] == 0
    eng.stop()


def test_buffer_is_handed_back_when_calm():
    ring = DriftRing(FS, FS, 1024)
    ring.grow(512, 8000)
    assert ring.target == 1536
    ring.relax(512)
    assert ring.target == 1024
    ring.relax(512)
    assert ring.target == 1024                  # never below what was asked for


def test_quantize_limits_word_length_and_leaves_float_alone():
    from spudmix.backends import container, quantize

    x = (np.sin(np.linspace(0, 40, 4800)) * 0.5).astype(np.float32)[:, None].repeat(2, axis=1)
    assert quantize(x, "float32") is x and quantize(x, "int24") is x
    y = quantize(x, "int8")
    assert np.allclose(y * 128, np.round(y * 128), atol=1e-4)     # every sample sits on an 8-bit step
    assert np.abs(y - x).max() < 2 / 128 + 1e-6
    assert container("int8") == "int16" and container("int20") == "int24" and container("float32") == "float32"


# ---- custom surround system ---------------------------------------------------------------------------
def test_speaker_bus_applies_delay_and_trim():
    from spudmix.dsp import SpeakerBus

    x = np.ones((2000, 2), dtype=np.float32) * 0.5
    bus = SpeakerBus("5.1", "mirror", FS, {"BL": {"delay_ms": 10.0, "gain_db": -6.0206}, "FL": {}})
    y = bus.process(x)
    assert y.shape == (2000, 6)
    assert np.allclose(y[:, 0], 0.5)                                   # front left untouched
    assert np.abs(y[:480, 4]).max() == 0                               # BL held back 10 ms (480 samples)
    assert np.allclose(y[480:, 4], 0.25, atol=1e-3)                    # and 6 dB quieter
    y2 = bus.process(x)
    assert np.allclose(y2[:, 4], 0.25, atol=1e-3)                      # delay carried across blocks


def make_group_backend(speakers, layout="5.1", mode="mirror"):
    from spudmix.backends import SurroundOutput

    made = {}

    def make(device, cfg):
        made[device] = FakeOut({"device": device}, cfg)
        return made[device]

    be = SurroundOutput({"kind": "group", "layout": layout, "upmix": mode, "speakers": speakers}, Config(FS), make)
    return be, made


def test_surround_output_sends_each_speaker_to_its_device():
    speakers = {"FL": {"device": "A", "ch": "L"}, "FR": {"device": "A", "ch": "R"},
                "FC": {"device": "B", "ch": "both"}, "LFE": {"device": None},
                "BL": {"device": "C", "ch": "L"}, "BR": {"device": "C", "ch": "R"}}
    be, made = make_group_backend(speakers)
    be.start()
    assert set(made) == {"A", "B", "C"} and be.state == "ok"
    x = np.zeros((1024, 2), dtype=np.float32)
    x[:, 0] = 0.4                                                       # left only
    for sub in made.values():
        sub.ring = DriftRing(FS, FS, 64)
    be.ring.write(x)
    a, b, c = (made[k].ring.read(512) for k in "ABC")
    assert np.abs(a[:, 0]).max() > 0.3 and np.abs(a[:, 1]).max() < 1e-4  # FL -> A left, FR (silent) -> A right
    assert np.abs(b).max() > 0.1                                         # centre carries the mid
    assert np.abs(c[:, 0]).max() > 0.3 and np.abs(c[:, 1]).max() < 1e-4  # mirror: rears copy the front pair


def test_surround_output_reports_partial_failure():
    from spudmix.backends import SurroundOutput

    class Bad(FakeIn):
        def start(self):
            self.state, self.message = "error", "Device not found"

    def make(device, cfg):
        return Bad({}, cfg) if device == "bad" else FakeOut({"device": device}, cfg)

    speakers = {"FL": {"device": "good", "ch": "L"}, "FR": {"device": "bad", "ch": "R"}}
    be = SurroundOutput({"layout": "stereo", "upmix": "front", "speakers": speakers}, Config(FS), make)
    be.start()
    assert be.state == "waiting" and "1 of 2" in be.message and "Device not found" in be.message
    empty = SurroundOutput({"layout": "5.1", "speakers": {}}, Config(FS), make)
    empty.start()
    assert empty.state == "error"


def test_group_output_persists_and_reopens_only_itself():
    from spudmix.backends import SurroundOutput

    m = Mixer(FS)
    single = m.add_output("Speakers", "spk")
    g = m.add_group("Home theatre", "5.1", "matrix", {"FL": {"device": "A", "ch": "L"}})
    m2 = Mixer(FS)
    m2.load_dict(m.to_dict())
    assert m2.outputs[g].kind == "group" and m2.outputs[g].speakers["FL"]["device"] == "A"

    def factory(slot, spec, cfg):
        if spec.get("kind") == "group":
            return SurroundOutput(spec, cfg, lambda d, c: FakeOut({"device": d}, c))
        return fake_factory(slot, spec, cfg)

    eng = Engine(m, factory)
    eng.start()
    assert wait(lambda: eng.status(g)[0] == "ok" and eng.status(single)[0] == "ok")
    be_single, be_group = eng._out[single].backend, eng._out[g].backend
    m.outputs[g].speakers["FR"] = {"device": "B", "ch": "R"}
    eng.sync()
    assert wait(lambda: eng._out[g].backend is not be_group and eng._out[g].backend is not None)
    assert eng._out[single].backend is be_single and not be_single.stopped
    rows = eng.stream_stats()
    assert any(r["name"].startswith("Home theatre") for r in rows)
    eng.stop()


# ---- pacing and buffer recovery -----------------------------------------------------------------------
def test_mixing_follows_the_output_devices_clock():
    """A 'sound card' that consumes slightly fast must never run dry: production is paced by its demand."""
    import threading

    m = Mixer(FS)
    o = m.add_output("A", "a")
    eng = Engine(m, fake_factory)
    eng.start()
    assert wait(lambda: eng.status(o)[0] == "ok")
    ring = eng._out[o].backend.ring
    ring.grow(2048, 100000)                       # a realistic margin (the fake device's own is only 21 ms)
    ring.prime(2048)
    stop = threading.Event()

    def card():                                   # reads 480 frames every 9.9 ms: 1.0 % faster than 48 kHz
        nxt = time.perf_counter()
        while not stop.is_set():
            ring.read(480)
            nxt += 0.0099
            time.sleep(max(0.0, nxt - time.perf_counter()))

    t = threading.Thread(target=card)
    t.start()
    time.sleep(2.0)
    stop.set()
    t.join()
    assert ring.underruns == 0
    assert abs(ring.fill - ring.target) < 1024
    eng.stop()


def test_other_outputs_keep_playing_when_the_first_device_stalls():
    m = Mixer(FS)
    o1, o2 = m.add_output("A", "a"), m.add_output("B", "b")
    eng = Engine(m, fake_factory)
    eng.start()
    assert wait(lambda: eng.status(o1)[0] == "ok" and eng.status(o2)[0] == "ok")
    r2 = eng._out[o2].backend.ring
    start = r2.fill
    time.sleep(0.6)                               # nobody is reading either ring: o1 has stopped asking for data
    assert r2.fill > start                        # blocks were still made on the fallback schedule
    eng.stop()


def test_extra_buffer_is_capped_and_returns_quickly():
    from spudmix.engine import CALM_SECONDS, MAX_EXTRA_MS

    m = Mixer(FS)
    eng = Engine(m, fake_factory)
    ring = DriftRing(FS, FS, 1536)
    be = FakeOut({"device": "x"}, Config(FS))
    be.ring = ring
    for _ in range(40):                           # forty glitchy seconds
        ring.underruns += 1
        eng._watchdog([be], 512)
    assert ring.target - ring.base_target <= int(FS * MAX_EXTRA_MS / 1000.0)
    for _ in range(CALM_SECONDS * 20):            # then calm
        eng._watchdog([be], 512)
    assert ring.target == ring.base_target


# ---- per-app capture stays cheap ---------------------------------------------------------------------
class _FakeProc:
    def __init__(self, pid, name, ppid):
        self.pid, self.info = pid, {"name": name, "ppid": ppid}


def _fake_psutil(procs, counter):
    import types

    mod = types.ModuleType("psutil")

    def process_iter(attrs=None):
        counter[0] += 1
        return iter(procs)

    mod.process_iter = process_iter
    mod.pid_exists = lambda pid: any(p.pid == pid for p in procs)
    return mod


def test_find_app_pid_picks_the_root_of_the_process_tree(monkeypatch):
    from spudmix import devices

    procs = [_FakeProc(10, "opera.exe", 1), _FakeProc(11, "opera.exe", 10), _FakeProc(12, "opera.exe", 10),
             _FakeProc(20, "discord.exe", 1), _FakeProc(30, "other.exe", 1)]
    monkeypatch.setitem(sys.modules, "psutil", _fake_psutil(procs, [0]))
    monkeypatch.setattr(devices, "apps_supported", lambda: True)
    assert devices.find_app_pid("Opera.exe") == 10
    assert devices.find_app_pid("discord.exe") == 20
    assert devices.find_app_pid("missing.exe") is None


def test_app_capture_does_not_rescan_processes_while_attached(monkeypatch):
    import types

    from spudmix import devices
    from spudmix.backends import AppInput

    calls = [0]
    procs = [_FakeProc(10, "opera.exe", 1)]
    monkeypatch.setitem(sys.modules, "psutil", _fake_psutil(procs, calls))
    monkeypatch.setattr(devices, "apps_supported", lambda: True)

    class Cap:
        is_running = True

        def __init__(self, pid, on_data=None):
            self.pid = pid

        def start(self):
            pass

        def stop(self):
            self.is_running = False

    monkeypatch.setitem(sys.modules, "proctap", types.SimpleNamespace(ProcessAudioCapture=Cap))
    monkeypatch.setattr(AppInput, "ATTACHED_POLL", 0.03)
    monkeypatch.setattr(AppInput, "SEARCH_POLL", 0.03)
    be = AppInput("opera.exe", Config(FS))
    be.start()
    assert wait(lambda: be.state == "ok")
    scans = calls[0]
    time.sleep(0.4)                                   # ~13 watcher wake-ups
    assert calls[0] == scans                          # none of them scanned the process list
    procs.clear()                                     # the app quits: it is noticed and capture is released
    assert wait(lambda: be.state == "waiting")
    be.stop()


# ---- the engine in its own process ----------------------------------------------------------------------
def test_apply_dict_keeps_runtime_state_and_follows_edits():
    a = Mixer(FS)
    s1, s2 = a.add_source("mic", "Mic", "m1"), a.add_source("mic", "Other", "m2")
    o = a.add_output("Spk", "spk")
    snap = a.to_dict()
    b = Mixer(FS)
    b.apply_dict(snap)
    assert list(b.sources) == [s1, s2] and list(b.outputs) == [o]
    eq_obj = b._eq_for(s1)
    snap["sources"][0]["gain_db"] = -6.0
    snap["sources"][0]["eq"] = [3.0] + [0.0] * 9
    b.apply_dict(snap)
    assert b.sources[s1].gain_db == -6.0 and b.sources[s1].eq[0] == 3.0
    assert b._eq_for(s1) is eq_obj                       # the filter object (and its state) survived the edit
    snap["sources"].pop(1)
    b.apply_dict(snap)
    assert list(b.sources) == [s1]                        # removals follow too
    snap["outputs"] = []
    b.apply_dict(snap)
    assert b.sources[s1].routes == []                     # and routes to a removed output are dropped


def test_engine_process_runs_the_mixer_and_reports_back():
    from spudmix.remote import RemoteEngine

    m = Mixer(FS)
    s = m.add_source("mic", "Mic", "m1")
    o = m.add_output("Spk", "spk")
    eng = RemoteEngine(m, factory="spudmix.fakes:demo_factory")
    eng.start()
    try:
        assert wait(lambda: eng.status(o)[0] == "ok" and eng.status(s)[0] == "ok", timeout=15)
        assert wait(lambda: m.peaks.get(o) is not None and max(m.peaks[o]) > 0.05, timeout=5)     # audio reached the output
        assert any(r["kind"] == "out" for r in eng.stream_stats()) or wait(lambda: eng.stream_stats(), timeout=3)
        # edits made in the window reach the engine process while it runs
        m.sources[s].mute = True
        eng.pump()
        assert wait(lambda: max(m.peaks[o]) < 0.01, timeout=5)
        # new device added live
        o2 = m.add_output("Phones", "ph")
        eng.pump()
        assert wait(lambda: eng.status(o2)[0] == "ok", timeout=5)
        assert eng.stats()[0] == 0                         # no glitches with a real-time consumer
    finally:
        eng.close()


def test_engine_process_is_restarted_if_it_dies():
    from spudmix.remote import RemoteEngine

    m = Mixer(FS)
    o = m.add_output("Spk", "spk")
    eng = RemoteEngine(m, factory="spudmix.fakes:demo_factory")
    eng.start()
    try:
        assert wait(lambda: eng.status(o)[0] == "ok", timeout=15)
        eng._proc.kill()
        assert wait(lambda: eng._dead or not eng._proc.is_alive(), timeout=5)
        eng.pump()
        assert wait(lambda: eng.status(o)[0] == "ok", timeout=15) and "restarted" in eng.notice
    finally:
        eng.close()


# ---- per-route level / side, unique names, device de-duplication -------------------------------------------------
def test_route_side_and_level():
    import numpy as np

    from spudmix.mixer import Mixer

    m = Mixer(48000)
    o1, o2 = m.add_output("Desk"), m.add_output("Desk")
    assert [o.name for o in m.outputs.values()] == ["Desk", "Desk 2"]      # no two cards share a name
    s = m.add_source("mic", "Mic")
    m.set_route(s, o1, True)
    m.set_route(s, o2, True)
    m.set_route_channels(s, o1, "left")
    m.set_route_gain(s, o2, -6.0)
    x = np.full((960, 2), 0.5, dtype=np.float32)
    for _ in range(4):
        out = m.process({s: x}, 960)
    assert out[o1][-1, 1] == 0 and out[o1][-1, 0] > 0.6                   # left speaker only
    assert abs(out[o2][-1, 0] - 0.5 * 10 ** (-6 / 20)) < 0.01             # quieter on the second output
    again = Mixer(48000)
    again.load_dict(m.to_dict())
    assert again.sources[s].route_ch == {o1: "left"} and again.sources[s].route_gain == {o2: -6.0}
    m.remove_output(o1)
    assert o1 not in m.sources[s].route_ch


def test_device_labels_never_repeat():
    from spudmix.devices import Device, dedupe, display_labels

    def dev(name, label, detail, api):
        return Device(name, label, detail, api, 0, 2, 48000.0, 0, False, False)

    devs = [dev("Speakers (Realtek)", "Speakers", "Realtek", "Windows WASAPI"),
            dev("Speakers (USB DAC)", "Speakers", "USB DAC", "Windows WASAPI"),
            dev("Speakers (Realtek HD Audio output)", "Speakers", "Realtek HD", "Windows WDM-KS")]
    kept = dedupe(devs)
    assert len(kept) == 2                                                  # the WDM-KS copy of the same hardware is dropped
    labels = list(display_labels(kept).values())
    assert len(set(labels)) == 2 and all("Speakers" in x for x in labels)


def test_routing_dialog_changes_the_mixer():
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from spudmix.mixer import Mixer
    from spudmix.ui.routing_dialog import RoutingDialog

    app = QApplication.instance() or QApplication([])
    m = Mixer()
    s = m.add_source("app", "Spotify", app="spotify.exe")
    a, b = m.add_output("A"), m.add_output("B")
    m.set_route(s, a, True)
    seen = []
    dlg = RoutingDialog(m, lambda: seen.append(1))
    dlg.show()
    app.processEvents()
    dlg.cells[(s, b)].play.setChecked(True)
    dlg.cells[(s, a)].play.setChecked(False)
    dlg.cells[(s, b)]._cycle_side()
    dlg.cells[(s, b)].level.setValue(-12)                                  # -6 dB (half-dB steps)
    assert m.sources[s].routes == [b] and m.sources[s].route_ch[b] == "left"
    assert m.sources[s].route_gain[b] == -6.0 and seen
    dlg.close()


class FakeEndpoints:
    """Two render devices: 'Headphones' (the default) and 'Monitor'."""

    def __init__(self):
        self.state = {"h": [0.2, False], "m": [0.5, False], "x": [0.7, False]}
        self.names = {"h": "Headphones (USB)", "m": "Monitor (HDMI)", "x": "Spare"}

    def devices(self):
        return list(self.names.items())

    def default(self):
        return "m"

    def get(self, i):
        v, m = self.state[i]
        return v, m

    def set(self, i, volume=None, muted=None):
        if volume is not None:
            self.state[i][0] = volume
        if muted is not None:
            self.state[i][1] = muted


def test_takeover_silences_original_and_locks_outputs(tmp_path):
    from spudmix.endpoints import EndpointControl, snapshot

    m = Mixer()
    m.add_source("system", "Monitor", device="Monitor (HDMI)")
    m.add_output("Headphones", "Headphones (USB)")
    fake = FakeEndpoints()
    ec = EndpointControl(fake, tmp_path / "e.json")
    ec.engage(snapshot(m))
    assert fake.state["m"] == [0.5, True]                  # the captured device is silenced, level untouched
    assert fake.state["h"] == [1.0, False]                 # the output is held at full level: faders are absolute
    assert fake.state["x"] == [0.7, False]                 # unrelated devices are left alone
    assert ec.notice == ""
    ec.engage(snapshot(m))                                           # idempotent, originals are not overwritten
    ec.release()
    assert fake.state["h"] == [0.2, False] and fake.state["m"] == [0.5, False]
    assert not (tmp_path / "e.json").exists()


def test_takeover_never_silences_an_output_and_recovers_after_crash(tmp_path):
    from spudmix.endpoints import EndpointControl, snapshot

    m = Mixer()
    m.add_source("app", "Spotify", app="spotify.exe")      # apps play to the default device: "Monitor"
    m.add_output("Monitor", "Monitor (HDMI)")
    fake = FakeEndpoints()
    ec = EndpointControl(fake, tmp_path / "e.json")
    ec.engage(snapshot(m))
    assert fake.state["m"][1] is False and "Monitor" in ec.notice
    crashed = EndpointControl(fake, tmp_path / "e.json")   # a new run finds the saved levels and puts them back
    crashed.recover()
    assert fake.state["m"] == [0.5, False]


def test_takeover_worker_thread_applies_and_restores(tmp_path):
    import time

    from spudmix.endpoints import EndpointControl

    m = Mixer()
    m.add_source("system", "Monitor", device="Monitor (HDMI)")
    m.add_output("Headphones", "Headphones (USB)")
    fake = FakeEndpoints()
    ec = EndpointControl(fake, tmp_path / "e.json", threaded=True)
    ec.apply(m, True, True)
    for _ in range(100):
        if fake.state["m"][1]:
            break
        time.sleep(0.02)
    assert fake.state["m"][1] is True and fake.state["h"] == [1.0, False]
    ec.apply(m, False, False)                              # turning both options off gives everything back
    for _ in range(100):
        if fake.state["h"][0] == 0.2:
            break
        time.sleep(0.02)
    assert fake.state["h"] == [0.2, False] and fake.state["m"] == [0.5, False]
    ec.apply(m, True, True)
    time.sleep(0.2)
    ec.shutdown()                                          # closing the app restores before it exits
    assert fake.state["h"] == [0.2, False] and fake.state["m"] == [0.5, False]


def test_takeover_helper_process_protocol(tmp_path):
    import threading
    from multiprocessing import Pipe

    from spudmix.endpoints import serve, snapshot

    m = Mixer()
    m.add_source("system", "Monitor", device="Monitor (HDMI)")
    m.add_output("Monitor", "Monitor (HDMI)")              # captured and played: cannot be silenced, must be reported
    fake = FakeEndpoints()
    mine, theirs = Pipe()
    t = threading.Thread(target=serve, args=(theirs, fake, tmp_path / "e.json"), daemon=True)
    t.start()
    mine.send(("want", (snapshot(m), True, True)))
    assert mine.poll(3) and mine.recv()[0] == "notice"
    assert fake.state["m"] == [1.0, False]
    mine.send(("stop", None))
    t.join(3)
    assert not t.is_alive() and fake.state["m"] == [0.5, False]


def test_hide_apps_mutes_only_captured_app_sessions_and_restores(tmp_path):
    from spudmix.endpoints import EndpointControl, snapshot

    class WithSessions(FakeEndpoints):
        def __init__(self):
            super().__init__()
            self.sess = {"session:11": ["spotify.exe", False], "session:22": ["chrome.exe", False]}

        def sessions(self):
            return [(k, v[0]) for k, v in self.sess.items()]

        def get_session(self, k):
            return self.sess[k][1]

        def set_session(self, k, muted):
            self.sess[k][1] = muted

    m = Mixer()
    m.add_source("app", "Spotify", app="Spotify.exe")
    m.add_output("Headphones", "Headphones (USB)")
    fake = WithSessions()
    ec = EndpointControl(fake, tmp_path / "e.json")
    ec.engage(snapshot(m), False, False, True)
    assert fake.sess["session:11"][1] is True and fake.sess["session:22"][1] is False
    ec.engage(snapshot(m), False, False, False)            # option turned off: the app is given back
    assert fake.sess["session:11"][1] is False
    ec.engage(snapshot(m), False, False, True)
    ec.release()
    assert fake.sess["session:11"][1] is False and not (tmp_path / "e.json").exists()


def test_palette_from_picture_and_colour(tmp_path):
    from PySide6.QtGui import QColor, QImage

    from spudmix.ui import theme

    img = QImage(64, 64, QImage.Format.Format_RGB32)
    img.fill(QColor(20, 24, 30))
    for x in range(64):
        for y in range(40):
            img.setPixelColor(x, y, QColor(220, 60, 50))          # mostly a strong red
    for x in range(30):
        for y in range(40, 64):
            img.setPixelColor(x, y, QColor(40, 90, 230))          # and a patch of blue
    pal = theme.extract_colors(img)
    r, g, b = pal["a"]
    assert r > g and r > b                                         # the accent follows the dominant colour (a light red)
    assert max(pal["base"][1]) < 70                                # the base stays dark so the glass stays readable
    assert pal["b"] != pal["a"]
    grey = QImage(32, 32, QImage.Format.Format_RGB32)
    grey.fill(QColor(120, 120, 120))
    assert theme.extract_colors(grey)["a"][2] > 180                # a grey picture gets a soft cool accent, not noise
    theme.set_custom(theme.make_palette((30, 200, 120)))
    assert theme.set_palette(theme.CUSTOM) == theme.CUSTOM
    assert theme.ACCENT_RGB[1] > theme.ACCENT_RGB[0]
    theme.set_palette(theme.DEFAULT_PALETTE)
    theme.PALETTES.pop(theme.CUSTOM, None)


def test_custom_background_renders_and_survives_save(tmp_path):
    from PySide6.QtGui import QColor, QImage

    from spudmix.ui import scenes, theme

    path = tmp_path / "bg.png"
    img = QImage(400, 200, QImage.Format.Format_RGB32)
    img.fill(QColor(200, 80, 60))
    img.save(str(path))
    spec = theme.extract_colors(img) | {"image": str(path)}
    theme.set_custom(spec)
    pm = scenes.render_look(theme.PALETTES[theme.CUSTOM], 300, 200, 1.0)
    assert (pm.width(), pm.height()) == (300, 200)
    assert pm.toImage().pixelColor(150, 100).red() > pm.toImage().pixelColor(150, 100).blue()   # it is the picture
    import json

    again = json.loads(json.dumps(theme.PALETTES[theme.CUSTOM]))   # settings round trip
    theme.set_custom(again)
    assert theme.PALETTES[theme.CUSTOM]["image"] == str(path)
    theme.PALETTES.pop(theme.CUSTOM, None)
