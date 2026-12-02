"""The "Light show" tab: pick, edit, preview and run lamp patterns."""

from typing import Dict, List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QGridLayout, QHBoxLayout, QHeaderView, QInputDialog,
    QLabel, QMessageBox, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from ..lightshow import MAX_MS, MIN_MS, SHOW_LAMPS, LightShow, ShowStore, Step, mask_of

SHORT = {"function": "Function", "restraints_unlock": "Unlock", "restart": "Restart", "estop": "E-stop",
         "dispatch_left": "L dispatch", "restraints_lock": "Lock", "dispatch_right": "R dispatch"}
COLORS = {"function": "#f1f3f5", "restraints_unlock": "#fab005", "restart": "#339af0", "estop": "#fa5252",
          "dispatch_left": "#40c057", "restraints_lock": "#fab005", "dispatch_right": "#40c057"}
COL_MS = len(SHOW_LAMPS)


class LightShowPage(QWidget):
    toggle_requested = Signal()     # Start / Stop pressed
    show_changed = Signal(object)   # the selected or edited LightShow

    def __init__(self, store: ShowStore, selected: str = "") -> None:
        super().__init__()
        self.store = store
        self._loading = False
        self._lit: Optional[int] = None
        self._step: Optional[int] = None
        self._build()
        names = store.names()
        self._refresh_list(names.index(selected) if selected in names else 0)

    @property
    def current(self) -> LightShow:
        return self.store.shows[max(0, self.cmb_show.currentIndex())]

    # ------------------------------------------------------------------ UI --
    def _build(self) -> None:
        v = QVBoxLayout(self)
        row = QHBoxLayout()
        row.addWidget(QLabel("Show:"))
        self.cmb_show = QComboBox()
        self.cmb_show.setMinimumWidth(200)
        row.addWidget(self.cmb_show)
        self.btn_new = QPushButton("New")
        self.btn_dup = QPushButton("Duplicate")
        self.btn_ren = QPushButton("Rename")
        self.btn_del = QPushButton("Delete")
        self.btn_restore = QPushButton("Restore built-ins")
        for b in (self.btn_new, self.btn_dup, self.btn_ren, self.btn_del, self.btn_restore):
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)

        row = QHBoxLayout()
        self.btn_run = QPushButton("Start light show")
        self.btn_run.setMinimumHeight(34)
        self.btn_run.setMinimumWidth(170)
        row.addWidget(self.btn_run)
        self.lbl_run = QLabel("")
        self.lbl_run.setWordWrap(True)
        row.addWidget(self.lbl_run, 1)
        v.addLayout(row)

        # on-screen copy of the panel lamps, so shows can be previewed without the panel
        preview = QGridLayout()
        self.dots: Dict[str, QLabel] = {}
        for n, lamp in enumerate(SHOW_LAMPS):
            dot = QLabel(SHORT[lamp])
            dot.setAlignment(Qt.AlignCenter)
            dot.setFixedSize(84, 34)
            self.dots[lamp] = dot
            r, c = (0, n) if n < 4 else (1, n - 4)
            preview.addWidget(dot, r, c)
        preview.setColumnStretch(4, 1)
        v.addLayout(preview)

        self.table = QTableWidget(0, len(SHOW_LAMPS) + 1)
        self.table.setHorizontalHeaderLabels([SHORT[i] for i in SHOW_LAMPS] + ["Duration"])
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        v.addWidget(self.table, 1)

        row = QHBoxLayout()
        self.btn_add = QPushButton("Add step")
        self.btn_copy = QPushButton("Copy step")
        self.btn_remove = QPushButton("Remove step")
        self.btn_up = QPushButton("Move up")
        self.btn_down = QPushButton("Move down")
        for b in (self.btn_add, self.btn_copy, self.btn_remove, self.btn_up, self.btn_down):
            row.addWidget(b)
        row.addStretch(1)
        self.spn_all = QSpinBox()
        self.spn_all.setRange(MIN_MS, MAX_MS)
        self.spn_all.setSingleStep(50)
        self.spn_all.setValue(400)
        self.spn_all.setSuffix(" ms")
        row.addWidget(self.spn_all)
        self.btn_all = QPushButton("Set all durations")
        row.addWidget(self.btn_all)
        v.addLayout(row)
        note = QLabel("Each row is one step: click a cell to light that lamp. A row with nothing lit turns "
                      "everything off. The show loops. Click a row number to select it.")
        note.setWordWrap(True)
        note.setStyleSheet("color: gray;")
        v.addWidget(note)

        self.cmb_show.currentIndexChanged.connect(lambda _i: self._on_chosen())
        self.btn_run.clicked.connect(self.toggle_requested)
        self.btn_new.clicked.connect(self._new)
        self.btn_dup.clicked.connect(self._duplicate)
        self.btn_ren.clicked.connect(self._rename)
        self.btn_del.clicked.connect(self._delete)
        self.btn_restore.clicked.connect(self._restore)
        self.btn_add.clicked.connect(self.add_step)
        self.btn_copy.clicked.connect(self.copy_step)
        self.btn_remove.clicked.connect(self.remove_step)
        self.btn_up.clicked.connect(lambda: self.move_step(-1))
        self.btn_down.clicked.connect(lambda: self.move_step(1))
        self.btn_all.clicked.connect(self.set_all_durations)
        self.set_running(False, "")
        self.set_preview(0, None)

    # ---------------------------------------------------------------- shows --
    def _refresh_list(self, index: int) -> None:
        self._loading = True
        self.cmb_show.clear()
        self.cmb_show.addItems(self.store.names())
        self.cmb_show.setCurrentIndex(max(0, min(index, len(self.store.shows) - 1)))
        self._loading = False
        self._on_chosen()

    def reload(self) -> None:
        self._refresh_list(self.cmb_show.currentIndex())

    def _on_chosen(self) -> None:
        if self._loading:
            return
        self._fill_table(0)
        self.show_changed.emit(self.current)

    def _ask(self, title: str, default: str) -> str:
        text, ok = QInputDialog.getText(self, title, "Show name:", text=default)
        return text.strip() if ok else ""

    def _new(self) -> None:
        name = self._ask("New show", "My show")
        if name:
            self._refresh_list(self.store.add(LightShow(name)))

    def _duplicate(self) -> None:
        s = self.current.copy()
        s.name += " copy"
        self._refresh_list(self.store.add(s))

    def _rename(self) -> None:
        s = self.current
        name = self._ask("Rename show", s.name)
        if not name or name == s.name:
            return
        if name.lower() in (n.lower() for n in self.store.names() if n != s.name):
            QMessageBox.warning(self, "Rename", "A show with that name already exists.")
            return
        s.name = name
        self.store.save()
        self._refresh_list(self.cmb_show.currentIndex())

    def _delete(self) -> None:
        if QMessageBox.question(self, "Delete", f"Delete show '{self.current.name}'?") != QMessageBox.Yes:
            return
        self.store.delete(self.cmb_show.currentIndex())
        self._refresh_list(0)

    def _restore(self) -> None:
        if QMessageBox.question(
                self, "Restore built-ins",
                "Put the built-in shows back to how they shipped? Your other shows are kept.") != QMessageBox.Yes:
            return
        self.store.restore_builtins()
        self.reload()

    # ---------------------------------------------------------------- steps --
    def _fill_table(self, select: int) -> None:
        self._loading = True
        steps = self.current.steps
        self.table.setRowCount(0)
        self.table.setRowCount(len(steps))
        self.boxes: List[Dict[str, QPushButton]] = []
        self.durations: List[QSpinBox] = []
        for r, step in enumerate(steps):
            row_boxes = {}
            for c, lamp in enumerate(SHOW_LAMPS):
                box = QPushButton()   # lit cell = lamp on
                box.setCheckable(True)
                box.setStyleSheet(
                    "QPushButton { background: transparent; border: 1px solid #777; border-radius: 4px;"
                    " margin: 3px 8px; }"
                    f"QPushButton:checked {{ background: {COLORS[lamp]}; border-color: {COLORS[lamp]}; }}")
                box.setChecked(bool(step.lamps & mask_of(lamp)))
                box.toggled.connect(lambda on, r=r, lamp=lamp: self._on_box(r, lamp, on))
                self.table.setCellWidget(r, c, box)
                row_boxes[lamp] = box
            spin = QSpinBox()
            spin.setRange(MIN_MS, MAX_MS)
            spin.setSingleStep(50)
            spin.setSuffix(" ms")
            spin.setValue(step.ms)
            spin.valueChanged.connect(lambda val, r=r: self._on_duration(r, val))
            self.table.setCellWidget(r, COL_MS, spin)
            self.boxes.append(row_boxes)
            self.durations.append(spin)
        self.table.selectRow(max(0, min(select, len(steps) - 1)))
        self.btn_remove.setEnabled(len(steps) > 1)
        self._step = None
        self._loading = False

    def _edited(self) -> None:
        self.store.save()
        self.show_changed.emit(self.current)

    def _on_box(self, row: int, lamp: str, on: bool) -> None:
        if self._loading:
            return
        step = self.current.steps[row]
        step.lamps = step.lamps | mask_of(lamp) if on else step.lamps & ~mask_of(lamp)
        self._edited()

    def _on_duration(self, row: int, value: int) -> None:
        if self._loading:
            return
        self.current.steps[row].ms = value
        self._edited()

    def _selected(self) -> int:
        return max(0, self.table.currentRow())

    def _insert(self, step: Step) -> None:
        at = self._selected() + 1
        self.current.steps.insert(at, step)
        self._fill_table(at)
        self._edited()

    def add_step(self) -> None:
        self._insert(Step(0, self.spn_all.value()))

    def copy_step(self) -> None:
        s = self.current.steps[self._selected()]
        self._insert(Step(s.lamps, s.ms))

    def remove_step(self) -> None:
        if len(self.current.steps) <= 1:
            return
        at = self._selected()
        del self.current.steps[at]
        self._fill_table(at)
        self._edited()

    def move_step(self, by: int) -> None:
        steps, at = self.current.steps, self._selected()
        to = at + by
        if not 0 <= to < len(steps):
            return
        steps[at], steps[to] = steps[to], steps[at]
        self._fill_table(to)
        self._edited()

    def set_all_durations(self) -> None:
        for s in self.current.steps:
            s.ms = self.spn_all.value()
        self._fill_table(self._selected())
        self._edited()

    # ------------------------------------------------------------ run state --
    def set_running(self, running: bool, status: str) -> None:
        self.btn_run.setText("Stop light show" if running else "Start light show")
        self.lbl_run.setText(status or "Display mode: runs the selected show on the panel. No keys are sent.")

    def set_preview(self, mask: int, step: Optional[int]) -> None:
        if mask != self._lit:
            self._lit = mask
            for lamp, dot in self.dots.items():
                on = bool(mask & mask_of(lamp))
                bg, fg = (COLORS[lamp], "#111") if on else ("#3a3a3e", "#999")
                dot.setStyleSheet(f"background: {bg}; color: {fg}; border-radius: 8px; font-weight: bold;")
        if step is not None and step != self._step:
            self.table.scrollTo(self.table.model().index(step, 0))
        if step != self._step:
            self._step = step
            for r in range(self.table.rowCount()):
                item_text = f"▶ {r + 1}" if r == step else str(r + 1)
                self.table.setVerticalHeaderItem(r, QTableWidgetItem(item_text))
