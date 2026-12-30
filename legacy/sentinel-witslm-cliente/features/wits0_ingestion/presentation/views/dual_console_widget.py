"""
features/wits0_ingestion/presentation/views/dual_console_widget.py
Consola dual de diagnóstico y tramas WITS0 en vivo bajo Industrial Slate y QtAwesome.
Totalmente compatible con append_log, flash_led, open_buffer_in_notepad, KPIs y streaming.
"""
import time
import os
import subprocess
import tempfile
import datetime
from typing import Optional, List, Tuple, Any
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QTabWidget, QTextEdit,
    QPushButton, QLabel, QFrame, QCheckBox, QFileDialog, QMessageBox
)
from PySide6.QtCore import Qt, QTimer, Signal, QStandardPaths
from PySide6.QtGui import QTextCursor

from ui.styles.density import DensityManager, DensityMetrics
from ui.styles.icons import AppIcon
from ui.styles.icon_provider import IconProvider
from ui.styles.theme_manager import ThemeManager
from ui.styles.tokens import ThemeTokens


class DualConsoleWidget(QWidget):
    """Consola dividida en Diagnóstico de Enlace y Tramas en Vivo WITS0 con herramientas de exportación y KPIs."""

    inject_test_requested = Signal()
    inject_sample_requested = inject_test_requested
    export_requested = Signal()
    open_notepad_requested = Signal()
    clear_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.theme_manager = ThemeManager()
        self._density_manager = DensityManager()
        self._tokens: ThemeTokens = self.theme_manager.tokens
        self._density: DensityMetrics = self._density_manager.metrics
        self._is_paused = False

        self._setup_ui()
        self._apply_theme(self._tokens)
        self.theme_manager.theme_changed.connect(self._apply_theme)
        self._density_manager.density_changed.connect(self.apply_density)

    def _setup_ui(self):
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(6)

        # 1. Pestañas de Consola
        self.tabs = QTabWidget()

        # Consola 1: Diagnóstico
        self.txt_diag = QTextEdit()
        self.txt_diag.setReadOnly(True)
        self.tabs.addTab(self.txt_diag, " Diagnóstico de Enlace")

        # Consola 2: Tramas Crudas WITS0
        self.txt_stream = QTextEdit()
        self.txt_stream.setReadOnly(True)
        self.tabs.addTab(self.txt_stream, " Tramas en Vivo (WITS0)")

        self._layout.addWidget(self.tabs, 1)

        # 2. Barra de Herramientas y KPIs de Telemetría
        self._bar = QHBoxLayout()
        bar = self._bar
        bar.setSpacing(8)

        # Indicador de Trama Activa (LED)
        self.frame_led = QFrame()
        self.frame_led.setFixedSize(12, 12)
        bar.addWidget(self.frame_led)

        self.lbl_led_text = QLabel("ESPERA")
        bar.addWidget(self.lbl_led_text)

        self.led_timer = QTimer(self)
        self.led_timer.setSingleShot(True)
        self.led_timer.setInterval(120)
        self.led_timer.timeout.connect(self._reset_led)

        # Separador visual
        sep_kpi = QFrame()
        sep_kpi.setFrameShape(QFrame.VLine)
        sep_kpi.setFrameShadow(QFrame.Sunken)
        bar.addWidget(sep_kpi)

        # Etiquetas KPI
        self.lbl_kpi_pkts = QLabel("Tramas: 0")
        self.lbl_kpi_rate = QLabel("Cadencia: 0.0 pkt/s")
        self.lbl_kpi_bytes = QLabel("Tráfico: 0.0 KB")
        bar.addWidget(self.lbl_kpi_pkts)
        bar.addWidget(self.lbl_kpi_rate)
        bar.addWidget(self.lbl_kpi_bytes)

        bar.addSpacing(8)

        # Controles de Flujo de Visualización
        self.chk_autoscroll = QCheckBox("Auto-scroll")
        self.chk_autoscroll.setChecked(True)
        bar.addWidget(self.chk_autoscroll)

        self.chk_pause = QCheckBox("Pausar Vista")
        self.chk_pause.toggled.connect(self._on_pause_toggled)
        bar.addWidget(self.chk_pause)

        bar.addStretch()

        # Botón Inyección de Trama de Prueba
        self.btn_inject = QPushButton(" Inyectar Trama")
        self.btn_inject.setToolTip("Inyecta una trama de prueba WITS0 simulada en el enlace activo")
        self.btn_inject.clicked.connect(self.inject_test_requested.emit)
        bar.addWidget(self.btn_inject)

        # Botón Exportar TXT
        self.btn_export = QPushButton(" Exportar TXT")
        self.btn_export.setToolTip("Exporta el búfer de tramas registradas a un archivo .txt")
        self.btn_export.clicked.connect(self.export_requested.emit)
        bar.addWidget(self.btn_export)

        # Botón Ver en Notepad
        self.btn_notepad = QPushButton(" Ver en Notepad")
        self.btn_notepad.clicked.connect(self._on_notepad_clicked)
        bar.addWidget(self.btn_notepad)

        # Botón Limpiar
        self.btn_clear = QPushButton(" Limpiar")
        self.btn_clear.clicked.connect(self._on_clear_clicked)
        bar.addWidget(self.btn_clear)

        self._layout.addLayout(bar)

    def apply_density(self, metrics: DensityMetrics) -> None:
        self._density = metrics
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(metrics.card_spacing)
        self._bar.setSpacing(metrics.card_spacing)
        led_size = 10 if metrics.is_compact else 12
        self.frame_led.setFixedSize(led_size, led_size)
        self._apply_theme(self._tokens)

    # -------------------------------------------------------------------------
    # Métodos Públicos Requeridos por ConnectionsPanel
    # -------------------------------------------------------------------------
    def append_log(self, level: str, message: str):
        """Registra un mensaje de diagnóstico con nivel de severidad."""
        self.append_diagnostic(message, level=level.lower() if level else "info")

    def flash_led(self):
        """Dispara el destello del indicador LED ante la llegada de paquetes."""
        self.flash_frame_led()

    def update_kpi_display(self, pkts: int = 0, rate: float = 0.0, bytes_count: int = 0, **kwargs):
        """Actualiza reactivamente las métricas de paquetes, cadencia y volumen."""
        if bytes_count >= 1048576:
            traffic_str = f"{bytes_count / 1048576:.2f} MB"
        else:
            traffic_str = f"{bytes_count / 1024:.1f} KB"

        self.lbl_kpi_pkts.setText(f"Tramas: <b>{pkts:,}</b>")
        self.lbl_kpi_rate.setText(f"Cadencia: <b>{rate:.1f} pkt/s</b>")
        self.lbl_kpi_bytes.setText(f"Tráfico: <b>{traffic_str}</b>")

    def append_raw_frame(self, frame_text: str, epoch: Optional[int] = None):
        """Registra una trama entrante WITS0 en la consola de streaming."""
        self.flash_frame_led()
        if self._is_paused:
            return

        ts = time.strftime("%H:%M:%S", time.localtime(epoch)) if epoch else time.strftime("%H:%M:%S")
        tokens = self._tokens
        line = f"[{ts}] {frame_text.strip()}"
        self.txt_stream.append(line)

        if self.chk_autoscroll.isChecked():
            self.txt_stream.moveCursor(QTextCursor.End)

    def append_diagnostic(self, text: str, level: str = "info"):
        """Registra un mensaje con marca temporal en la consola de diagnóstico."""
        timestamp = time.strftime("%H:%M:%S")
        tokens = self._tokens
        color = tokens.text_primary
        lvl = level.lower()
        if "err" in lvl or "fallo" in lvl:
            color = tokens.semantic_error
        elif "warn" in lvl or "alerta" in lvl:
            color = tokens.semantic_warning
        elif "succ" in lvl or "ok" in lvl:
            color = tokens.semantic_success

        html = f'<span style="color: {tokens.text_secondary};">[{timestamp}]</span> <span style="color: {color};">{text}</span>'
        self.txt_diag.append(html)

        if self.chk_autoscroll.isChecked() and not self._is_paused:
            self.txt_diag.moveCursor(QTextCursor.End)

    def reset_displays(self):
        """Limpia las consolas al cambiar de conexión activa."""
        self.clear_consoles()
        self._reset_led()
        self.update_kpi_display(0, 0.0, 0)

    def set_connection_state(self, status_txt: str, detail_msg: str = ""):
        """Refleja el estado del enlace en la consola de diagnóstico."""
        level = "info"
        upper = status_txt.upper()
        if any(tag in upper for tag in ("ERROR", "FALLO", "DESCONECTADO")):
            level = "error"
        elif any(tag in upper for tag in ("REINTENTO", "WARNING", "ALERTA")):
            level = "warning"
        elif any(tag in upper for tag in ("CONECTADO", "STREAMING", "ACTIVO", "🟢")):
            level = "success"

        msg = detail_msg or f"Estado del Enlace: {status_txt}"
        self.append_diagnostic(msg, level=level)

    def open_buffer_in_notepad(self, buffer_data: Any):
        """Vuelca el búfer de telemetría a un archivo temporal y lo abre en Notepad."""
        lines = []
        if isinstance(buffer_data, list):
            for item in buffer_data:
                if isinstance(item, tuple) and len(item) == 2:
                    ts, frame = item
                    ts_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts)) if isinstance(ts, (int, float)) else str(ts)
                    lines.append(f"[{ts_str}]\n{frame.strip()}\n")
                else:
                    lines.append(f"{str(item).strip()}\n")
        elif isinstance(buffer_data, str):
            lines.append(buffer_data)

        content = "\n".join(lines) if lines else (self.txt_stream.toPlainText() or self.txt_diag.toPlainText())
        if not content:
            QMessageBox.information(self, "Aviso", "No hay tramas ni registros disponibles en el búfer.")
            return

        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as f:
            f.write(content)
            tmp_path = f.name

        if os.name == "nt":
            subprocess.Popen(["notepad.exe", tmp_path])

    def export_buffer_to_txt(self, buffer: List[Tuple[int, str]], conn_name: str):
        """Exporta el búfer de tramas a un archivo de texto en disco."""
        if not buffer:
            QMessageBox.warning(self, "Aviso", "No hay tramas registradas en el búfer para exportar.")
            return

        doc_dir = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)
        time_tag = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_name = "".join(c if c.isalnum() or c in ('-', '_') else '_' for c in conn_name)
        default_file = os.path.join(doc_dir, f"WITS0_{safe_name}_{time_tag}.txt")

        filepath, _ = QFileDialog.getSaveFileName(
            self,
            "Guardar Captura de Tramas WITS0",
            default_file,
            "Archivos de Texto (*.txt)"
        )
        if not filepath:
            return

        try:
            with open(filepath, "w", encoding="ascii", errors="ignore") as f:
                for epoch_val, raw_frame in buffer:
                    clean = raw_frame.strip()
                    if clean.endswith("!!"):
                        f.write(f"{clean[:-2].strip()}\n0119{epoch_val}\n!!\n")
                    else:
                        f.write(f"{clean}\n")
            QMessageBox.information(self, "Exportación Exitosa", f"Se exportaron {len(buffer)} tramas a:\n{filepath}")
        except Exception as e:
            QMessageBox.critical(self, "Error al Exportar", f"No se pudo guardar el archivo:\n{e}")

    # -------------------------------------------------------------------------
    # Operaciones Internas
    # -------------------------------------------------------------------------
    def flash_frame_led(self):
        tokens = self._tokens
        self.frame_led.setStyleSheet(f"""
            background-color: {tokens.semantic_success};
            border-radius: 6px;
        """)
        self.lbl_led_text.setText("TRAMA")
        self.lbl_led_text.setStyleSheet(f"color: {tokens.semantic_success}; font-weight: bold; font-size: 10px;")
        self.led_timer.start()

    def _reset_led(self):
        tokens = self._tokens
        self.frame_led.setStyleSheet(f"""
            background-color: {tokens.bg_elevated};
            border: 1px solid {tokens.border_subtle};
            border-radius: 6px;
        """)
        self.lbl_led_text.setText("ESPERA")
        self.lbl_led_text.setStyleSheet(f"color: {tokens.text_disabled}; font-size: 10px;")

    def _on_notepad_clicked(self):
        self.open_notepad_requested.emit()

    def _on_clear_clicked(self):
        self.clear_consoles()
        self.clear_requested.emit()

    def _on_pause_toggled(self, checked: bool):
        self._is_paused = checked

    def clear_consoles(self):
        self.txt_diag.clear()
        self.txt_stream.clear()

    def _apply_theme(self, tokens: ThemeTokens):
        self._tokens = tokens
        font_style = (
            "font-family: 'Consolas', 'Courier New', monospace; "
            f"font-size: {self._density.font_size_small}px; "
            f"background-color: {tokens.bg_canvas}; color: {tokens.text_primary}; "
            f"border: 1px solid {tokens.border_default};"
        )
        self.txt_diag.setStyleSheet(font_style)
        self.txt_stream.setStyleSheet(font_style)

        kpi_style = (
            f"color: {tokens.text_secondary}; "
            f"font-size: {self._density.font_size_small}px;"
        )
        self.lbl_kpi_pkts.setStyleSheet(kpi_style)
        self.lbl_kpi_rate.setStyleSheet(kpi_style)
        self.lbl_kpi_bytes.setStyleSheet(kpi_style)

        self.tabs.setTabIcon(0, IconProvider.get_icon(AppIcon.SETTINGS, color=tokens.border_focus))
        self.tabs.setTabIcon(1, IconProvider.get_icon(AppIcon.LIVE_TELEMETRY, color=tokens.semantic_success))

        self.btn_inject.setIcon(IconProvider.get_icon(AppIcon.ACTION_WIZARD, color=tokens.border_focus))
        self.btn_export.setIcon(IconProvider.get_icon(AppIcon.ACTION_EXPORT, color=tokens.text_primary))
        self.btn_notepad.setIcon(IconProvider.get_icon(AppIcon.FOLDER_OPEN, color=tokens.text_secondary))
        self.btn_clear.setIcon(IconProvider.get_icon(AppIcon.ACTION_DELETE, color=tokens.semantic_error))
        self._reset_led()