"""Panel "Configuración": preferencias de la aplicación."""
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from features.wits0_ingestion.presentation.controller import Wits0Controller
from shared.app_metadata import APP_NAME, APP_VERSION
from shared.config_store import Settings
from shared.timefmt import local_offset


class SettingsPanel(QWidget):
    def _row(self, form: QFormLayout, text: str, field) -> None:
        """Fila con etiqueta creada aquí, de ancho común: los campos de todos los grupos quedan alineados.

        (Guardar las etiquetas que crea Qt dentro del layout causaba una doble liberación al cerrar.)
        """
        label = QLabel(text)
        label.setMinimumWidth(230)
        form.addRow(label, field)
        self.form_labels.append(label)

    def __init__(self, controller: Wits0Controller, *, data_dir: Path, on_theme: Callable[[str], None]) -> None:
        super().__init__()
        self.c, self.data_dir, self._on_theme = controller, Path(data_dir), on_theme
        self.form_labels = []
        cfg = controller.config
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        title = QLabel("Configuración")
        title.setObjectName("Title")
        root.addWidget(title)

        server = QGroupBox("Servidor WMLS")
        f = QFormLayout(server)
        self.url = QLineEdit(cfg.server_url)
        self.url.setPlaceholderText("https://servidor/witsml")
        self.user = QLineEdit(cfg.server_user)
        self.user.setPlaceholderText("Cuenta de servicio")
        self.timeout = QSpinBox()
        self.timeout.setRange(5, 600)
        self.timeout.setSuffix(" s")
        self.timeout.setValue(cfg.settings.request_timeout_s)
        self._row(f, "URL por omisión", self.url)
        self._row(f, "Usuario por omisión", self.user)
        self._row(f, "Tiempo de espera por solicitud", self.timeout)
        note = QLabel("El secreto de la cuenta nunca se guarda: se pide al conectar. "
                      "El tiempo de espera aplica a la siguiente conexión.")
        note.setObjectName("Muted")
        note.setWordWrap(True)
        f.addRow(note)
        root.addWidget(server)

        rt = QGroupBox("Envío en tiempo real (fuentes WITS0)")
        g = QFormLayout(rt)
        self.interval = QSpinBox()
        self.interval.setRange(250, 60000)
        self.interval.setSingleStep(250)
        self.interval.setSuffix(" ms")
        self.interval.setValue(cfg.settings.send_interval_ms)
        self.reconnect = QSpinBox()
        self.reconnect.setRange(1, 300)
        self.reconnect.setSuffix(" s")
        self.reconnect.setValue(cfg.settings.reconnect_s)
        self._row(g, "Enviar lotes cada", self.interval)
        self._row(g, "Reconectar TCP tras", self.reconnect)
        root.addWidget(rt)

        traj = QGroupBox("Trayectorias")
        tf = QFormLayout(traj)
        self.dls_threshold = QDoubleSpinBox()
        self.dls_threshold.setRange(1.0, 50.0)
        self.dls_threshold.setDecimals(1)
        self.dls_threshold.setSingleStep(0.5)
        self.dls_threshold.setSuffix(" °/30 m")
        self.dls_threshold.setValue(cfg.settings.dls_warn_per_30m)
        self.dls_threshold.setToolTip("Al revisar un survey, las estaciones con un DLS mayor se marcan como "
                                      "sospechosas. En pies se aplica el equivalente por 100 ft.")
        self._row(tf, "Umbral de dogleg sospechoso", self.dls_threshold)
        root.addWidget(traj)

        look = QGroupBox("Apariencia")
        h = QFormLayout(look)
        self.theme = QComboBox()
        self.theme.addItem("Oscuro", "dark")
        self.theme.addItem("Claro", "light")
        self.theme.setCurrentIndex(max(0, self.theme.findData(cfg.settings.theme)))
        self._row(h, "Tema", self.theme)
        root.addWidget(look)

        data = QGroupBox("Datos y versión")
        d = QFormLayout(data)
        # Un widget contenedor, no un layout suelto: addRow(layout) sin padre se libera dos veces al cerrar (PySide).
        folder_box = QWidget()
        folder = QHBoxLayout(folder_box)
        folder.setContentsMargins(0, 0, 0, 0)
        self.folder = QLabel(str(self.data_dir))
        self.folder.setObjectName("Muted")
        open_btn = QPushButton("Abrir carpeta")
        open_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.data_dir))))
        folder.addWidget(self.folder, 1)
        folder.addWidget(open_btn)
        self._row(d, "Configuración y auditoría", folder_box)
        self._row(d, "Versión", QLabel(f"{APP_NAME} {APP_VERSION} · WMLS 1.4.1.1"))
        self._row(d, "Zona horaria del equipo", QLabel(f"UTC{local_offset()}"))
        root.addWidget(data)

        bar = QHBoxLayout()
        self.errors = QLabel()
        self.errors.setObjectName("Error")
        self.errors.setWordWrap(True)
        self.status = QLabel()
        self.status.setObjectName("Muted")
        self.save_btn = QPushButton("Guardar")
        self.save_btn.setObjectName("Primary")
        bar.addWidget(self.errors, 1)
        bar.addWidget(self.status)
        bar.addWidget(self.save_btn)
        root.addLayout(bar)
        root.addStretch(1)

        # Sin flechas: con la hoja de estilo se dibujan casi invisibles; teclado y rueda siguen funcionando.
        for spin in (self.timeout, self.interval, self.reconnect, self.dls_threshold):
            spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        for w in (self.url, self.user):
            w.textChanged.connect(self._validate)
        self.dls_threshold.valueChanged.connect(self._validate)
        for w in (self.timeout, self.interval, self.reconnect):
            w.valueChanged.connect(self._validate)
        self.theme.currentIndexChanged.connect(self._validate)
        self.save_btn.clicked.connect(self._save)
        self._validate()

    def _settings(self) -> Settings:
        return Settings(self.timeout.value(), self.interval.value(), self.reconnect.value(), self.theme.currentData(),
                        dls_warn_per_30m=self.dls_threshold.value())

    def _validate(self) -> None:
        self.status.clear()
        errors = self._settings().errors()
        url = self.url.text().strip()
        if url and not url.lower().startswith("https://"):
            errors.append("La URL debe usar HTTPS: el DataStore rechaza WMLS sin TLS.")
        self.errors.setText(" ".join(errors))
        self.save_btn.setEnabled(not errors)

    def _save(self) -> None:
        settings = self._settings()
        theme_changed = settings.theme != self.c.config.settings.theme
        self.c.save_settings(settings, self.url.text().strip(), self.user.text().strip())
        if theme_changed:
            self._on_theme(settings.theme)
        self.status.setText("Guardado.")
