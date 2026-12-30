"""
features/wits0_ingestion/presentation/views/connection_form_widget.py
Formulario reactivo y polimórfico para interfaces WITS0 bajo Industrial Slate.
Soporta inyección flexible de dependencias, ciclo completo de señales CRUD,
autonegociación serial, cápsula de edición y compatibilidad con set_connection_data.
"""
from typing import Dict, Any, Optional, List
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel,
    QLineEdit, QComboBox, QSpinBox, QPushButton, QStackedWidget,
    QGroupBox, QMessageBox
)
from PySide6.QtCore import Signal, Qt

from features.wits0_ingestion.domain.models import TransportType
from shared.licensing.domain.models import SystemModule
from ui.styles.density import DensityManager, DensityMetrics
from ui.styles.icons import AppIcon
from ui.styles.icon_provider import IconProvider
from ui.styles.theme_manager import ThemeManager
from ui.styles.tokens import ThemeTokens


class ConnectionFormWidget(QWidget):
    """Formulario dinámico según el protocolo físico seleccionado con cápsula de edición y RS-232."""

    save_requested = Signal(dict)
    test_requested = Signal(dict)
    toggle_connection_requested = Signal()
    new_requested = Signal()
    new_connection_requested = new_requested

    delete_requested = Signal()
    delete_connection_requested = delete_requested

    def __init__(self, bridge_or_parent=None, parent: Optional[QWidget] = None, **kwargs):
        if parent is None and isinstance(bridge_or_parent, QWidget):
            real_parent = bridge_or_parent
            self.bridge = None
        else:
            real_parent = parent
            self.bridge = bridge_or_parent

        super().__init__(real_parent)
        self.theme_manager = ThemeManager()
        self._density_manager = DensityManager()
        self._tokens: ThemeTokens = self.theme_manager.tokens
        self._density: DensityMetrics = self._density_manager.metrics
        self._editing_id: Optional[int] = None
        self._is_running = False
        self.license_service = (
            kwargs.get("license_service")
            or getattr(getattr(self.bridge, "service", None), "license_service", None)
        )

        self._setup_ui()
        self._apply_theme(self._tokens)
        self.theme_manager.theme_changed.connect(self._apply_theme)
        self._density_manager.density_changed.connect(self.apply_density)

    def _setup_ui(self):
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(10)

        self.grp_box = QGroupBox("Parámetros del Enlace WITS0")
        self._grp_layout = QVBoxLayout(self.grp_box)
        self._grp_layout.setContentsMargins(12, 12, 12, 12)
        self._grp_layout.setSpacing(10)

        # 1. Cabecera con Cápsula de Estado
        self._header_bar = QHBoxLayout()
        header_bar = self._header_bar
        self.lbl_editing_capsule = QLabel("NUEVA CONEXIÓN")
        self.lbl_editing_capsule.setStyleSheet(
            f"font-size: {self._density.font_size_small}px; font-weight: bold; "
            f"padding: {self._density.badge_padding_v + 2}px {self._density.badge_padding_h + 2}px; "
            "border-radius: 4px;"
        )
        header_bar.addWidget(self.lbl_editing_capsule)
        header_bar.addStretch()
        self._grp_layout.addLayout(header_bar)

        # 2. Campos Globales (Nombre y Tipo de Enlace)
        self._grid_top = QGridLayout()
        grid_top = self._grid_top
        grid_top.setHorizontalSpacing(10)
        grid_top.setVerticalSpacing(8)

        self.lbl_name = QLabel("Nombre:")
        grid_top.addWidget(self.lbl_name, 0, 0)
        self.txt_name = QLineEdit()
        self.txt_name.setPlaceholderText("Ej. Cabina Mudlogging...")
        self.txt_name.textChanged.connect(self._on_name_text_changed)
        grid_top.addWidget(self.txt_name, 0, 1)

        self.lbl_type = QLabel("Tipo de Enlace:")
        grid_top.addWidget(self.lbl_type, 0, 2)
        self.cbo_type = QComboBox()
        self.cbo_type.addItems(["TCP Client", "TCP Server", "UDP Broadcast", "Serial RS-232"])
        self.cbo_type.currentIndexChanged.connect(self._on_type_changed)
        grid_top.addWidget(self.cbo_type, 0, 3)

        self._grp_layout.addLayout(grid_top)

        # 3. Stack Polimórfico de Protocolos
        self.stack = QStackedWidget()

        # Página 0: TCP Client
        page_tcp_cli = QWidget()
        lay_tcp_cli = QHBoxLayout(page_tcp_cli)
        lay_tcp_cli.setContentsMargins(0, 0, 0, 0)
        lay_tcp_cli.addWidget(QLabel("Host / IP:"))
        self.txt_tcp_cli_host = QLineEdit("127.0.0.1")
        lay_tcp_cli.addWidget(self.txt_tcp_cli_host, 1)
        lay_tcp_cli.addWidget(QLabel("Puerto:"))
        self.spn_tcp_cli_port = QSpinBox()
        self.spn_tcp_cli_port.setRange(1, 65535)
        self.spn_tcp_cli_port.setValue(5000)
        lay_tcp_cli.addWidget(self.spn_tcp_cli_port)
        self.stack.addWidget(page_tcp_cli)

        # Página 1: TCP Server
        page_tcp_srv = QWidget()
        lay_tcp_srv = QHBoxLayout(page_tcp_srv)
        lay_tcp_srv.setContentsMargins(0, 0, 0, 0)
        lay_tcp_srv.addWidget(QLabel("Bind IP:"))
        self.txt_tcp_srv_host = QLineEdit("0.0.0.0")
        lay_tcp_srv.addWidget(self.txt_tcp_srv_host, 1)
        lay_tcp_srv.addWidget(QLabel("Puerto:"))
        self.spn_tcp_srv_port = QSpinBox()
        self.spn_tcp_srv_port.setRange(1, 65535)
        self.spn_tcp_srv_port.setValue(5000)
        lay_tcp_srv.addWidget(self.spn_tcp_srv_port)
        self.stack.addWidget(page_tcp_srv)

        # Página 2: UDP Broadcast
        page_udp = QWidget()
        lay_udp = QHBoxLayout(page_udp)
        lay_udp.setContentsMargins(0, 0, 0, 0)
        lay_udp.addWidget(QLabel("Bind IP:"))
        self.txt_udp_host = QLineEdit("0.0.0.0")
        lay_udp.addWidget(self.txt_udp_host, 1)
        lay_udp.addWidget(QLabel("Puerto:"))
        self.spn_udp_port = QSpinBox()
        self.spn_udp_port.setRange(1, 65535)
        self.spn_udp_port.setValue(5000)
        lay_udp.addWidget(self.spn_udp_port)
        self.stack.addWidget(page_udp)

        # Página 3: Serial RS-232 con Detección y Autonegociación
        page_serial = QWidget()
        lay_serial = QGridLayout(page_serial)
        lay_serial.setContentsMargins(0, 0, 0, 0)
        lay_serial.setHorizontalSpacing(8)
        lay_serial.setVerticalSpacing(6)

        lay_serial.addWidget(QLabel("Puerto COM:"), 0, 0)
        self.cbo_serial_port = QComboBox()
        self.cbo_serial_port.setEditable(True)
        self._refresh_serial_ports()
        lay_serial.addWidget(self.cbo_serial_port, 0, 1)

        self.btn_detect_ports = QPushButton(" Detectar")
        self.btn_detect_ports.setToolTip("Detecta los puertos serie físicos disponibles en el sistema")
        self.btn_detect_ports.clicked.connect(self._refresh_serial_ports)
        lay_serial.addWidget(self.btn_detect_ports, 0, 2)

        lay_serial.addWidget(QLabel("Baudrate:"), 0, 3)
        self.cbo_serial_baud = QComboBox()
        self.cbo_serial_baud.addItems(["9600", "19200", "38400", "57600", "115200"])
        self.cbo_serial_baud.setCurrentText("9600")
        lay_serial.addWidget(self.cbo_serial_baud, 0, 4)

        lay_serial.addWidget(QLabel("Paridad:"), 1, 0)
        self.cbo_serial_parity = QComboBox()
        self.cbo_serial_parity.addItems(["None", "Even", "Odd", "Mark", "Space"])
        lay_serial.addWidget(self.cbo_serial_parity, 1, 1)

        lay_serial.addWidget(QLabel("Data / Stop:"), 1, 3)
        h_bits = QHBoxLayout()
        self.cbo_serial_data_bits = QComboBox()
        self.cbo_serial_data_bits.addItems(["8", "7"])
        h_bits.addWidget(self.cbo_serial_data_bits)
        self.cbo_serial_stop_bits = QComboBox()
        self.cbo_serial_stop_bits.addItems(["1", "2"])
        h_bits.addWidget(self.cbo_serial_stop_bits)
        lay_serial.addLayout(h_bits, 1, 4)

        self.btn_autonegotiate = QPushButton(" Autonegociar")
        self.btn_autonegotiate.setToolTip("Prueba combinaciones estándar de baudrates para sincronizar el flujo")
        self.btn_autonegotiate.clicked.connect(self._on_autonegotiate_clicked)
        lay_serial.addWidget(self.btn_autonegotiate, 1, 2)

        self.stack.addWidget(page_serial)
        self._grp_layout.addWidget(self.stack)

        # 4. Botonera de Acción
        self._btn_bar = QHBoxLayout()
        btn_bar = self._btn_bar
        btn_bar.addStretch()

        self.btn_toggle = QPushButton(" Conectar")
        self.btn_toggle.clicked.connect(self.toggle_connection_requested.emit)
        btn_bar.addWidget(self.btn_toggle)

        self.btn_test = QPushButton(" Probar Enlace")
        self.btn_test.clicked.connect(self._on_test_clicked)
        btn_bar.addWidget(self.btn_test)

        self.btn_reset = QPushButton(" Nuevo")
        self.btn_reset.clicked.connect(self._on_new_clicked)
        self.btn_new = self.btn_reset
        btn_bar.addWidget(self.btn_reset)

        self.btn_del = QPushButton(" Eliminar")
        self.btn_del.clicked.connect(self.delete_requested.emit)
        self.btn_del.setEnabled(False)
        self.btn_delete = self.btn_del
        btn_bar.addWidget(self.btn_del)

        self.btn_save = QPushButton(" Guardar Enlace")
        self.btn_save.clicked.connect(self._on_save_clicked)
        btn_bar.addWidget(self.btn_save)

        self._grp_layout.addLayout(btn_bar)
        self._layout.addWidget(self.grp_box)

    def apply_density(self, metrics: DensityMetrics) -> None:
        self._density = metrics
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(metrics.card_spacing)
        self._grp_layout.setContentsMargins(
            metrics.card_margin_h, metrics.card_margin_v,
            metrics.card_margin_h, metrics.card_margin_v,
        )
        self._grp_layout.setSpacing(metrics.card_spacing)
        self._header_bar.setSpacing(metrics.card_spacing)
        self._grid_top.setHorizontalSpacing(metrics.layout_spacing)
        self._grid_top.setVerticalSpacing(metrics.card_spacing)
        self._btn_bar.setSpacing(metrics.layout_spacing)
        self._apply_theme(self._tokens)

    # -------------------------------------------------------------------------
    # Métodos Públicos y Contratos de ConnectionsPanel
    # -------------------------------------------------------------------------
    def set_connection_data(self, conn_id_or_data: Any = None, conn_data: Optional[Dict[str, Any]] = None, is_running: bool = False, *args, **kwargs):
        """
        Puebla el formulario con la configuración de la conexión activa.
        Soporta signaturas:
          - set_connection_data(conn_id, conn_data, is_running)
          - set_connection_data(conn_data, is_running)
          - set_connection_data(conn_data)
        """
        target_id: Optional[int] = None
        target_data: Dict[str, Any] = {}

        if isinstance(conn_id_or_data, dict):
            target_data = conn_id_or_data
            target_id = target_data.get("id")
            if isinstance(conn_data, bool):
                is_running = conn_data
        elif isinstance(conn_id_or_data, (int, str)) and conn_data is not None:
            try:
                target_id = int(conn_id_or_data)
            except (ValueError, TypeError):
                target_id = None
            if isinstance(conn_data, dict):
                target_data = conn_data
            else:
                target_data = getattr(conn_data, "__dict__", {})
        elif conn_id_or_data is None and conn_data is None:
            self.clear_form()
            return

        self._editing_id = target_id
        name = str(target_data.get("name", "")).strip()
        self.txt_name.setText(name)

        ctype = str(target_data.get("type", target_data.get("protocol", "tcp_client"))).lower()
        if "serial" in ctype or "rs232" in ctype or "rs-232" in ctype:
            self.cbo_type.setCurrentIndex(3)
            port_val = (
                target_data.get("serial_port")
                or target_data.get("com_port")
                or self._non_numeric_port(target_data.get("port"))
                or "COM1"
            )
            self.cbo_serial_port.setCurrentText(str(port_val))
            self.cbo_serial_baud.setCurrentText(str(target_data.get("baudrate", "9600")))
            parity = str(target_data.get("parity", "N")).strip().upper()
            parity_labels = {"N": "None", "E": "Even", "O": "Odd", "M": "Mark", "S": "Space"}
            self.cbo_serial_parity.setCurrentText(parity_labels.get(parity, "None"))
            bytesize = self._as_int(target_data.get("bytesize"), 8)
            stopbits = self._as_int(target_data.get("stopbits"), 1)
            self.cbo_serial_data_bits.setCurrentText(str(bytesize if bytesize in (5, 6, 7, 8) else 8))
            self.cbo_serial_stop_bits.setCurrentText(str(stopbits if stopbits in (1, 2) else 1))
        elif "server" in ctype or "servidor" in ctype:
            self.cbo_type.setCurrentIndex(1)
            bind_host = target_data.get("bind_host") or target_data.get("host") or "0.0.0.0"
            self.txt_tcp_srv_host.setText(str(bind_host))
            self.spn_tcp_srv_port.setValue(self._as_int(target_data.get("port"), 5000))
        elif "udp" in ctype or "datagram" in ctype:
            self.cbo_type.setCurrentIndex(2)
            bind_host = target_data.get("bind_host") or target_data.get("host") or "0.0.0.0"
            self.txt_udp_host.setText(str(bind_host))
            self.spn_udp_port.setValue(self._as_int(target_data.get("port"), 5000))
        else:
            self.cbo_type.setCurrentIndex(0)
            self.txt_tcp_cli_host.setText(str(target_data.get("host", "127.0.0.1")))
            self.spn_tcp_cli_port.setValue(self._as_int(target_data.get("port"), 5000))

        self._update_capsule()
        self.btn_del.setEnabled(True)
        self.btn_save.setText(" Actualizar Enlace")
        self.update_connection_state(is_running)

    def set_connection(self, *args, **kwargs):
        self.set_connection_data(*args, **kwargs)

    def load_connection(self, data: Dict[str, Any]):
        self.set_connection_data(data)

    def get_data(self) -> Dict[str, Any]:
        """Extrae el diccionario normalizado con los valores del formulario."""
        idx = self.cbo_type.currentIndex()
        types = [
            TransportType.TCP_CLIENT.value,
            TransportType.TCP_SERVER.value,
            TransportType.UDP.value,
            TransportType.SERIAL.value,
        ]
        payload: Dict[str, Any] = {
            "name": self.txt_name.text().strip() or "Enlace WITS0",
            "type": types[idx],
            "protocol": types[idx],
        }
        if self._editing_id is not None:
            payload["id"] = self._editing_id

        if idx == 0:
            payload["host"] = self.txt_tcp_cli_host.text().strip()
            payload["port"] = self.spn_tcp_cli_port.value()
            payload["bind_host"] = "0.0.0.0"
        elif idx == 1:
            bind_host = self.txt_tcp_srv_host.text().strip() or "0.0.0.0"
            payload["bind_host"] = bind_host
            payload["host"] = bind_host
            payload["port"] = self.spn_tcp_srv_port.value()
        elif idx == 2:
            bind_host = self.txt_udp_host.text().strip() or "0.0.0.0"
            payload["bind_host"] = bind_host
            payload["host"] = bind_host
            payload["port"] = self.spn_udp_port.value()
        elif idx == 3:
            parity_labels = {"None": "N", "Even": "E", "Odd": "O", "Mark": "M", "Space": "S"}
            payload["port"] = 0
            payload["serial_port"] = self.cbo_serial_port.currentText().strip() or "COM1"
            payload["baudrate"] = int(self.cbo_serial_baud.currentText())
            payload["parity"] = parity_labels.get(
                self.cbo_serial_parity.currentText(), "N"
            )
            payload["bytesize"] = int(self.cbo_serial_data_bits.currentText())
            payload["stopbits"] = int(self.cbo_serial_stop_bits.currentText())

        return payload

    @staticmethod
    def _as_int(value: Any, default: int) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _non_numeric_port(value: Any) -> Optional[str]:
        """Devuelve el valor solo si representa un nombre de puerto (p. ej. COM3)."""
        if value is None:
            return None
        text = str(value).strip()
        if not text:
            return None
        try:
            int(text)
            return None
        except ValueError:
            return text

    def get_form_data(self) -> Dict[str, Any]:
        return self.get_data()

    def clear_form(self):
        """Limpia los campos del formulario y reinicia a modo creación."""
        self._editing_id = None
        self.txt_name.clear()
        self.cbo_type.setCurrentIndex(0)
        self.txt_tcp_cli_host.setText("127.0.0.1")
        self.spn_tcp_cli_port.setValue(5000)
        self.cbo_serial_data_bits.setCurrentText("8")
        self.cbo_serial_stop_bits.setCurrentText("1")
        self.btn_del.setEnabled(False)
        self.btn_save.setText(" Guardar Enlace")
        self._update_capsule()
        self.update_connection_state(False)

    def reset_form(self):
        self.clear_form()

    def update_connection_state(self, is_running: bool):
        """Actualiza el botón de conexión según el estado del enlace."""
        self._is_running = is_running
        tokens = self._tokens
        if is_running:
            self.btn_toggle.setText(" Desconectar")
            self.btn_toggle.setIcon(IconProvider.get_icon(AppIcon.TRANSMIT_STOP, color="#FFFFFF"))
            self.btn_toggle.setStyleSheet(f"""
                QPushButton {{
                    background-color: {tokens.semantic_error};
                    color: #FFFFFF;
                    font-weight: bold;
                    border-radius: 4px;
                    padding: 6px 14px;
                }}
                QPushButton:hover {{
                    background-color: #c93b3e;
                }}
            """)
        else:
            self.btn_toggle.setText(" Conectar")
            self.btn_toggle.setIcon(IconProvider.get_icon(AppIcon.TRANSMIT_START, color="#FFFFFF"))
            self.btn_toggle.setStyleSheet(f"""
                QPushButton {{
                    background-color: {tokens.semantic_success};
                    color: #FFFFFF;
                    font-weight: bold;
                    border-radius: 4px;
                    padding: 6px 14px;
                }}
                QPushButton:hover {{
                    background-color: #2e8b57;
                }}
            """)

    # -------------------------------------------------------------------------
    # Operaciones Internas y Slots
    # -------------------------------------------------------------------------
    def _on_name_text_changed(self):
        if self._editing_id is not None:
            self._update_capsule()

    def _update_capsule(self):
        tokens = self._tokens
        name = self.txt_name.text().strip()
        if self._editing_id is not None and name:
            self.lbl_editing_capsule.setText(f"EDITANDO: {name}")
            self.lbl_editing_capsule.setStyleSheet(f"""
                background-color: {tokens.bg_elevated};
                color: {tokens.border_focus};
                border: 1px solid {tokens.border_focus};
                font-size: {self._density.font_size_small}px;
                font-weight: bold;
                padding: {self._density.badge_padding_v + 2}px {self._density.badge_padding_h + 2}px;
                border-radius: 4px;
            """)
        else:
            self.lbl_editing_capsule.setText("NUEVA CONEXIÓN")
            self.lbl_editing_capsule.setStyleSheet(f"""
                background-color: {tokens.bg_elevated};
                color: {tokens.semantic_success};
                border: 1px solid {tokens.semantic_success};
                font-size: {self._density.font_size_small}px;
                font-weight: bold;
                padding: {self._density.badge_padding_v + 2}px {self._density.badge_padding_h + 2}px;
                border-radius: 4px;
            """)

    def _on_type_changed(self, idx: int):
        self.stack.setCurrentIndex(idx)

    def _on_new_clicked(self):
        self.clear_form()
        self.new_requested.emit()

    def _on_save_clicked(self):
        payload = self.get_data()
        self.save_requested.emit(payload)

    def _on_test_clicked(self):
        payload = self.get_data()
        self.test_requested.emit(payload)
        
    def _refresh_serial_ports(self):
        current = self.cbo_serial_port.currentText().strip()
        self.cbo_serial_port.clear()
        detected: List[str] = []
        try:
            import serial.tools.list_ports
            ports = serial.tools.list_ports.comports()
            for p in ports:
                detected.append(p.device)
        except Exception:
            pass

        if not detected:
            detected = ["COM1", "COM2", "COM3", "COM4", "/dev/ttyUSB0"]

        self.cbo_serial_port.addItems(detected)
        if current in detected:
            self.cbo_serial_port.setCurrentText(current)

    def _on_autonegotiate_clicked(self):
        if (
            self.license_service is not None
            and not self.license_service.is_module_active(SystemModule.SERIAL.value)
        ):
            QMessageBox.warning(
                self,
                "Módulo Serial no licenciado",
                "La autonegociación RS-232/USB requiere el módulo 'serial' activo "
                "en su licencia.",
            )
            return

        port = self.cbo_serial_port.currentText().strip()
        if not port:
            QMessageBox.warning(self, "Aviso", "Seleccione un puerto COM para autonegociar.")
            return

        # Intentar barrido de baudrates estándar
        baudrates = [9600, 19200, 38400, 57600, 115200]
        parity_labels = {"None": "N", "Even": "E", "Odd": "O", "Mark": "M", "Space": "S"}
        parity = parity_labels.get(self.cbo_serial_parity.currentText(), "N")
        bytesize = int(self.cbo_serial_data_bits.currentText())
        stopbits = int(self.cbo_serial_stop_bits.currentText())
        try:
            import serial
            found_baud = None
            for b in baudrates:
                try:
                    with serial.Serial(
                        port,
                        baudrate=b,
                        parity=parity,
                        bytesize=bytesize,
                        stopbits=stopbits,
                        timeout=0.15,
                    ) as s:
                        chunk = s.read(128)
                        if b"&&" in chunk or b"!!" in chunk or any(b.isalnum() for b in chunk):
                            found_baud = b
                            break
                except Exception:
                    continue

            if found_baud:
                self.cbo_serial_baud.setCurrentText(str(found_baud))
                QMessageBox.information(
                    self, "Autonegociación Exitosa",
                    f"Se detectó actividad en el puerto {port} a {found_baud} baudios."
                )
            else:
                QMessageBox.information(
                    self, "Autonegociación",
                    f"No se detectó flujo WITS0 activo en {port}. Se conservará el baudrate predeterminado (9600)."
                )
        except ImportError:
            QMessageBox.warning(
                self, "Módulo no disponible",
                "El paquete pyserial no está instalado en este entorno de Python."
            )

    def _apply_theme(self, tokens: ThemeTokens):
        self._tokens = tokens
        self.grp_box.setStyleSheet(f"""
            QGroupBox {{
                background-color: {tokens.bg_surface};
                border: 1px solid {tokens.border_default};
                border-radius: 6px;
                margin-top: 10px;
                font-weight: bold;
                color: {tokens.text_primary};
            }}
            QGroupBox::title {{
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 4px;
            }}
        """)
        self._update_capsule()

        self.btn_detect_ports.setIcon(IconProvider.get_icon(AppIcon.ACTION_REFRESH, color=tokens.text_secondary))
        self.btn_autonegotiate.setIcon(IconProvider.get_icon(AppIcon.ACTION_WIZARD, color=tokens.border_focus))

        self.btn_test.setIcon(IconProvider.get_icon(AppIcon.SERVER_ACTIVE, color=tokens.text_secondary))
        self.btn_reset.setIcon(IconProvider.get_icon(AppIcon.ACTION_ADD, color=tokens.text_secondary))

        self.btn_del.setIcon(IconProvider.get_icon(AppIcon.ACTION_DELETE, color=tokens.semantic_error))
        self.btn_del.setStyleSheet(f"""
            QPushButton {{
                color: {tokens.semantic_error};
                border: 1px solid {tokens.border_default};
                border-radius: 4px;
                padding: {self._density.button_padding_v + 1}px {self._density.button_padding_h}px;
                font-weight: 600;
            }}
            QPushButton:hover:enabled {{
                background-color: {tokens.semantic_error};
                color: {tokens.text_on_accent};
            }}
        """)

        self.btn_save.setIcon(IconProvider.get_icon(AppIcon.ACTION_SAVE, color=tokens.text_on_accent))
        self.btn_save.setStyleSheet(f"""
            QPushButton {{
                background-color: {tokens.accent_primary};
                color: #FFFFFF;
                font-weight: bold;
                border-radius: 4px;
                padding: 6px 14px;
            }}
            QPushButton:hover {{
                background-color: {tokens.accent_hover};
            }}
        """)
        self.update_connection_state(self._is_running)