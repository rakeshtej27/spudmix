"""Main window: inputs on the left, outputs on the right, everything scales with the window."""
from __future__ import annotations

import shutil
import time
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QColor,
    QIcon,
    QImage,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPixmap,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QColorDialog,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .. import __version__, config
from ..devices import default_name
from ..endpoints import EndpointControl
from ..engine import LATENCY, Engine
from ..mixer import Mixer
from ..remote import make_engine
from . import theme
from .about_dialog import AboutDialog
from .cards import AddCard, OutputCard, SourceCard
from .eq_dialog import EqDialog
from .format_dialog import FormatDialog, SurroundDialog
from .glass import Backdrop, GlassButton, GlassCard, IconButton, ToggleSwitch, paint_glass
from .icon import app_icon
from .picker import PickerDialog, Providers
from .routing_dialog import RoutingDialog
from .scale import px, scale
from .surround_dialog import PerformanceDialog, SurroundSystemDialog

BUFFERS = {"low": "Low latency", "balanced": "Balanced", "safe": "Safe (best for Bluetooth)"}


def _label(text: str, name: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName(name)
    return lab


class _ClickCard(GlassCard):
    """A glass pane that can be pressed (the SpudMix badge in the corner opens the About window)."""

    clicked = Signal()

    def __init__(self, radius: float = 22.0, parent=None):
        super().__init__(radius, parent)
        self._hover = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def enterEvent(self, e):
        self._hover = True
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        paint_glass(p, self, r, min(scale.fpx(self.radius), r.height() / 2), self.dashed, lift=0.8 if self._hover else 0.0)


class MainWindow(QMainWindow):
    def __init__(self, mixer: Mixer | None = None, engine: Engine | None = None, providers: Providers | None = None,
                 settings: dict | None = None, autostart: bool = True):
        super().__init__()
        self.setWindowTitle(f"SpudMix {__version__}")
        self.setWindowIcon(app_icon())
        self.providers = providers or Providers()
        saved = config.load() if settings is None else settings
        self.mixer = mixer or Mixer(int(saved.get("rate", 48000)))
        if mixer is None and saved.get("mixer"):
            self.mixer.load_dict(saved["mixer"])
        self.engine = engine or make_engine(self.mixer, latency=saved.get("latency", "balanced"),
                                            bits=saved.get("bits", "float32"),
                                            exclusive=bool(saved.get("exclusive", False)))
        look = saved.get("look", {})
        self._load_custom(look.get("custom"))
        self.palette = theme.set_palette(look.get("palette", theme.DEFAULT_PALETTE))
        QApplication.instance().setStyleSheet(theme.qss())
        take = saved.get("takeover", {})
        self.mute_original = bool(take.get("mute_original", True))
        self.lock_volume = bool(take.get("lock_volume", True))
        self.hide_apps = bool(take.get("hide_apps", False))
        self.endpoints = EndpointControl(isolated=True)
        self.endpoints.apply(self.mixer, False, False)   # starts the worker, which undoes whatever a crashed run left
        self.eq_dialogs: dict[str, EqDialog] = {}
        self.source_cards: dict[str, SourceCard] = {}
        self.output_cards: dict[str, OutputCard] = {}
        self._ticks = 0
        self._first_run = not saved
        self._build()
        self.rebuild()
        if self._first_run and not self.mixer.outputs:
            self._add_default_output()
        if autostart and saved.get("engine_on", True):
            self.set_engine(True)
        if saved.get("geometry"):
            self.restoreGeometry(QByteArray.fromBase64(saved["geometry"].encode()))
        else:
            screen = self.screen().availableGeometry() if self.screen() else None
            self.resize(min(1360, screen.width() - 60) if screen else 1360, min(800, screen.height() - 80) if screen else 800)
        self._fit = QTimer(self, singleShot=True, interval=60)
        self._fit.timeout.connect(self.refit)
        self.timer = QTimer(self, interval=40)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        QShortcut(QKeySequence("F11"), self, activated=self.toggle_fullscreen)

    # ---- layout -------------------------------------------------------------------------------------
    def _build(self) -> None:
        self.root = Backdrop(self.palette)
        self.setCentralWidget(self.root)
        self.outer = QVBoxLayout(self.root)

        head = QHBoxLayout()
        self.head = head
        ident = _ClickCard(30)
        ident.clicked.connect(self.open_about)
        ident.setToolTip("About SpudMix")
        self.ident = ident
        il = QHBoxLayout(ident)
        self.il = il
        from PySide6.QtWidgets import QLabel as _QLabel

        logo = _QLabel()
        self.logo = logo
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addWidget(_label("Virtual mixer", "sub"))
        col.addWidget(_label("SpudMix", "app"))
        il.addWidget(logo)
        il.addLayout(col)
        head.addWidget(ident)
        head.addStretch()

        routing = GlassButton("Routing", "route", "Choose which app plays on which speaker")
        routing.clicked.connect(self.open_routing)
        self.routing_btn = routing
        head.addWidget(routing)
        settings = IconButton("gear", "Colours, background and audio settings", 46)
        settings.clicked.connect(lambda: self.settings_menu(settings.mapToGlobal(settings.rect().bottomLeft())))
        head.addWidget(settings)
        engine = GlassCard(30)
        self.engine_card = engine
        el = QHBoxLayout(engine)
        self.el = el
        ecol = QVBoxLayout()
        ecol.setSpacing(0)
        ecol.addWidget(_label("Engine", "title"))
        self.engine_status = _label("Stopped", "sub")
        ecol.addWidget(self.engine_status)
        el.addLayout(ecol)
        self.engine_switch = ToggleSwitch()
        self.engine_switch.toggled.connect(self.set_engine)
        el.addWidget(self.engine_switch)
        head.addWidget(engine)
        self.outer.addLayout(head)

        body = QHBoxLayout()
        self.body = body
        self.in_row, in_box = self._panel("INPUTS", "Everything you want to hear: mics, apps, system audio")
        self.out_row, out_box = self._panel("OUTPUTS", "Where it plays: speakers, headphones, Bluetooth")
        self.body.addLayout(in_box, 5)
        self.body.addLayout(out_box, 3)
        self.in_box, self.out_box = in_box, out_box
        self.outer.addLayout(body, 1)
        self._metrics()

    def _panel(self, title: str, hint: str):
        box = QVBoxLayout()
        box.setSpacing(px(8))
        top = QHBoxLayout()
        top.addWidget(_label(title, "section"))
        top.addWidget(_label(hint, "hint"), 1)
        box.addLayout(top)
        host = QWidget()
        host.setObjectName("host")
        row = QHBoxLayout(host)
        row.setContentsMargins(0, 0, 0, px(8))
        scroll = QScrollArea()
        scroll.setWidget(host)
        scroll.setWidgetResizable(True)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.viewport().setAutoFillBackground(False)
        box.addWidget(scroll, 1)
        return row, box

    def _metrics(self) -> None:
        self.outer.setContentsMargins(px(28), px(22), px(28), px(18))
        self.outer.setSpacing(px(16))
        self.head.setSpacing(px(12))
        self.il.setContentsMargins(px(10), px(8), px(24), px(8))
        self.il.setSpacing(px(12))
        self.logo.setPixmap(app_icon().pixmap(px(36), px(36)))
        self.el.setContentsMargins(px(24), px(8), px(12), px(8))
        self.el.setSpacing(px(16))
        self.body.setSpacing(px(24))
        for row in (self.in_row, self.out_row):
            row.setSpacing(px(12))

    # ---- cards --------------------------------------------------------------------------------------
    @staticmethod
    def _clear(row: QHBoxLayout) -> None:
        while row.count():
            item = row.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()                  # vanish at once; deleteLater alone leaves a ghost until the event loop runs
                w.setParent(None)
                w.deleteLater()

    def rebuild(self) -> None:
        self._clear(self.in_row)
        self._clear(self.out_row)
        self.source_cards.clear()
        self.output_cards.clear()
        for sid in self.mixer.sources:
            card = SourceCard(self, sid)
            self.source_cards[sid] = card
            self.in_row.addWidget(card, 1)
        add_in = AddCard("Add input", "A mic, an app that's playing, or all system audio",
                         compact=bool(self.mixer.sources))
        add_in.clicked.connect(self.add_input)
        self.in_row.addWidget(add_in, 1 if not self.mixer.sources else 0)
        for oid in self.mixer.outputs:
            card = OutputCard(self, oid)
            self.output_cards[oid] = card
            self.out_row.addWidget(card, 1)
        add_out = AddCard("Add output", "Speakers, headphones or a Bluetooth device", compact=bool(self.mixer.outputs))
        add_out.clicked.connect(self.add_output)
        self.out_row.addWidget(add_out, 1 if not self.mixer.outputs else 0)
        for w in self.findChildren(QWidget):
            if hasattr(w, "rescale") and not isinstance(w, (SourceCard, OutputCard, AddCard)):
                w.rescale()
        self.body.setStretchFactor(self.in_box, len(self.mixer.sources) + 1)
        self.body.setStretchFactor(self.out_box, len(self.mixer.outputs) + 1)
        self.refresh_status()

    def _add_default_output(self) -> None:
        try:
            first = self.providers.outputs()[0].label
        except Exception:
            first = "Speakers"
        self.mixer.add_output(first, "")
        self.engine.sync()
        self.rebuild()

    # ---- actions ------------------------------------------------------------------------------------
    def _used(self) -> dict:
        src = list(self.mixer.sources.values())
        return {"app": {s.app.lower() for s in src if s.kind == "app"},
                "mic": {s.device for s in src if s.kind == "mic"},
                "system": {s.device for s in src if s.kind == "system"},
                "out": {o.device or default_name("out") for o in self.mixer.outputs.values() if o.kind == "device"}}

    def add_input(self) -> None:
        dlg = PickerDialog("input", self.providers, self, used=self._used())
        if dlg.exec() and dlg.spec:
            s = dlg.spec
            self.mixer.add_source(s["kind"], s["name"], s.get("device", ""), s.get("app", ""))
            self.engine.sync()
            self.rebuild()

    def add_output(self) -> None:
        dlg = PickerDialog("output", self.providers, self, used=self._used())
        if dlg.exec() and dlg.spec:
            self.mixer.add_output(dlg.spec["name"], dlg.spec["device"])
            self.engine.sync()
            self.rebuild()

    def change_device(self, kind: str, ident: str) -> None:
        dlg = PickerDialog("input" if kind == "source" else "output", self.providers, self, replace=True,
                           used=self._used())
        if not (dlg.exec() and dlg.spec):
            return
        s = dlg.spec
        with self.mixer.lock:
            if kind == "source":
                st = self.mixer.sources[ident]
                st.kind, st.name, st.device, st.app = s["kind"], s["name"], s.get("device", ""), s.get("app", "")
            else:
                st = self.mixer.outputs[ident]
                st.name, st.device = s["name"], s["device"]
        self.engine.sync()                      # only this one stream is reopened; nothing else stops
        self.rebuild()

    def rename(self, kind: str, ident: str) -> None:
        st = (self.mixer.sources if kind == "source" else self.mixer.outputs)[ident]
        text, ok = QInputDialog.getText(self, "Rename", "Name", text=st.name)
        if ok and text.strip():
            st.name = text.strip()
            self.rebuild()

    def remove(self, kind: str, ident: str) -> None:
        if ident in self.eq_dialogs:
            self.eq_dialogs.pop(ident).close()
        (self.mixer.remove_source if kind == "source" else self.mixer.remove_output)(ident)
        self.engine.sync()
        self.rebuild()

    def card_menu(self, kind: str, ident: str, pos) -> None:
        menu = QMenu(self)
        menu.addAction("Rename…", lambda: self.rename(kind, ident))
        if kind == "output" and self.mixer.outputs[ident].kind == "group":
            menu.addAction("Edit surround system…", lambda: self.open_surround_system(ident))
        else:
            if kind == "output":
                menu.addAction("Surround sound & spatial audio…", lambda: self.open_surround(ident))
            menu.addAction("Change device…" if kind == "output" else "Change input…",
                           lambda: self.change_device(kind, ident))
        menu.addSeparator()
        menu.addAction("Remove", lambda: self.remove(kind, ident))
        menu.exec(pos)

    def open_surround(self, oid: str) -> None:
        def changed():
            self.engine.sync()                  # only this output reopens, with the new speaker layout
            self.refresh_status()
        SurroundDialog(self.mixer.outputs[oid], changed, self).exec()

    def open_surround_system(self, oid: str | None = None) -> None:
        def save(ident, name, layout, upmix, speakers):
            if ident is None or ident not in self.mixer.outputs:
                ident = self.mixer.add_group(name, layout, upmix, speakers)
            else:
                with self.mixer.lock:
                    o = self.mixer.outputs[ident]
                    o.name, o.layout, o.upmix, o.speakers = name, layout, upmix, speakers
            self.engine.sync()                  # only this surround system reopens; everything else keeps playing
            self.rebuild()
            return ident

        state = self.mixer.outputs[oid] if oid else None
        SurroundSystemDialog(self.providers, state, self, save, self.engine.test_speaker).exec()

    def open_routing(self) -> None:
        RoutingDialog(self.mixer, self.sync_routes, self).exec()
        self.sync_routes()

    def sync_routes(self) -> None:
        for card in self.source_cards.values():
            card.sync_routes()

    def open_performance(self) -> None:
        PerformanceDialog(self.engine, self).exec()

    def open_format(self) -> None:
        if FormatDialog(self.engine, self).exec():
            self.update_engine_label()
            self.rebuild()

    def open_eq(self, kind: str, ident: str) -> None:
        if ident in self.eq_dialogs:
            self.eq_dialogs[ident].raise_()
            self.eq_dialogs[ident].activateWindow()
            return
        st = (self.mixer.sources if kind == "source" else self.mixer.outputs)[ident]
        cards = self.source_cards if kind == "source" else self.output_cards

        def changed():
            if ident in cards:
                cards[ident].refresh_eq()

        dlg = EqDialog(st.name, st, changed, self)
        dlg.finished.connect(lambda _=0, i=ident: self.eq_dialogs.pop(i, None))
        self.eq_dialogs[ident] = dlg
        dlg.show()

    @staticmethod
    def _swatch(name: str) -> QIcon:
        pal = theme.PALETTES[name]
        pm = QPixmap(32, 32)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        g = QLinearGradient(4, 4, 28, 28)
        g.setColorAt(0, QColor(*pal["a"]))
        g.setColorAt(1, QColor(*pal["b"]))
        p.setBrush(g)
        p.setPen(QColor(255, 255, 255, 140))
        p.drawEllipse(4, 4, 24, 24)
        p.end()
        return QIcon(pm)

    def settings_menu(self, pos) -> None:
        menu = QMenu(self)
        menu.addSection("Look")
        group = QActionGroup(menu)
        for name in theme.PALETTES:
            label = "Your own look" if name == theme.CUSTOM else name
            a = QAction(self._swatch(name), label, menu, checkable=True, checked=name == self.palette)
            group.addAction(a)
            a.triggered.connect(lambda _=False, n=name: self.set_palette(n))
            menu.addAction(a)
        menu.addAction("Upload your own background…", self.choose_background)
        menu.addAction("Pick a theme colour…", self.choose_colour)
        menu.addSeparator()
        menu.addSection("Windows sound")
        mute = menu.addAction("Silence the original sound (only SpudMix is heard)")
        mute.setCheckable(True)
        mute.setChecked(self.mute_original)
        mute.toggled.connect(lambda v: self.set_takeover(mute_original=v))
        lock = menu.addAction("Hold output devices at 100% (faders are absolute)")
        lock.setCheckable(True)
        lock.setChecked(self.lock_volume)
        lock.toggled.connect(lambda v: self.set_takeover(lock_volume=v))
        hide = menu.addAction("Keep streams from hearing the original app too")
        hide.setCheckable(True)
        hide.setChecked(self.hide_apps)
        hide.setToolTip("Mutes the apps SpudMix captures at the app itself, so Discord or OBS do not pick up "
                        "both the app and SpudMix's copy of it. Turn it off if an app goes silent in SpudMix.")
        hide.toggled.connect(lambda v: self.set_takeover(hide_apps=v))
        menu.addSeparator()
        menu.addAction("Routing: which app plays where…", self.open_routing)
        menu.addAction("Audio format and buffer…", self.open_format)
        menu.addAction("Build a surround system…", lambda: self.open_surround_system())
        menu.addAction("Performance…", self.open_performance)
        menu.addSeparator()
        menu.addAction("Full screen (F11)", self.toggle_fullscreen)
        menu.addAction(f"About SpudMix {__version__}", self.open_about)
        menu.exec(pos)

    def _load_custom(self, spec: dict | None) -> None:
        """Bring back the user's own look from settings; a picture that has gone missing falls back to its colours."""
        if not spec:
            return
        try:
            spec = dict(spec)
            if spec.get("image") and not Path(spec["image"]).exists():
                spec["image"] = None
            theme.set_custom(spec)
        except Exception:
            theme.PALETTES.pop(theme.CUSTOM, None)

    def choose_background(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Choose a background picture", str(Path.home()),
                                              "Pictures (*.png *.jpg *.jpeg *.webp *.bmp *.gif)")
        if not path:
            return
        img = QImage(path)
        if img.isNull():
            QMessageBox.warning(self, "Background", "That file could not be opened as a picture.")
            return
        keep = self._keep_background(path)
        spec = theme.extract_colors(img)
        spec["image"] = str(keep)
        theme.set_custom(spec)
        self.set_palette(theme.CUSTOM)

    @staticmethod
    def _keep_background(path: str) -> Path:
        """Copy the picture next to the settings so the look survives the original being moved or deleted."""
        folder = config.config_path().parent
        folder.mkdir(parents=True, exist_ok=True)
        for old in folder.glob("background-*"):
            old.unlink(missing_ok=True)
        target = folder / f"background-{int(time.time())}{Path(path).suffix.lower()}"
        shutil.copyfile(path, target)
        return target

    def choose_colour(self) -> None:
        start = QColor(*theme.ACCENT_RGB)
        col = QColorDialog.getColor(start, self, "Pick a theme colour")
        if not col.isValid():
            return
        theme.set_custom(theme.make_palette((col.red(), col.green(), col.blue())))
        self.set_palette(theme.CUSTOM)

    def open_about(self) -> None:
        AboutDialog(self).exec()

    def set_palette(self, name: str) -> None:
        self.palette = theme.set_palette(name)
        QApplication.instance().setStyleSheet(theme.qss())
        self.root.set_look(name)
        self.refresh_status()
        for child in self.findChildren(QWidget):
            child.update()

    def set_takeover(self, mute_original: bool | None = None, lock_volume: bool | None = None,
                     hide_apps: bool | None = None) -> None:
        if hide_apps is not None:
            self.hide_apps = hide_apps
        if mute_original is not None:
            self.mute_original = mute_original
        if lock_volume is not None:
            self.lock_volume = lock_volume
        self.apply_takeover()

    def apply_takeover(self) -> None:
        on = self.engine.running
        self.endpoints.apply(self.mixer, on and self.mute_original, on and self.lock_volume, on and self.hide_apps)

    def set_engine(self, on: bool) -> None:
        if on:
            self.engine.start()
        else:
            self.engine.stop()
        self.apply_takeover()
        self.engine_switch.blockSignals(True)
        self.engine_switch.setChecked(on)
        self.engine_switch.blockSignals(False)
        self.update_engine_label()
        self.refresh_status()

    def update_engine_label(self) -> None:
        if not self.engine.running:
            self.engine_status.setText("Stopped")
            return
        extra_ms = self.engine.stats()[1]
        extra = f" · buffer +{extra_ms:.0f} ms" if extra_ms >= 1 else ""
        extra += f" · {self.engine.notice}" if getattr(self.engine, "notice", "") else ""
        extra += f" · {self.endpoints.notice}" if self.endpoints.notice else ""
        self.engine_status.setText(self.engine.format_text() + extra)

    def toggle_fullscreen(self) -> None:
        self.showNormal() if self.isFullScreen() else self.showFullScreen()

    # ---- live updates -------------------------------------------------------------------------------
    def refresh_status(self) -> None:
        for card in (*self.source_cards.values(), *self.output_cards.values()):
            card.refresh_status()

    def tick(self) -> None:
        pump = getattr(self.engine, "pump", None)
        if pump is not None:
            pump()                                  # send edits to the engine process; revive it if it died
        zero = (0.0, 0.0)
        for cards in (self.source_cards, self.output_cards):
            for ident, card in cards.items():
                p = self.mixer.peaks.get(ident)
                card.meter.push(*(float(p[0]), float(p[1])) if p is not None else zero)
        self._ticks += 1
        if self._ticks % 25 == 0:                   # about once a second: follow the routing and undo volume keys
            self.apply_takeover()
        if self._ticks % 15 == 0:
            self.refresh_status()
            self.update_engine_label()

    # ---- responsive scaling -------------------------------------------------------------------------
    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        if hasattr(self, "_fit"):
            self._fit.start()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        QTimer.singleShot(0, self.refit)

    def refit(self) -> None:
        if scale.fit(self.width(), self.height()):
            self.apply_scale()

    def apply_scale(self) -> None:
        QApplication.instance().setStyleSheet(theme.qss())
        self._metrics()
        for w in (self, *self.eq_dialogs.values()):
            for child in w.findChildren(QWidget):
                if hasattr(child, "rescale"):
                    child.rescale()

    # ---- persistence --------------------------------------------------------------------------------
    def snapshot(self) -> dict:
        return {"mixer": self.mixer.to_dict(),
                "look": {"palette": self.palette, "custom": theme.PALETTES.get(theme.CUSTOM)},
                "latency": self.engine.latency,
                "rate": self.mixer.fs, "bits": self.engine.bits, "exclusive": self.engine.exclusive,
                "engine_on": self.engine.running,
                "takeover": {"mute_original": self.mute_original, "lock_volume": self.lock_volume,
                             "hide_apps": self.hide_apps},
                "geometry": bytes(self.saveGeometry().toBase64()).decode()}

    def closeEvent(self, e) -> None:
        data = self.snapshot()
        self.timer.stop()
        for d in list(self.eq_dialogs.values()):
            d.close()
        self.engine.stop()
        self.endpoints.shutdown()
        close = getattr(self.engine, "close", None)
        if close is not None:
            close()
        config.save(data)
        super().closeEvent(e)


def main() -> None:
    import sys

    app = QApplication(sys.argv)
    app.setApplicationName("SpudMix")
    app.setStyleSheet(theme.qss())
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


__all__ = ["BUFFERS", "LATENCY", "MainWindow", "main"]
