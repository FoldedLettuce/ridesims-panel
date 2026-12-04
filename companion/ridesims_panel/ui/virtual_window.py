"""On-screen copy of the panel (SCE-10PBA, 2x5), drawn to match the Ride Panel Planner layout."""

import math
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ..protocol import INPUT_BY_ID
from ..virtual import VirtualPanel

CELL = 112.5                 # drawing units per 2.25 inch hole spacing
FACE_W, FACE_H = 665.5, 378.0

COLORS = {"green": ("#46e273", "#1c5a2b"), "amber": ("#ffb534", "#7c4a10"), "blue": ("#5c97ff", "#192f70"),
          "white": ("#fffbe4", "#bfc2bb"), "red": ("#ff4537", "#6c1515")}

# input id, row, column, kind, plate legend, plate colour, lens colour, guarded, position labels
LAYOUT = [
    ("power_key", 0, 0, "key", "Power", "green", None, False, ("OFF", "ON")),
    ("function", 0, 1, "pb", "Function", "green", "white", True, None),
    ("restraints_unlock", 0, 2, "pb", "Restraints unlock", "green", "amber", True, None),
    ("restart", 0, 3, "pb", "Restart", "green", "blue", True, None),
    ("estop", 0, 4, "estop", "E-stop", "red", "red", False, None),
    ("dispatch_left", 1, 0, "pb", "Dispatch", "green", "green", False, None),
    ("gates", 1, 1, "sel", "Gates", "green", None, False, ("CLOSE", "OPEN")),
    ("restraints_lock", 1, 2, "pb", "Restraints lock", "green", "amber", True, None),
    ("station", 1, 3, "lever", "Station", "green", None, False, ("1", "2")),
    ("dispatch_right", 1, 4, "pb", "Dispatch", "green", "green", False, None),
]
MOMENTARY = "pb"


def cell_center(row: int, col: int) -> QPointF:
    return QPointF(FACE_W / 2 + (col - 2) * CELL, FACE_H / 2 + (row - 0.5) * CELL)


def _circle(p: QPainter, r: float, fill, x: float = 0, y: float = 0) -> None:
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(fill) if isinstance(fill, str) else fill)
    p.drawEllipse(QPointF(x, y), r, r)


def _chrome(r: float) -> QLinearGradient:
    g = QLinearGradient(-r, -r, r, r)
    for at, c in ((0, "#fafbfc"), (0.4, "#c9ced2"), (0.7, "#868c92"), (1, "#dfe3e6")):
        g.setColorAt(at, QColor(c))
    return g


def _lens(r: float, color: str, lit: bool) -> QRadialGradient:
    base = QColor(COLORS[color][0 if lit else 1])
    g = QRadialGradient(QPointF(-r * 0.25, -r * 0.35), r * 1.4)
    g.setColorAt(0, base.lighter(150 if lit else 130))
    g.setColorAt(0.55, base)
    g.setColorAt(1, base.darker(170))
    return g


def _font(size: float) -> QFont:
    f = QFont("Barlow Condensed")
    f.setStretch(QFont.Condensed)
    f.setBold(True)
    f.setPixelSize(max(1, round(size)))
    return f


def _text(p: QPainter, x: float, y: float, text: str, size: float, color: str, width: float = 100) -> None:
    f = _font(size)
    p.setFont(f)
    while size > 6 and p.fontMetrics().horizontalAdvance(text) > width - 6:
        size -= 0.5
        f = _font(size)
        p.setFont(f)
    p.setPen(QColor(color))
    p.drawText(QRectF(x - width / 2, y - 10, width, 20), Qt.AlignCenter, text)


class PanelFace(QWidget):
    def __init__(self, panel: VirtualPanel) -> None:
        super().__init__()
        self.panel = panel
        self._down: Optional[str] = None      # button held by the left mouse button
        self._stuck: set = set()              # buttons held down with a right click
        self._drawn = None
        self.setMinimumSize(int(FACE_W), int(FACE_H))
        self.setCursor(Qt.PointingHandCursor)

    def refresh(self) -> None:
        key = (self.panel.mask, self.panel.lamp_mask(), self.size())
        if key != self._drawn:
            self._drawn = key
            self.update()

    def _transform(self):
        s = min(self.width() / FACE_W, self.height() / FACE_H)
        return s, (self.width() - FACE_W * s) / 2, (self.height() - FACE_H * s) / 2

    def control_pos(self, input_id: str) -> QPointF:
        """Widget coordinates of a control's centre."""
        row, col = next((c[1], c[2]) for c in LAYOUT if c[0] == input_id)
        s, ox, oy = self._transform()
        c = cell_center(row, col)
        return QPointF(ox + c.x() * s, oy + (c.y() + 7) * s)

    def _hit(self, pos):
        for ctl in LAYOUT:
            d = pos - self.control_pos(ctl[0])
            if math.hypot(d.x(), d.y()) <= 50 * self._transform()[0]:
                return ctl
        return None

    # ---- mouse
    def mousePressEvent(self, ev) -> None:
        ctl = self._hit(ev.position())
        if ctl is None:
            return
        input_id, kind = ctl[0], ctl[3]
        if kind != MOMENTARY:
            self.panel.set_input(input_id, not self.panel.is_active(input_id))
        elif ev.button() == Qt.RightButton:
            self._stuck ^= {input_id}
            self.panel.set_input(input_id, input_id in self._stuck)
        elif ev.button() == Qt.LeftButton:
            self._stuck.discard(input_id)
            self._down = input_id
            self.panel.set_input(input_id, True)
        self.refresh()

    mouseDoubleClickEvent = mousePressEvent     # fast clicking must not lose presses

    def mouseReleaseEvent(self, ev) -> None:
        if ev.button() == Qt.LeftButton and self._down:
            self.panel.set_input(self._down, False)
            self._down = None
            self.refresh()

    def release_buttons(self) -> None:
        for ctl in LAYOUT:
            if ctl[3] == MOMENTARY:
                self.panel.set_input(ctl[0], False)
        self._down = None
        self._stuck.clear()

    # ---- drawing
    def paintEvent(self, _ev) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        s, ox, oy = self._transform()
        p.translate(ox, oy)
        p.scale(s, s)
        g = QLinearGradient(0, 0, 0, FACE_H)
        g.setColorAt(0, QColor("#b3b9b7"))
        g.setColorAt(1, QColor("#a2a8a6"))
        p.setPen(QPen(QColor("#8e9492"), 2))
        p.setBrush(g)
        p.drawRoundedRect(QRectF(1, 1, FACE_W - 2, FACE_H - 2), 6, 6)
        for x in (16, FACE_W - 16):
            for y in (16, FACE_H - 16):
                p.save()
                p.translate(x, y)
                _circle(p, 7.5, _chrome(7.5))
                p.rotate(35)
                p.fillRect(QRectF(-4.5, -1, 9, 2), QColor("#555b60"))
                p.restore()
        lamps = self.panel.lamp_mask()
        for ctl in LAYOUT:
            input_id, row, col = ctl[:3]
            p.save()
            p.translate(cell_center(row, col))
            self._plate(p, ctl[4], ctl[5])
            p.translate(0, 7)
            bit = INPUT_BY_ID[input_id].lamp_bit
            lit = bit is not None and bool(lamps >> bit & 1)
            self._control(p, ctl, self.panel.is_active(input_id), lit)
            p.restore()
        p.end()

    @staticmethod
    def _plate(p: QPainter, legend: str, color: str) -> None:
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#d03a35" if color == "red" else "#2f9654"))
        p.drawRoundedRect(QRectF(-50, -55, 100, 17), 2, 2)
        _text(p, 0, -46.5, legend.upper(), 11, "#ffffff")

    def _control(self, p: QPainter, ctl, active: bool, lit: bool) -> None:
        kind, color, guarded, labels = ctl[3], ctl[6], ctl[7], ctl[8]
        _circle(p, 44, "#565c62")
        _circle(p, 43, _chrome(43))
        _circle(p, 36, "#34393e")
        if kind == "pb":
            _circle(p, 39, QColor(0, 0, 0, 70), 3, 6)
            _circle(p, 40, "#c9ced2")
            if guarded:
                _circle(p, 37, _chrome(37))
                _circle(p, 34.5, "#0e1012")
            if lit:
                glow = QColor(COLORS[color][0])
                glow.setAlpha(110)
                _circle(p, 34.5 if guarded else 38, glow)
            _circle(p, 27 if guarded else 32, _chrome(30))
            r = (23 if guarded else 29.5) * (0.88 if active else 1)
            _circle(p, r, _lens(r, color, lit))
        elif kind == "estop":
            _circle(p, 40 if active else 44, QColor(0, 0, 0, 90), 2, 4)
            p.save()
            if active:
                p.scale(0.9, 0.9)
            _circle(p, 41, _chrome(41))
            if lit:
                _circle(p, 23, QColor(255, 69, 55, 140))
            _circle(p, 16, "#3a3f44")
            _circle(p, 14.5, _lens(14.5, "red", lit))
            p.restore()
        else:
            self._rotary(p, kind, active, labels)

    @staticmethod
    def _rotary(p: QPainter, kind: str, active: bool, labels) -> None:
        base = 180 if kind == "lever" else 0      # the station lever hangs downward
        angles = (-45 + base, 45 + base)
        _circle(p, 25 if kind == "key" else 30, _chrome(28) if kind == "key" else "#1d1f22")
        p.save()
        p.rotate(angles[int(active)])
        p.setPen(Qt.NoPen)
        if kind == "key":
            p.fillRect(QRectF(-2.2, -12, 4.4, 24), QColor("#2a2c2f"))
            p.fillRect(QRectF(-3, -23, 6, 11), QColor("#b28a2d"))
            p.setBrush(QColor("#c9a13f"))
            p.drawRoundedRect(QRectF(-10, -41, 20, 20), 6, 6)
            _circle(p, 3, "#6b5212", 0, -33)
        elif kind == "lever":
            path = QPainterPath(QPointF(-6, -40))
            for x, y in ((6, -40), (12, 6), (6, 20), (-6, 20), (-12, 6)):
                path.lineTo(x, y)
            path.closeSubpath()
            p.setBrush(QColor("#1c1e21"))
            p.drawPath(path)
            p.fillRect(QRectF(-1.5, -37, 3, 18), QColor("#f2f2f2"))
            _circle(p, 7, "#2b2e32")
        else:
            p.setBrush(QColor("#111214"))
            p.drawRoundedRect(QRectF(-9, -33, 18, 66), 7, 7)
            p.fillRect(QRectF(-1.8, -29, 3.6, 17), QColor("#f2f2f2"))
        p.restore()
        for i, angle in enumerate(angles):
            a = math.radians(angle)
            _text(p, 49 * math.sin(a), -49 * math.cos(a), labels[i], 10,
                  "#000000" if i == int(active) else "#4a5055", 36)


class VirtualPanelWindow(QWidget):
    closed = Signal()

    def __init__(self, panel: VirtualPanel) -> None:
        super().__init__()
        self.panel = panel
        self.setWindowTitle("RideSims Virtual Panel")
        # never take keyboard focus, so clicking here still types into the sim window
        self.setWindowFlags(Qt.Window | Qt.WindowDoesNotAcceptFocus | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        v = QVBoxLayout(self)
        self.face = PanelFace(panel)
        v.addWidget(self.face, 1)
        row = QHBoxLayout()
        self.lbl_audio = QLabel("Audio: idle")
        row.addWidget(self.lbl_audio, 1)
        self.chk_top = QCheckBox("Keep on top")
        self.chk_top.setChecked(True)
        self.chk_top.toggled.connect(self._set_on_top)
        row.addWidget(self.chk_top)
        self.chk_closed = QCheckBox("Simulate companion closed")
        self.chk_closed.setToolTip("Act like the PC app was quit, to try the light shows saved on the panel")
        self.chk_closed.toggled.connect(panel.set_companion_closed)
        row.addWidget(self.chk_closed)
        v.addLayout(row)
        hint = QLabel("Hold the left mouse button to hold a button. Right-click holds it until you right-click "
                      "again (for two-button dispatch). Click the E-stop, key and selectors to switch them.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: gray;")
        v.addWidget(hint)
        panel.audio.connect(lambda t: self.lbl_audio.setText(f"Audio: {t}"))
        self.resize(760, 500)

    def _set_on_top(self, on: bool) -> None:
        self.setWindowFlag(Qt.WindowStaysOnTopHint, on)
        self.show()

    def closeEvent(self, ev) -> None:
        self.face.release_buttons()
        self.panel.set_companion_closed(False)
        super().closeEvent(ev)
        self.closed.emit()
