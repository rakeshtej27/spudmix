"""Global UI scale. Everything sized in "design pixels" goes through px(), so the interface grows and shrinks
with the window instead of staying tiny on large or high-resolution monitors."""
from __future__ import annotations

from PySide6.QtCore import QObject, Signal

BASE_W, BASE_H = 1280, 760          # window size at which scale == 1.0
MIN_SCALE, MAX_SCALE = 0.72, 3.0


class _Scale(QObject):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.factor = 1.0

    def fit(self, width: int, height: int) -> bool:
        f = min(width / BASE_W, height / BASE_H)
        f = round(max(MIN_SCALE, min(MAX_SCALE, f)) * 20) / 20          # 5 % steps avoid constant re-layout
        if f != self.factor:
            self.factor = f
            self.changed.emit()
            return True
        return False

    def px(self, v: float) -> int:
        return max(1, round(v * self.factor))

    def fpx(self, v: float) -> float:
        return v * self.factor


scale = _Scale()
px = scale.px
