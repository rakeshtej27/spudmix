"""Device selection dialog."""
from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QDialog, QDialogButtonBox, QGridLayout, QHBoxLayout, QLabel, QVBoxLayout

from ..mixer import ALL_BUSES, STRIP_NAMES

NONE = "— none —"


class DeviceDialog(QDialog):
    BLOCKS = (128, 256, 512, 1024, 2048)

    def __init__(self, devices: dict, sel_in: dict, sel_out: dict, block: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Audio devices")
        self.setModal(True)
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 16)
        root.setSpacing(14)
        cols = QHBoxLayout()
        cols.setSpacing(28)
        self.in_boxes, self.out_boxes = {}, {}
        cols.addLayout(self._column("INPUTS", STRIP_NAMES, devices["inputs"], sel_in, self.in_boxes))
        cols.addLayout(self._column("OUTPUTS", ALL_BUSES, devices["outputs"], sel_out, self.out_boxes))
        root.addLayout(cols)
        row = QHBoxLayout()
        row.addWidget(QLabel("Buffer size (frames)"))
        self.block = QComboBox()
        self.block.setMinimumWidth(100)
        for b in self.BLOCKS:
            self.block.addItem(str(b), b)
        self.block.setCurrentText(str(block))
        row.addWidget(self.block)
        row.addStretch()
        root.addLayout(row)
        hint = QLabel("Lower buffer sizes reduce latency but may crackle. Pick a virtual cable for VIRT inputs and B buses.")
        hint.setObjectName("readout")
        hint.setWordWrap(True)
        root.addWidget(hint)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        root.addWidget(bb)

    @staticmethod
    def _column(title, names, options, selected, store):
        grid = QGridLayout()
        grid.setVerticalSpacing(8)
        head = QLabel(title)
        head.setObjectName("section")
        grid.addWidget(head, 0, 0, 1, 2)
        for r, name in enumerate(names, start=1):
            grid.addWidget(QLabel(name), r, 0)
            cb = QComboBox()
            cb.addItem(NONE)
            for _, label in options:
                cb.addItem(label)
            if selected.get(name) in [lbl for _, lbl in options]:
                cb.setCurrentText(selected[name])
            grid.addWidget(cb, r, 1)
            store[name] = cb
        return grid

    def result_selection(self):
        pick = lambda boxes: {k: b.currentText() for k, b in boxes.items() if b.currentText() != NONE}  # noqa: E731
        return pick(self.in_boxes), pick(self.out_boxes), int(self.block.currentData())
