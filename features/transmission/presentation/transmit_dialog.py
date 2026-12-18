"""«Transmitir»: desde ahora o también lo grabado a partir de una hora."""
from datetime import datetime, time, timezone
from typing import Callable, Optional

from PySide6.QtCore import QDateTime, QTimeZone
from PySide6.QtWidgets import (
    QButtonGroup,
    QDateTimeEdit,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from features.wits0_recording.adapters.recording_store import RecordingSummary


def default_since(summary: RecordingSummary, now: Optional[datetime] = None) -> Optional[datetime]:
    """Por omisión: lo grabado de hoy (desde la medianoche local), o desde el inicio si empezó después."""
    if not summary.frames or summary.first_at is None:
        return None
    now = (now or datetime.now(timezone.utc)).astimezone()
    midnight = datetime.combine(now.date(), time(0), tzinfo=now.tzinfo)
    return max(summary.first_at, midnight.astimezone(timezone.utc))


def _qdt(t: datetime) -> QDateTime:
    return QDateTime.fromSecsSinceEpoch(int(t.timestamp()), QTimeZone.systemTimeZone())


def _n(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def _local(t: datetime) -> str:
    return t.astimezone().strftime("%d/%m/%Y %H:%M:%S")


class TransmitDialog(QDialog):
    def __init__(self, parent: Optional[QWidget], source: str, summary: RecordingSummary,
                 count: Callable[[datetime], int]) -> None:
        super().__init__(parent)
        self._count = count
        self.setWindowTitle(f"Transmitir «{source}»")
        self.setMinimumWidth(460)
        root = QVBoxLayout(self)
        intro = QLabel("La recepción sigue sin cortes. Elige desde cuándo se envían los datos a los destinos.")
        intro.setWordWrap(True)
        root.addWidget(intro)
        self.now_radio = QRadioButton("Solo desde ahora")
        self.recorded_radio = QRadioButton("También lo grabado desde:")
        group = QButtonGroup(self)
        group.addButton(self.now_radio)
        group.addButton(self.recorded_radio)
        root.addWidget(self.now_radio)
        root.addWidget(self.recorded_radio)
        self.since = QDateTimeEdit()
        self.since.setCalendarPopup(True)
        self.since.setDisplayFormat("dd/MM/yyyy HH:mm:ss")
        root.addWidget(self.since)
        self.info = QLabel()
        self.info.setObjectName("Muted")
        self.info.setWordWrap(True)
        root.addWidget(self.info)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.ok_btn = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.ok_btn.setText("Transmitir")
        self.ok_btn.setObjectName("Primary")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        start = default_since(summary)
        if start is None:
            self.recorded_radio.setEnabled(False)
            self.since.setEnabled(False)
            self.now_radio.setChecked(True)
            self.info.setText("No hay nada grabado de esta fuente.")
        else:
            self.since.setMinimumDateTime(_qdt(summary.first_at))
            self.since.setMaximumDateTime(_qdt(summary.last_at))
            self.since.setDateTime(_qdt(start))
            self.recorded_radio.setChecked(True)
            self._grabado = (f"Grabado: {_n(summary.frames)} tramas, del {_local(summary.first_at)} "
                             f"al {_local(summary.last_at)}.")
        self.since.dateTimeChanged.connect(lambda *_: self._update())
        self.recorded_radio.toggled.connect(lambda *_: self._update())
        self._update()

    def since_value(self) -> Optional[datetime]:
        """None: solo desde ahora."""
        if not self.recorded_radio.isChecked():
            return None
        return datetime.fromtimestamp(self.since.dateTime().toSecsSinceEpoch(), tz=timezone.utc)

    def _update(self) -> None:
        self.since.setEnabled(self.recorded_radio.isChecked())
        since = self.since_value()
        if since is None:
            if self.recorded_radio.isEnabled():
                self.info.setText(self._grabado + " Lo grabado no se envía; se conserva.")
            return
        n = self._count(since)
        self.info.setText(self._grabado + f" Se enviarán primero {_n(n)} tramas grabadas, en orden, y después lo "
                          "que vaya llegando. Lo que el log de profundidad no acepte (repaso) va al log de repaso.")
