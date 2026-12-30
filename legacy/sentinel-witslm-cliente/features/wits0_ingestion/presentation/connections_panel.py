from typing import Optional
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QSplitter, QMessageBox
)
from PySide6.QtCore import Qt, QTimer, Signal

from features.wits0_ingestion.presentation.state.telemetry_metrics_buffer import TelemetryMetricsBuffer
from features.wits0_ingestion.presentation.views.connection_table_widget import ConnectionTableWidget
from features.wits0_ingestion.presentation.views.connection_form_widget import ConnectionFormWidget
from features.wits0_ingestion.presentation.views.dual_console_widget import DualConsoleWidget
from shared.presentation.dialogs.context_help_dialog import (
    ContextHelpDialog, HelpSection
)
from shared.presentation.widgets.context_help_button import ContextHelpButton
from ui.styles.theme_manager import ThemeManager
from ui.styles.tokens import ThemeTokens


class ConnectionsPanel(QWidget):
    """
    Panel de Entradas WITS0 (Driving Adapter).
    Ensambla la tabla de interfaces, el formulario polimórfico y la consola dual.
    """
    request_mapping_view = Signal(int)

    def __init__(
        self,
        bridge_manager,
        parent=None,
        db_manager=None,
        license_service=None,
    ):
        super().__init__(parent)
        self.bridge = bridge_manager
        self.db = db_manager or getattr(bridge_manager, 'db', None)
        self.license_service = (
            license_service
            or getattr(getattr(bridge_manager, "service", None), "license_service", None)
        )

        self.telemetry = TelemetryMetricsBuffer(max_frames=1500)
        self.current_conn_id: Optional[int] = None
        self.theme_manager = ThemeManager()
        self._tokens: ThemeTokens = self.theme_manager.tokens

        self._setup_ui()
        self._wire_signals()
        self._apply_theme(self._tokens)
        self.theme_manager.theme_changed.connect(self._apply_theme)
        self.load_connections()

        self.kpi_timer = QTimer(self)
        self.kpi_timer.timeout.connect(self._on_kpi_timer_tick)
        self.kpi_timer.start(1000)

    def _setup_ui(self):
        self._root_layout = QVBoxLayout(self)
        self._root_layout.setContentsMargins(6, 6, 6, 6)
        self._root_layout.setSpacing(6)

        self._header_layout = QHBoxLayout()
        self._header_layout.setContentsMargins(4, 0, 4, 0)
        self._header_layout.setSpacing(8)
        title_layout = QVBoxLayout()
        title_layout.setContentsMargins(0, 0, 0, 0)
        title_layout.setSpacing(1)
        self.lbl_title = QLabel("Entradas WITS0")
        title_layout.addWidget(self.lbl_title)
        self.lbl_subtitle = QLabel(
            "Administre interfaces seriales, TCP y UDP, y revise la telemetría "
            "recibida en tiempo real."
        )
        title_layout.addWidget(self.lbl_subtitle)
        self._header_layout.addLayout(title_layout, 1)
        self.btn_help = ContextHelpButton("Mostrar ayuda de entradas WITS0")
        self.btn_help.clicked.connect(self.show_context_help)
        self._header_layout.addWidget(self.btn_help)
        self._root_layout.addLayout(self._header_layout)

        self._splitter = QSplitter(Qt.Horizontal)

        # Panel Izquierdo: Tabla y Formulario
        left_widget = QWidget()
        self._left_layout = QVBoxLayout(left_widget)
        self._left_layout.setContentsMargins(4, 4, 4, 4)
        self._left_layout.setSpacing(8)

        self.table = ConnectionTableWidget(self)
        self._left_layout.addWidget(self.table, 2)

        self.form = ConnectionFormWidget(
            self.bridge,
            self,
            license_service=self.license_service,
        )
        self._left_layout.addWidget(self.form)

        self._splitter.addWidget(left_widget)

        # Panel Derecho: Centro de Datos y Consolas
        self.console = DualConsoleWidget(self)
        self._splitter.addWidget(self.console)

        self._splitter.setSizes([460, 640])
        self._root_layout.addWidget(self._splitter)

    def apply_density(self, metrics) -> None:
        """Ajusta la densidad del panel y de sus componentes hijos."""
        self._root_layout.setContentsMargins(
            metrics.layout_margin,
            metrics.layout_margin,
            metrics.layout_margin,
            metrics.layout_margin,
        )
        self._root_layout.setSpacing(metrics.layout_spacing)
        self._header_layout.setContentsMargins(4, 0, 4, 0)
        self._header_layout.setSpacing(metrics.layout_spacing)
        self._left_layout.setContentsMargins(4, 4, 4, 4)
        self._left_layout.setSpacing(metrics.layout_spacing)
        for widget in (self.table, self.form, self.console):
            apply_density = getattr(widget, "apply_density", None)
            if callable(apply_density):
                apply_density(metrics)

    def _wire_signals(self):
        # 1. Señales de la Tabla
        self.table.connection_selected.connect(self._on_connection_selected)
        if hasattr(self.table, 'quick_toggle_requested'):
            self.table.quick_toggle_requested.connect(self._on_toggle_connection_by_id)
        if hasattr(self.table, 'mapping_requested'):
            self.table.mapping_requested.connect(lambda cid: self.request_mapping_view.emit(cid))
        if hasattr(self.table, 'delete_requested'):
            self.table.delete_requested.connect(self._on_delete_connection)

        # 2. Señales del Formulario (Guardar, Nuevo, Eliminar)
        self.form.save_requested.connect(self._on_save_connection)
        self.form.test_requested.connect(self._on_test_connection)
        self.form.new_requested.connect(self._on_new_connection)
        self.form.delete_requested.connect(self._on_delete_connection)

        # 3. Consola Dual
        self.console.inject_test_requested.connect(self._inject_sample_frame)
        self.console.export_requested.connect(self._export_to_txt)
        self.console.open_notepad_requested.connect(self._open_in_notepad)

        # 4. Señales del Bridge
        if hasattr(self.bridge, 'raw_frame_received_signal'):
            self.bridge.raw_frame_received_signal.connect(self._on_raw_frame_received)
        if hasattr(self.bridge, 'status_changed_signal'):
            self.bridge.status_changed_signal.connect(self._on_status_changed)
        if hasattr(self.bridge, 'log_emitted_signal'):
            self.bridge.log_emitted_signal.connect(self._on_log_emitted)

    def load_connections(self):
        if hasattr(self.bridge, 'get_all_connections'):
            connections = self.bridge.get_all_connections()
        elif self.db and hasattr(self.db, 'get_connections'):
            connections = self.db.get_connections()
        else:
            connections = []

        self.table.populate(connections, self.bridge.is_running)

    def _on_connection_selected(self, conn_id: int):
        """Al cambiar de fila, alineamos la consola al estado actual de esa interfaz."""
        if self.current_conn_id != conn_id:
            self.current_conn_id = conn_id
            self.telemetry = TelemetryMetricsBuffer(max_frames=1500)
            self.console.reset_displays()

        is_running = self.bridge.is_running(conn_id) if hasattr(self.bridge, 'is_running') else False
        initial_state = "STREAMING" if is_running else "STOPPED"
        self.console.set_connection_state(initial_state, f"Seleccionada conexión #{conn_id}")

        if hasattr(self.bridge, 'get_connection'):
            conn_data = self.bridge.get_connection(conn_id)
        elif self.db and hasattr(self.db, 'get_connection'):
            conn_data = self.db.get_connection(conn_id)
        else:
            conn_data = None

        if conn_data:
            self.form.set_connection_data(conn_id, conn_data, is_running)

    def _on_test_connection(self, data: dict):
        """Ejecuta una prueba real del recurso serial/TCP/UDP sin iniciar el worker."""
        if not hasattr(self.bridge, 'test_connection'):
            QMessageBox.warning(
                self,
                "Prueba no disponible",
                "El adaptador de ingesta no expone la prueba de enlace.",
            )
            return

        ok, message = self.bridge.test_connection(self.current_conn_id, data)
        self._on_log_emitted(self.current_conn_id, "INFO" if ok else "ERROR", message)
        if ok:
            QMessageBox.information(self, "Prueba de Conexión", message)
        else:
            QMessageBox.warning(self, "Prueba de Conexión", message)

    def _on_save_connection(self, data: dict):
        if hasattr(self.bridge, 'save_connection'):
            saved_id = self.bridge.save_connection(data)
        elif self.db and hasattr(self.db, 'save_connection'):
            saved_id = self.db.save_connection(data)
        else:
            saved_id = data.get('id')

        self.current_conn_id = saved_id
        # Sincronizar el formulario con los datos guardados
        self.form.set_connection_data(saved_id, data, self.bridge.is_running(saved_id) if hasattr(self.bridge, 'is_running') else False)
        
        QMessageBox.information(self, "Guardado", f"Conexión '{data.get('name')}' guardada correctamente.")
        self.load_connections()

    def _on_new_connection(self):
        self.current_conn_id = None
        self.table.clearSelection()
        self.form.clear_form()
        
    def _on_delete_connection(self):
        if not self.current_conn_id:
            return QMessageBox.warning(self, "Aviso", "Seleccione una conexión a eliminar.")

        reply = QMessageBox.question(
            self, "Confirmar Eliminación",
            "¿Desea eliminar la conexión seleccionada?",
            QMessageBox.Yes | QMessageBox.No
        )
        if reply == QMessageBox.Yes:
            self.bridge.stop_connection(self.current_conn_id)
            if hasattr(self.bridge, 'delete_connection'):
                self.bridge.delete_connection(self.current_conn_id)
            elif self.db:
                self.db.delete_connection(self.current_conn_id)

            self._on_new_connection()
            self.load_connections()

    def _on_toggle_connection_by_id(self, conn_id: int):
        """Conmuta la recepción por ID (invocado desde el botón rápido de la tabla o doble clic)."""
        is_currently_running = self.bridge.is_running(conn_id) if hasattr(self.bridge, 'is_running') else False

        if is_currently_running:
            # 1. Proceso de Detención Inmediata
            self.table.update_connection_status(conn_id, "STOPPED")
            if str(conn_id) == str(self.current_conn_id):
                self.console.set_connection_state("STOPPED", f"Deteniendo recepción en interfaz #{conn_id}...")
                self.form.update_connection_state(False)
            self.bridge.stop_connection(conn_id)
        else:
            # 2. Proceso de Conexión Reactiva con Estado Intermedio
            self.table.update_connection_status(conn_id, "CONNECTING")
            if str(conn_id) == str(self.current_conn_id):
                self.console.set_connection_state("CONNECTING", f"Iniciando enlace en interfaz #{conn_id}...")

            if hasattr(self.bridge, 'get_connection'):
                conn_data = self.bridge.get_connection(conn_id)
            elif self.db and hasattr(self.db, 'get_connection'):
                conn_data = self.db.get_connection(conn_id)
            else:
                conn_data = None

            started = self.bridge.start_connection(conn_id, conn_data)
            if not started:
                self._on_status_changed(
                    conn_id,
                    "ERROR: no se pudo abrir el enlace",
                    self._tokens.semantic_error,
                )

            
    def _on_toggle_connection(self):
        if not self.current_conn_id:
            QMessageBox.warning(self, "Aviso", "Seleccione o guarde una conexión primero.")
            return
        self._on_toggle_connection_by_id(self.current_conn_id)
    
    def _on_raw_frame_received(self, conn_id: int, raw_frame: str):
        if str(conn_id) != str(self.current_conn_id):
            return
        self.telemetry.push_frame(raw_frame)
        self.console.flash_led()
        self.console.append_raw_frame(raw_frame)

    def _on_status_changed(self, conn_id: int, status_txt: str, color_hex: str):
        """Canaliza estados físicos y lógicos a la tabla, consola y formulario."""
        upper = status_txt.upper()
        # "DESCONECTADO" contiene la subcadena "CONECT"; se excluyen primero
        # los estados negativos para no mostrar un enlace activo por error.
        negative = any(tag in upper for tag in (
            "DESCONECT", "RECONECT", "REINTENT", "FALLO", "ERROR", "DETENID", "STOPPED"
        ))
        is_running = (not negative) and any(tag in upper for tag in (
            "STREAM", "LÍNEA", "ACTIVO", "CONECTADO", "ESCUCHANDO"
        ))

        self.table.update_connection_status(conn_id, status_txt)

        if str(conn_id) == str(self.current_conn_id):
            detail_msg = f"Interfaz #{conn_id}: {status_txt}"
            if hasattr(self.console, 'set_connection_state'):
                self.console.set_connection_state(status_txt, detail_msg)
            if hasattr(self.form, 'update_connection_state'):
                self.form.update_connection_state(is_running)
    
    def _on_log_emitted(self, conn_id: int, level: str, msg: str):
        if str(conn_id) == str(self.current_conn_id):
            self.console.append_log(level, msg)

    def _on_kpi_timer_tick(self):
        rate = self.telemetry.consume_cadence_rate()
        self.console.update_kpi_display(
            self.telemetry.pkt_counter, rate, self.telemetry.bytes_counter
        )

    def _inject_sample_frame(self):
        """Inyecta una trama y conmuta inmediatamente el estado a STREAMING en tabla y consola."""
        if not self.current_conn_id:
            return QMessageBox.warning(self, "Aviso", "Seleccione una conexión de la lista para inyectar la trama.")

        depth = 1250.0 + (self.telemetry.pkt_counter * 0.1)
        sample = f"&&\n0108{depth:.2f}\n0110{depth:.2f}\n01120015.30\n011315.4\n01168.5\n01184200\n!!"
        
        # Simular activación reactiva
        self._on_status_changed(
            self.current_conn_id, "STREAMING", self._tokens.semantic_success
        )
        self.bridge.inject_simulated_frame(self.current_conn_id, sample)
        
    def _export_to_txt(self):
        conn_name = self.form.txt_name.text().strip() or "WITS0"
        self.console.export_buffer_to_txt(self.telemetry.get_buffer(), conn_name)

    def _open_in_notepad(self):
        self.console.open_buffer_in_notepad(self.telemetry.get_buffer())

    # -------------------------------------------------------------------------
    # Ayuda contextual y tema
    # -------------------------------------------------------------------------
    def show_context_help(self) -> None:
        dialog = ContextHelpDialog(
            title="Ayuda: Entradas WITS0",
            subtitle="Configuración de interfaces, telemetría y consolas de diagnóstico.",
            sections=self._help_sections(),
            parent=self,
        )
        dialog.exec()

    def _help_sections(self) -> list[HelpSection]:
        return [
            HelpSection(
                "Interfaces de entrada",
                "La tabla central lista las conexiones WITS0 configuradas. "
                "Puede crear una interfaz serial, TCP o UDP, probar el enlace y "
                "activar o detener la recepción desde la propia fila.",
                (
                    "Use 'Nueva conexión' para definir nombre, tipo y parámetros del enlace.",
                    "El botón de prueba verifica el recurso sin iniciar el worker.",
                    "El estado de cada fila se actualiza con los eventos del bridge.",
                ),
            ),
            HelpSection(
                "Formulario de conexión",
                "El formulario cambia según el tipo de enlace. Para serial configure "
                "puerto, baudios, bits de datos, paridad y bits de parada; para TCP "
                "o UDP configure host y puerto.",
                (
                    "Guarde los cambios antes de iniciar la recepción.",
                    "Los campos inválidos se marcan antes de guardar.",
                ),
            ),
            HelpSection(
                "Consola dual y telemetría",
                "La consola derecha muestra las tramas crudas y los eventos del "
                "sistema. Las métricas de paquetes, bytes y cadencia se actualizan "
                "cada segundo para diagnosticar el enlace.",
                (
                    "Use 'Inyectar trama' para validar el flujo sin hardware.",
                    "Exporte el búfer a TXT o ábralo en el editor para su análisis.",
                    "El LED de actividad parpadea cuando llega una trama nueva.",
                ),
            ),
            HelpSection(
                "Mapeo y licencia",
                "Desde una conexión puede abrir el mapeo de canales para asociar "
                "los códigos WITS0 con mnemónicos WITSML. La ingesta concurrente y "
                "los protocolos disponibles dependen de la licencia activa.",
                (
                    "El módulo 'core' siempre está habilitado.",
                    "Revise 'Sistema' > 'Licencia...' si una capacidad aparece restringida.",
                ),
            ),
        ]

    def _apply_theme(self, tokens: ThemeTokens) -> None:
        self._tokens = tokens
        self.lbl_title.setStyleSheet(
            f"color: {tokens.text_primary}; font-size: 14px; font-weight: bold;"
        )
        self.lbl_subtitle.setStyleSheet(
            f"color: {tokens.text_secondary}; font-size: 11px;"
        )