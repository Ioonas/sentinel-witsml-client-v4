"""
features/witsml_transmission/presentation/views/witsml_audit_view.py
Visor de transacciones y auditoría SOAP WITSML con Industrial Slate y QtAwesome.
Totalmente compatible con SqliteWitsmlRepository (get_last_events / get_last_audit_events).
"""
import csv
from typing import Optional, Any, List, Dict
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QTableWidget, QTableWidgetItem,
    QHeaderView, QPushButton, QTextEdit, QFileDialog, QMessageBox
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor

from ui.styles.icons import AppIcon
from ui.styles.icon_provider import IconProvider
from ui.styles.theme_manager import ThemeManager
from ui.styles.tokens import ThemeTokens
from shared.presentation.dialogs.base_dialog import BaseIndustrialDialog
from shared.licensing.domain.models import SystemModule


class AuditDetailDialog(BaseIndustrialDialog):
    """Diálogo modal para inspeccionar el sobre XML de una petición SOAP."""

    def __init__(self, xml_payload: str, parent: Optional[QWidget] = None):
        super().__init__(
            title="Detalle de Transacción SOAP",
            icon_ref=AppIcon.EVENT_CONSOLE,
            subtitle="Inspección detallada del sobre XMLin / SOAP despachado al servidor.",
            parent=parent
        )
        self.resize(700, 480)
        self.txt_xml = QTextEdit()
        self.txt_xml.setReadOnly(True)
        self.txt_xml.setPlainText(xml_payload)
        tokens = self.theme_manager.tokens
        self.txt_xml.setStyleSheet(f"""
            font-family: 'Consolas', 'Courier New', monospace;
            font-size: 11px;
            background-color: {tokens.bg_canvas};
            color: {tokens.text_primary};
            border: 1px solid {tokens.border_default};
        """)
        self.content_layout.addWidget(self.txt_xml)


class WitsmlAuditTab(QWidget):
    """Pestaña de tabla de auditoría con historial de transacciones SOAP."""

    def __init__(
        self,
        server_key: str,
        audit_repo=None,
        parent: Optional[QWidget] = None,
        license_service=None,
    ):
        super().__init__(parent)
        self.server_key = str(server_key or "primary")
        self.audit_repo = audit_repo
        self.license_service = license_service

        self.theme_manager = ThemeManager()
        self._tokens: ThemeTokens = self.theme_manager.tokens

        self._setup_ui()
        self._apply_theme(self._tokens)
        self.theme_manager.theme_changed.connect(self._apply_theme)

    def _setup_ui(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(6)

        # 1. Tabla de Auditoría
        self.tbl_audit = QTableWidget(0, 5)
        self.tbl_audit.setHorizontalHeaderLabels([
            "Fecha / Hora", "Acción", "Resultado", "Latencia", "Detalle"
        ])
        self.tbl_audit.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.tbl_audit.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.tbl_audit.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.tbl_audit.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.tbl_audit.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        self.tbl_audit.verticalHeader().setVisible(False)
        self.tbl_audit.setSelectionBehavior(QTableWidget.SelectRows)
        lay.addWidget(self.tbl_audit, 1)

        # 2. Barra Inferior de Acciones
        bar = QHBoxLayout()
        self.btn_refresh = QPushButton(" Actualizar Historial")
        self.btn_refresh.clicked.connect(self.reload_audit)
        bar.addWidget(self.btn_refresh)

        self.btn_clear = QPushButton(" Limpiar Auditoría")
        self.btn_clear.clicked.connect(self.clear_audit)
        bar.addWidget(self.btn_clear)

        self.btn_export = QPushButton(" Exportar CSV")
        self.btn_export.setToolTip("Exportación de auditoría SOAP (módulo 'reporting')")
        self.btn_export.clicked.connect(self.export_audit_csv)
        bar.addWidget(self.btn_export)

        bar.addStretch()
        lay.addLayout(bar)

    def reload_audit(self):
        """Recupera los últimos eventos de auditoría desde el repositorio configurado."""
        if not self.audit_repo:
            return

        # Detección polimórfica del método en el repositorio
        fetch_func = getattr(self.audit_repo, "get_last_events", None) or \
                     getattr(self.audit_repo, "get_last_audit_events", None) or \
                     getattr(self.audit_repo, "get_events", None)

        if not fetch_func:
            return

        try:
            records = fetch_func(self.server_key, limit=50)
        except TypeError:
            try:
                records = fetch_func(self.server_key)
            except Exception:
                records = []
        except Exception:
            records = []

        if not records:
            self.tbl_audit.setRowCount(0)
            return

        self.tbl_audit.setRowCount(len(records))

        for row, rec in enumerate(records):
            # Extracción normalizada de campos (soporta diccionarios u objetos)
            if isinstance(rec, dict):
                ts = str(
                    rec.get("timestamp_utc", rec.get("timestamp", rec.get("created_at", "")))
                )
                action = str(
                    rec.get("operation", rec.get("action", rec.get("event_type", "WMLS_AddToStore")))
                )
                if "result_code" in rec:
                    code = rec.get("result_code")
                    try:
                        status = "SUCCESS" if int(code) > 0 else f"ERROR {code}"
                    except (TypeError, ValueError):
                        status = str(code).upper()
                else:
                    status = str(rec.get("status", "SUCCESS")).upper()
                latency_val = rec.get("latency_ms", rec.get("latency", 0))
                xml_text = str(
                    rec.get(
                        "request_xml",
                        rec.get("xml_in", rec.get("request_soap", rec.get("payload", ""))),
                    )
                )
            else:
                ts = str(
                    getattr(rec, "timestamp_utc", getattr(rec, "timestamp", getattr(rec, "created_at", "")))
                )
                action = str(
                    getattr(rec, "operation", getattr(rec, "action", getattr(rec, "event_type", "WMLS_AddToStore")))
                )
                if hasattr(rec, "result_code"):
                    code = getattr(rec, "result_code")
                    try:
                        status = "SUCCESS" if int(code) > 0 else f"ERROR {code}"
                    except (TypeError, ValueError):
                        status = str(code).upper()
                else:
                    status = str(getattr(rec, "status", "SUCCESS")).upper()
                latency_val = getattr(rec, "latency_ms", getattr(rec, "latency", 0))
                xml_text = str(
                    getattr(
                        rec,
                        "request_xml",
                        getattr(rec, "xml_in", getattr(rec, "request_soap", getattr(rec, "payload", ""))),
                    )
                )

            try:
                latency_str = f"{float(latency_val):.1f} ms"
            except (ValueError, TypeError):
                latency_str = "-- ms"

            it_ts = QTableWidgetItem(ts)
            it_ts.setTextAlignment(Qt.AlignCenter)
            self.tbl_audit.setItem(row, 0, it_ts)

            it_act = QTableWidgetItem(action)
            it_act.setTextAlignment(Qt.AlignCenter)
            self.tbl_audit.setItem(row, 1, it_act)

            it_status = QTableWidgetItem(status)
            it_status.setTextAlignment(Qt.AlignCenter)
            if "OK" in status or "SUCCESS" in status:
                it_status.setForeground(QBrush(QColor(self._tokens.semantic_success)))
            else:
                it_status.setForeground(QBrush(QColor(self._tokens.semantic_error)))
            self.tbl_audit.setItem(row, 2, it_status)

            it_lat = QTableWidgetItem(latency_str)
            it_lat.setTextAlignment(Qt.AlignCenter)
            self.tbl_audit.setItem(row, 3, it_lat)

            btn_view = QPushButton(" Ver Detalle SOAP")
            btn_view.setIcon(IconProvider.get_icon(AppIcon.EVENT_CONSOLE, color=self._tokens.border_focus))
            btn_view.setProperty("xml_payload", xml_text)
            btn_view.clicked.connect(lambda _, x=xml_text: self._show_detail(x))
            self.tbl_audit.setCellWidget(row, 4, btn_view)

    def _reporting_allowed(self) -> bool:
        if self.license_service is None:
            return True
        return self.license_service.is_module_active(SystemModule.REPORTING.value)

    def export_audit_csv(self):
        """Exporta el historial visible; capacidad premium 'reporting'."""
        if not self._reporting_allowed():
            QMessageBox.warning(
                self,
                "Módulo Reporting no licenciado",
                "La exportación de auditoría SOAP requiere el módulo "
                "'reporting' activo en su licencia.",
            )
            return

        if self.tbl_audit.rowCount() == 0:
            QMessageBox.information(
                self,
                "Sin datos",
                "No hay eventos de auditoría para exportar.",
            )
            return

        path, _ = QFileDialog.getSaveFileName(
            self,
            "Exportar Auditoría SOAP",
            f"auditoria_{self.server_key}.csv",
            "CSV (*.csv)",
        )
        if not path:
            return

        headers = ["Fecha / Hora", "Acción", "Resultado", "Latencia", "Detalle SOAP"]
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as handle:
                writer = csv.writer(handle)
                writer.writerow(headers)
                for row in range(self.tbl_audit.rowCount()):
                    values = []
                    for column in range(4):
                        item = self.tbl_audit.item(row, column)
                        values.append(item.text() if item else "")
                    detail_widget = self.tbl_audit.cellWidget(row, 4)
                    values.append(
                        str(detail_widget.property("xml_payload") or "")
                        if detail_widget is not None
                        else ""
                    )
                    writer.writerow(values)
        except OSError as exc:
            QMessageBox.critical(
                self,
                "Error de exportación",
                f"No se pudo escribir el archivo CSV:\n{exc}",
            )
            return

        QMessageBox.information(
            self,
            "Exportación completada",
            f"Se exportaron {self.tbl_audit.rowCount()} eventos de auditoría.",
        )

    def clear_audit(self):
        """Limpia el registro histórico de eventos en el repositorio."""
        if not self.audit_repo:
            return

        clear_func = getattr(self.audit_repo, "clear_events", None) or \
                     getattr(self.audit_repo, "clear_audit_events", None)

        if clear_func:
            try:
                clear_func(self.server_key)
            except TypeError:
                clear_func()
            except Exception:
                pass

        self.reload_audit()

    def _show_detail(self, xml_payload: str):
        dlg = AuditDetailDialog(xml_payload, self)
        dlg.exec()

    def _apply_theme(self, tokens: ThemeTokens):
        self._tokens = tokens
        self.btn_refresh.setIcon(IconProvider.get_icon(AppIcon.ACTION_REFRESH, color=tokens.border_focus))
        self.btn_clear.setIcon(IconProvider.get_icon(AppIcon.ACTION_DELETE, color=tokens.semantic_error))
        self.btn_export.setIcon(IconProvider.get_icon(AppIcon.ACTION_EXPORT, color=tokens.border_focus))
        self.reload_audit()