"""Panel "Configuración": preferencias de la aplicación."""
import dataclasses
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QScrollArea,
    QFileDialog,
    QAbstractSpinBox,
    QCheckBox,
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

from features.settings.presentation.servers_group import ServersGroup
from features.wits0_ingestion.presentation.controller import Wits0Controller
from shared.app_metadata import APP_NAME, APP_VERSION
from shared.autostart import Autostart, default_registry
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

    def __init__(self, controller: Wits0Controller, *, data_dir: Path, on_theme: Callable[[str], None],
                 autostart: "Autostart | None" = None) -> None:
        super().__init__()
        self.c, self.data_dir, self._on_theme = controller, Path(data_dir), on_theme
        self.autostart = autostart or Autostart(default_registry())
        self.form_labels = []
        cfg = controller.config
        # La página crece (servidores, cola…): va dentro de un área con desplazamiento.
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        page = QWidget()
        scroll.setWidget(page)
        outer.addWidget(scroll)
        root = QVBoxLayout(page)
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

        self.servers = ServersGroup(self.c)
        root.addWidget(self.servers)

        queue = QGroupBox("Cola de transmisión")
        qf = QFormLayout(queue)
        st = cfg.settings
        self.queue_usage = QLabel("Se mide cada 10 s mientras la app está abierta.")
        self.queue_usage.setObjectName("Muted")
        self.queue_usage.setWordWrap(True)
        self._row(qf, "Uso actual", self.queue_usage)
        qdir_box = QWidget()
        qdir = QHBoxLayout(qdir_box)
        qdir.setContentsMargins(0, 0, 0, 0)
        self.queue_dir = QLabel(st.queue_dir or str(self.data_dir))
        self.queue_dir.setObjectName("Muted")
        self.queue_dir.setToolTip("Puede ser otro disco. El cambio aplica al volver a abrir la app.")
        self._queue_dir_value = st.queue_dir
        change = QPushButton("Cambiar…")
        change.setToolTip("Cambiar carpeta · elige dónde se guarda la cola; aplica al volver a abrir la app")
        change.clicked.connect(self._pick_queue_dir)
        qdir.addWidget(self.queue_dir, 1)
        qdir.addWidget(change)
        self._row(qf, "Carpeta de la cola", qdir_box)

        def pct(value: int) -> QSpinBox:
            box = QSpinBox()
            box.setRange(1, 99)
            box.setSuffix(" %")
            box.setValue(value)
            return box
        self.queue_warn, self.queue_high, self.queue_critical = (
            pct(st.queue_warn_pct), pct(st.queue_high_pct), pct(st.queue_critical_pct))
        levels_box = QWidget()
        levels = QHBoxLayout(levels_box)
        levels.setContentsMargins(0, 0, 0, 0)
        for text, box in (("Aviso", self.queue_warn), ("Alto", self.queue_high), ("Crítico", self.queue_critical)):
            levels.addWidget(QLabel(text))
            levels.addWidget(box)
        levels.addStretch(1)
        levels_box.setToolTip("Porcentaje del espacio disponible que ocupa la cola (cola ÷ (cola + libre)). "
                              "Cada cambio de nivel queda en Auditoría y se ve en la barra de estado.")
        self._row(qf, "Niveles de alerta", levels_box)
        self.queue_reserve = QDoubleSpinBox()
        self.queue_reserve.setRange(0.1, 100.0)
        self.queue_reserve.setDecimals(1)
        self.queue_reserve.setSuffix(" GB libres")
        self.queue_reserve.setValue(st.queue_reserve_gb)
        self.queue_reserve.setToolTip("La cola nunca usa este espacio: al alcanzarlo deja de guardar filas nuevas, "
                                      "conserva las más viejas y lo avisa en Auditoría.")
        self._row(qf, "Reserva del disco", self.queue_reserve)
        self.audit_days = QSpinBox()
        self.audit_days.setRange(1, 365)
        self.audit_days.setSuffix(" días")
        self.audit_days.setValue(st.audit_compress_days)
        self.audit_days.setToolTip("Las operaciones más viejas pasan a archivos .gz mensuales que no se borran.")
        self._row(qf, "Comprimir la auditoría después de", self.audit_days)
        root.addWidget(queue)
        if hasattr(self.c, "volume"):
            self.c.volume.connect(self._show_volume)

        rec = QGroupBox("Grabación WITS0")
        rf = QFormLayout(rec)
        self.record = QLabel("Siempre activa: todo lo que llega se guarda sin mapear, aunque no se transmita.")
        self.record.setToolTip("Las tramas se guardan sin mapear, con su hora de llegada. Después se pueden mapear "
                               "y transmitir desde una hora elegida, o exportar como texto.")
        self._row(rf, "Grabación", self.record)
        self.recording_days = QSpinBox()
        self.recording_days.setRange(1, 365)
        self.recording_days.setSuffix(" días")
        self.recording_days.setValue(st.recording_days)
        self.recording_days.setToolTip("Lo grabado más viejo se borra solo. Se revisa cada hora.")
        self._row(rf, "Conservar", self.recording_days)
        self.recording_mb = QSpinBox()
        self.recording_mb.setRange(50, 100000)
        self.recording_mb.setSingleStep(256)
        self.recording_mb.setSuffix(" MB como máximo")
        self.recording_mb.setValue(st.recording_max_mb)
        self.recording_mb.setToolTip("Al pasar de este tamaño se borra lo más viejo primero.")
        self._row(rf, "Tamaño", self.recording_mb)
        self.recording_usage = QLabel(self._recording_text())
        self.recording_usage.setObjectName("Muted")
        self.recording_usage.setWordWrap(True)
        self._row(rf, "Uso actual", self.recording_usage)
        root.addWidget(rec)

        start = QGroupBox("Inicio")
        sf = QFormLayout(start)
        self.start_with_windows = QCheckBox("Abrir la aplicación al iniciar sesión en Windows")
        self.start_with_windows.setChecked(self.autostart.is_enabled())
        self.start_with_windows.setEnabled(self.autostart.supported)
        self.start_with_windows.setToolTip(
            "Junto con «Reanudar al abrir» de cada transmisión, tras un corte de luz o un reinicio el equipo "
            "vuelve a transmitir sin que nadie la abra." if self.autostart.supported
            else "Solo disponible en Windows.")
        self._row(sf, "Windows", self.start_with_windows)
        root.addWidget(start)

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
        open_btn.setToolTip("Abrir carpeta · muestra la configuración y la auditoría en el explorador de archivos")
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
        self.save_btn.setToolTip("Guardar · aplica la configuración de esta página")
        self.save_btn.setObjectName("Primary")
        bar.addWidget(self.errors, 1)
        bar.addWidget(self.status)
        bar.addWidget(self.save_btn)
        # Fuera del área con desplazamiento: Guardar y los errores quedan visibles aunque la página sea larga.
        bar.setContentsMargins(16, 8, 16, 12)
        outer.addLayout(bar)
        root.addStretch(1)

        # Sin flechas: con la hoja de estilo se dibujan casi invisibles; teclado y rueda siguen funcionando.
        for spin in (self.timeout, self.interval, self.reconnect, self.dls_threshold, self.queue_warn,
                     self.queue_high, self.queue_critical, self.queue_reserve, self.audit_days,
                     self.recording_days, self.recording_mb):
            spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        for w in (self.url, self.user):
            w.textChanged.connect(self._validate)
        self.dls_threshold.valueChanged.connect(self._validate)
        for w in (self.timeout, self.interval, self.reconnect, self.queue_warn, self.queue_high,
                  self.queue_critical, self.queue_reserve, self.audit_days, self.recording_days, self.recording_mb):
            w.valueChanged.connect(self._validate)
        self.start_with_windows.toggled.connect(self._validate)
        self.theme.currentIndexChanged.connect(self._validate)
        self.save_btn.clicked.connect(self._save)
        self._validate()

    def _settings(self) -> Settings:
        return dataclasses.replace(
            self.c.config.settings, request_timeout_s=self.timeout.value(), send_interval_ms=self.interval.value(),
            reconnect_s=self.reconnect.value(), theme=self.theme.currentData(),
            dls_warn_per_30m=self.dls_threshold.value(), queue_dir=self._queue_dir_value,
            queue_warn_pct=self.queue_warn.value(), queue_high_pct=self.queue_high.value(),
            queue_critical_pct=self.queue_critical.value(), queue_reserve_gb=self.queue_reserve.value(),
            audit_compress_days=self.audit_days.value(),
            recording_days=self.recording_days.value(), recording_max_mb=self.recording_mb.value(),
            start_with_windows=self.start_with_windows.isChecked())

    def _recording_text(self) -> str:
        store = getattr(self.c, "recording", None)
        if store is None:
            return "Sin grabación en esta sesión."
        try:
            mb = store.total_bytes() / (1024 * 1024)
        except Exception:
            return "No se pudo leer la grabación."
        return f"{mb:.1f} MB en {store.path.parent}"

    def _pick_queue_dir(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Carpeta de la cola", self.queue_dir.text())
        if path:
            self._queue_dir_value = path
            self.queue_dir.setText(path + "  (aplica al volver a abrir la app)")
            self._validate()

    def _show_volume(self, report) -> None:
        from features.transmission_queue.domain.volume import describe
        self.queue_usage.setText(describe(report))
        self.queue_usage.setObjectName({"normal": "Muted", "aviso": "Warning", "alto": "Warning"}.get(
            report.level, "Error"))
        self.queue_usage.style().unpolish(self.queue_usage)
        self.queue_usage.style().polish(self.queue_usage)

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
        self.autostart.set_enabled(settings.start_with_windows)
        if theme_changed:
            self._on_theme(settings.theme)
        self.status.setText("Guardado.")

    def save(self) -> None:
        self._save()
