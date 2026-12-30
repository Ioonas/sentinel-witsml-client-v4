"""
features/witsml_transmission/presentation/views/trajectory_panel_widget.py
Vista de importación, consulta, validación y envío del objeto WITSML trajectory.
"""
from __future__ import annotations

import html
from typing import Callable, Dict, Optional, Tuple

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QFileDialog, QGridLayout, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget
)

from features.witsml_transmission.application.trajectory_service import (
    TrajectoryService,
)
from features.witsml_transmission.domain.models import (
    ServerTargetConfig, TrajectoryDataBatch, TrajectoryImportResult
)
from shared.presentation.dialogs.context_help_dialog import (
    ContextHelpDialog, HelpSection
)
from shared.presentation.widgets.context_help_button import ContextHelpButton
from shared.presentation.widgets.hmi_status_badge import BadgeSeverity, HmiStatusBadge
from ui.styles.density import DensityManager, DensityMetrics
from shared.presentation.widgets.industrial_card import IndustrialCard
from ui.styles.icon_provider import IconProvider
from ui.styles.icons import AppIcon
from ui.styles.theme_manager import ThemeManager
from ui.styles.tokens import ThemeTokens


class _TrajectoryWorker(QThread):
    """Worker local que conserva el mensaje de error además del resultado."""

    finished_signal = Signal(bool, str, object)

    def __init__(self, function: Callable, *args, parent=None):
        super().__init__(parent)
        self.function = function
        self.args = args

    def run(self) -> None:
        try:
            result = self.function(*self.args)
            if isinstance(result, tuple):
                if len(result) >= 3:
                    self.finished_signal.emit(
                        bool(result[0]), str(result[1] or ""), result[2]
                    )
                elif len(result) == 2:
                    self.finished_signal.emit(
                        bool(result[0]), str(result[1] or ""), result[1]
                    )
                elif len(result) == 1:
                    self.finished_signal.emit(True, "", result[0])
                else:
                    self.finished_signal.emit(True, "", None)
            else:
                self.finished_signal.emit(True, "", result)
        except Exception as exc:
            self.finished_signal.emit(False, str(exc), None)


class TrajectoryPanelWidget(QWidget):
    """Pestaña dedicada a trayectorias, independiente de las tarjetas de servidor."""

    def __init__(
        self,
        trajectory_service: Optional[TrajectoryService] = None,
        targets_provider: Optional[Callable[[], list]] = None,
        license_service=None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.trajectory_service = trajectory_service
        self.targets_provider = targets_provider
        self.license_service = license_service
        self._theme_manager = ThemeManager()
        self._density_manager = DensityManager()
        self._tokens: ThemeTokens = self._theme_manager.tokens
        self._density: DensityMetrics = self._density_manager.metrics
        self._result: Optional[TrajectoryImportResult] = None
        self._targets: Dict[str, ServerTargetConfig] = {}
        self._field_labels: list[QLabel] = []
        self._workers: Dict[str, Tuple[_TrajectoryWorker, Callable]] = {}
        self._busy = False
        self._module_available = False

        self._setup_ui()
        self._apply_theme(self._tokens)
        self._theme_manager.theme_changed.connect(self._apply_theme)
        self._density_manager.density_changed.connect(self.apply_density)
        self.refresh_targets()
        self.refresh_license_state()

    # -------------------------------------------------------------------------
    # Interfaz
    # -------------------------------------------------------------------------
    def _setup_ui(self) -> None:
        self._root_layout = QVBoxLayout(self)
        self._root_layout.setContentsMargins(10, 8, 10, 8)
        self._root_layout.setSpacing(8)

        self._header_layout = QHBoxLayout()
        self._header_layout.setContentsMargins(0, 0, 0, 0)
        self._header_layout.setSpacing(8)

        title_layout = QVBoxLayout()
        title_layout.setContentsMargins(0, 0, 0, 0)
        title_layout.setSpacing(1)
        self.lbl_title = QLabel("Trayectoria WITSML")
        title_layout.addWidget(self.lbl_title)
        self.lbl_subtitle = QLabel(
            "Importe estaciones desde Excel o XML, valide el survey y actualice "
            "el objeto trajectory en el servidor seleccionado."
        )
        title_layout.addWidget(self.lbl_subtitle)
        self._header_layout.addLayout(title_layout, 1)

        self.badge_status = HmiStatusBadge(
            text="LISTO PARA IMPORTAR",
            severity=BadgeSeverity.INFO,
            icon_ref=AppIcon.INFO,
        )
        self._header_layout.addWidget(self.badge_status)

        self.btn_help = ContextHelpButton("Mostrar ayuda sobre trayectorias WITSML")
        self.btn_help.clicked.connect(self.show_context_help)
        self._header_layout.addWidget(self.btn_help)
        self._root_layout.addLayout(self._header_layout)

        self.context_card = IndustrialCard(
            "Destino y contexto", AppIcon.NAV_WITSML
        )
        self.btn_refresh_targets = QPushButton(" Actualizar")
        self.btn_refresh_targets.clicked.connect(self.refresh_targets)
        self.context_card.add_header_widget(self.btn_refresh_targets)

        self._context_grid = QGridLayout()
        context_grid = self._context_grid
        context_grid.setContentsMargins(0, 0, 0, 0)
        context_grid.setHorizontalSpacing(10)
        context_grid.setVerticalSpacing(6)
        context_grid.setColumnStretch(1, 1)
        context_grid.setColumnStretch(3, 1)

        context_grid.addWidget(self._field_label("Servidor destino:"), 0, 0)
        self.cbo_target = QComboBox()
        self.cbo_target.currentIndexChanged.connect(self._on_target_changed)
        context_grid.addWidget(self.cbo_target, 0, 1, 1, 3)

        context_grid.addWidget(self._field_label("Pozo (UID):"), 1, 0)
        self.txt_uid_well = QLineEdit()
        self.txt_uid_well.setPlaceholderText("UID del pozo en el servidor")
        context_grid.addWidget(self.txt_uid_well, 1, 1)

        context_grid.addWidget(self._field_label("Rama (UID):"), 1, 2)
        self.txt_uid_wellbore = QLineEdit()
        self.txt_uid_wellbore.setPlaceholderText("UID de la rama en el servidor")
        context_grid.addWidget(self.txt_uid_wellbore, 1, 3)

        context_grid.addWidget(self._field_label("Trayectoria (UID):"), 2, 0)
        self.txt_uid_trajectory = QLineEdit()
        self.txt_uid_trajectory.setPlaceholderText("UID del objeto trajectory")
        context_grid.addWidget(self.txt_uid_trajectory, 2, 1)

        context_grid.addWidget(self._field_label("Nombre trayectoria:"), 2, 2)
        self.txt_name_trajectory = QLineEdit()
        self.txt_name_trajectory.setPlaceholderText("Nombre visible del objeto")
        context_grid.addWidget(self.txt_name_trajectory, 2, 3)

        context_grid.addWidget(self._field_label("Existentes en servidor:"), 3, 0)
        remote_row = QHBoxLayout()
        remote_row.setContentsMargins(0, 0, 0, 0)
        remote_row.setSpacing(6)
        self.cbo_remote = QComboBox()
        self.cbo_remote.setEnabled(False)
        remote_row.addWidget(self.cbo_remote, 1)
        self.btn_query_remote = QPushButton(" Consultar")
        self.btn_query_remote.clicked.connect(self.query_remote)
        remote_row.addWidget(self.btn_query_remote)
        self.btn_load_remote = QPushButton(" Cargar")
        self.btn_load_remote.clicked.connect(self.load_remote)
        remote_row.addWidget(self.btn_load_remote)
        context_grid.addLayout(remote_row, 3, 1, 1, 3)

        self.context_card.add_layout(context_grid)
        self._root_layout.addWidget(self.context_card)

        self.source_card = IndustrialCard(
            "Origen de datos", AppIcon.TABLE
        )
        self.btn_import_excel = QPushButton(" Importar Excel...")
        self.btn_import_excel.clicked.connect(self.import_excel)
        self.source_card.add_header_widget(self.btn_import_excel)
        self.btn_import_xml = QPushButton(" Importar XML...")
        self.btn_import_xml.clicked.connect(self.import_xml)
        self.source_card.add_header_widget(self.btn_import_xml)
        self.btn_clear = QPushButton(" Limpiar")
        self.btn_clear.clicked.connect(self.clear_loaded)
        self.source_card.add_header_widget(self.btn_clear)

        self.lbl_source = QLabel("Sin archivo importado.")
        self.lbl_source.setWordWrap(True)
        self.source_card.add_widget(self.lbl_source)
        self.lbl_units = QLabel("")
        self.lbl_units.setWordWrap(True)
        self.source_card.add_widget(self.lbl_units)
        self.lbl_warnings = QLabel("")
        self.lbl_warnings.setWordWrap(True)
        self.lbl_warnings.setVisible(False)
        self.source_card.add_widget(self.lbl_warnings)
        self._root_layout.addWidget(self.source_card)

        self.table_card = IndustrialCard(
            "Estaciones normalizadas", AppIcon.TABLE
        )
        self.table = QTableWidget(0, 9)
        self.table.setHorizontalHeaderLabels([
            "UID", "MD (m)", "TVD (m)", "Inc (°)", "Azi (°)",
            "N/S (m)", "E/W (m)", "VSEC (m)", "DLS (°/30m)",
        ])
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSortingEnabled(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setMinimumHeight(self._density.table_min_height)
        self.table.verticalHeader().setDefaultSectionSize(self._density.table_row_height)
        self.table_card.add_widget(self.table, 1)
        self._root_layout.addWidget(self.table_card, 1)

        self._footer_layout = QHBoxLayout()
        self._footer_layout.setContentsMargins(0, 0, 0, 0)
        self._footer_layout.setSpacing(8)
        self.lbl_detail = QLabel(
            "Seleccione un servidor, importe una trayectoria y valide antes de enviar."
        )
        self.lbl_detail.setWordWrap(True)
        self.lbl_detail.setTextFormat(Qt.PlainText)
        self._footer_layout.addWidget(self.lbl_detail, 1)

        self.btn_validate = QPushButton(" Validar")
        self.btn_validate.clicked.connect(self.validate_current)
        self._footer_layout.addWidget(self.btn_validate)

        self.btn_send = QPushButton(" Enviar trayectoria")
        self.btn_send.setProperty("variant", "primary")
        self.btn_send.clicked.connect(self.send_current)
        self._footer_layout.addWidget(self.btn_send)
        self._root_layout.addLayout(self._footer_layout)

    def apply_density(self, metrics: DensityMetrics) -> None:
        self._density = metrics
        self._root_layout.setContentsMargins(
            metrics.layout_margin, metrics.layout_margin,
            metrics.layout_margin, metrics.layout_margin,
        )
        self._root_layout.setSpacing(metrics.layout_spacing)
        self._header_layout.setSpacing(metrics.layout_spacing)
        self._footer_layout.setSpacing(metrics.layout_spacing)
        self._context_grid.setHorizontalSpacing(metrics.layout_spacing)
        self._context_grid.setVerticalSpacing(metrics.card_spacing)
        self.table.setMinimumHeight(metrics.table_min_height)
        self.table.verticalHeader().setDefaultSectionSize(metrics.table_row_height)
        for card in (self.context_card, self.source_card, self.table_card):
            apply_density = getattr(card, "apply_density", None)
            if callable(apply_density):
                apply_density(metrics)
        self._apply_theme(self._tokens)

    def _field_label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setWordWrap(True)
        self._field_labels.append(label)
        return label

    # -------------------------------------------------------------------------
    # Destinos y contexto
    # -------------------------------------------------------------------------
    def refresh_targets(self) -> None:
        current_key = self.cbo_target.currentData()
        previous_targets = dict(self._targets)
        targets = []
        if self.targets_provider is not None:
            try:
                targets = list(self.targets_provider() or [])
            except Exception:
                targets = []

        self._targets = {
            target.key: target for target in targets
            if isinstance(target, ServerTargetConfig)
        }

        self.cbo_target.blockSignals(True)
        self.cbo_target.clear()
        if self._targets:
            for target in self._targets.values():
                label = target.display_name or target.key
                if target.url:
                    label = f"{label} · {target.url}"
                self.cbo_target.addItem(label, target.key)
            index = self.cbo_target.findData(current_key) if current_key else 0
            self.cbo_target.setCurrentIndex(max(0, index))
        else:
            self.cbo_target.addItem("Sin servidores habilitados", None)
        self.cbo_target.blockSignals(False)

        selected_key = self.cbo_target.currentData()
        self._sync_context_from_target(
            reset=bool(current_key and selected_key != current_key)
        )
        if previous_targets != self._targets:
            self.cbo_remote.clear()
            self.btn_load_remote.setEnabled(False)
        self._update_action_state()

    def _current_target(self) -> Optional[ServerTargetConfig]:
        key = self.cbo_target.currentData()
        if not key:
            return None
        return self._targets.get(str(key))

    def _on_target_changed(self, _index: int) -> None:
        self._sync_context_from_target(reset=True)
        self.cbo_remote.clear()
        self.btn_load_remote.setEnabled(False)
        self._update_action_state()

    def _sync_context_from_target(self, reset: bool = False) -> None:
        target = self._current_target()
        if target is None:
            if reset:
                self.txt_uid_well.clear()
                self.txt_uid_wellbore.clear()
                self.txt_uid_trajectory.clear()
                self.txt_name_trajectory.clear()
            return
        batch = self._result.batch if self._result is not None else None
        values = (
            (self.txt_uid_well, target.uid_well, batch.uid_well if batch else ""),
            (
                self.txt_uid_wellbore,
                target.uid_wellbore,
                batch.uid_wellbore if batch else "",
            ),
            (
                self.txt_uid_trajectory,
                target.uid_trajectory,
                batch.uid_trajectory if batch else "",
            ),
            (
                self.txt_name_trajectory,
                target.name_trajectory,
                batch.name_trajectory if batch else "",
            ),
        )
        for field, target_value, batch_value in values:
            if reset:
                field.setText(target_value or batch_value)
            elif target_value and not field.text().strip():
                field.setText(target_value)
        if self._result is not None:
            self._sync_context_from_result(self._result)

    def _sync_context_from_result(self, result: TrajectoryImportResult) -> None:
        batch = result.batch
        if not self.txt_uid_well.text().strip():
            self.txt_uid_well.setText(batch.uid_well)
        if not self.txt_uid_wellbore.text().strip():
            self.txt_uid_wellbore.setText(batch.uid_wellbore)
        if not self.txt_uid_trajectory.text().strip():
            self.txt_uid_trajectory.setText(batch.uid_trajectory)
        if not self.txt_name_trajectory.text().strip():
            self.txt_name_trajectory.setText(batch.name_trajectory)

    # -------------------------------------------------------------------------
    # Importación
    # -------------------------------------------------------------------------
    def import_excel(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Importar trayectoria desde Excel",
            "",
            "Planillas Excel (*.xlsx *.xlsm);;Todos los archivos (*)",
        )
        if path:
            self._import_path(path)

    def import_xml(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Importar trayectoria WITSML XML",
            "",
            "XML WITSML (*.xml);;Todos los archivos (*)",
        )
        if path:
            self._import_path(path)

    def _import_path(self, path: str) -> None:
        if not self._module_available or self.trajectory_service is None:
            self._set_status(
                "MÓDULO TRAYECTORIA NO DISPONIBLE",
                BadgeSeverity.WARNING,
                "Active el módulo 'trajectory' en su licencia para importar.",
            )
            return

        try:
            ok, message, result = self.trajectory_service.import_file(path)
        except Exception as exc:
            ok, message, result = False, f"Error al importar la trayectoria: {exc}", None
        if not ok or result is None:
            self._set_status("ERROR DE IMPORTACIÓN", BadgeSeverity.ERROR, message)
            self.lbl_detail.setText(message)
            return
        self._set_result(result)
        self._set_status("TRAYECTORIA CARGADA", BadgeSeverity.SUCCESS, message)
        self.lbl_detail.setText(message)

    def _set_result(self, result: TrajectoryImportResult) -> None:
        self._result = result
        batch = result.batch
        self.lbl_source.setText(
            f"<b>{html.escape(result.source_format, quote=False)}</b> — "
            f"{html.escape(result.source_path, quote=False)}"
        )
        self.lbl_units.setText(
            "Unidades de origen: "
            f"{result.source_units or 'no declaradas'}. "
            "Normalizadas a m, dega y dega/30m."
        )
        if result.warnings:
            self.lbl_warnings.setText(
                "Advertencias:<br>" + "<br>".join(
                    f"• {html.escape(warning, quote=False)}"
                    for warning in result.warnings
                )
            )
            self.lbl_warnings.setVisible(True)
        else:
            self.lbl_warnings.clear()
            self.lbl_warnings.setVisible(False)

        self._populate_table(batch)
        self._sync_context_from_result(result)
        self._update_action_state()

    def _populate_table(self, batch: TrajectoryDataBatch) -> None:
        self.table.setRowCount(len(batch.stations))
        for row, station in enumerate(batch.stations):
            values = [
                station.uid,
                f"{station.md:.2f}",
                f"{station.tvd:.2f}",
                f"{station.incl:.2f}",
                f"{station.azi:.2f}",
                f"{station.disp_ns:.2f}",
                f"{station.disp_ew:.2f}",
                f"{station.vert_sect:.2f}",
                f"{station.dls:.2f}",
            ]
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column == 0:
                    item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                else:
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.table.setItem(row, column, item)
        self.table.scrollToTop()

    def clear_loaded(self) -> None:
        self._result = None
        self.table.setRowCount(0)
        self.lbl_source.setText("Sin archivo importado.")
        self.lbl_units.clear()
        self.lbl_warnings.clear()
        self.lbl_warnings.setVisible(False)
        self.cbo_remote.clear()
        self.btn_load_remote.setEnabled(False)
        self.lbl_detail.setText(
            "Seleccione un servidor, importe una trayectoria y valide antes de enviar."
        )
        if self._module_available:
            self._set_status("LISTO PARA IMPORTAR", BadgeSeverity.INFO, "")
        self._update_action_state()

    # -------------------------------------------------------------------------
    # Validación y envío
    # -------------------------------------------------------------------------
    def _build_batch(self) -> Optional[TrajectoryDataBatch]:
        if self._result is None or self.trajectory_service is None:
            return None
        target = self._current_target()
        if target is None:
            return None
        return self.trajectory_service.prepare_batch(
            self._result.batch,
            target,
            uid_well=self.txt_uid_well.text().strip(),
            uid_wellbore=self.txt_uid_wellbore.text().strip(),
            uid_trajectory=self.txt_uid_trajectory.text().strip(),
            name_trajectory=self.txt_name_trajectory.text().strip(),
        )

    def validate_current(self) -> None:
        if self._result is None:
            self._set_status(
                "SIN TRAYECTORIA",
                BadgeSeverity.WARNING,
                "Importe una trayectoria antes de validar.",
            )
            return
        batch = self._build_batch()
        if batch is None or self.trajectory_service is None:
            self._set_status(
                "SIN DESTINO",
                BadgeSeverity.WARNING,
                "Seleccione un servidor destino habilitado.",
            )
            return
        ok, errors = self.trajectory_service.validate_for_send(batch)
        if ok:
            self._set_status(
                "VALIDACIÓN CORRECTA",
                BadgeSeverity.SUCCESS,
                f"{len(batch.stations)} estaciones listas para envío.",
            )
            self.lbl_detail.setText(
                f"Validación correcta: {len(batch.stations)} estaciones, "
                f"MD {batch.md_mn:.2f}–{batch.md_mx:.2f} m."
            )
        else:
            detail = "\n".join(f"• {error}" for error in errors)
            self._set_status(
                "VALIDACIÓN CON ERRORES",
                BadgeSeverity.ERROR,
                detail,
            )
            self.lbl_detail.setText(detail)
            QMessageBox.warning(
                self,
                "Trayectoria incompleta",
                "Corrija los siguientes puntos antes de enviar:\n\n" + detail,
            )

    def send_current(self) -> None:
        if not self._module_available or self.trajectory_service is None:
            self._set_status(
                "MÓDULO TRAYECTORIA NO DISPONIBLE",
                BadgeSeverity.WARNING,
                "Active el módulo 'trajectory' en su licencia.",
            )
            return
        target = self._current_target()
        if target is None:
            self._set_status(
                "SIN DESTINO",
                BadgeSeverity.WARNING,
                "Seleccione un servidor destino habilitado.",
            )
            return
        batch = self._build_batch()
        if batch is None:
            self._set_status(
                "SIN TRAYECTORIA",
                BadgeSeverity.WARNING,
                "Importe una trayectoria antes de enviar.",
            )
            return
        ok, errors = self.trajectory_service.validate_for_send(batch)
        if not ok:
            detail = "\n".join(f"• {error}" for error in errors)
            self._set_status("VALIDACIÓN CON ERRORES", BadgeSeverity.ERROR, detail)
            QMessageBox.warning(
                self,
                "Trayectoria incompleta",
                "Corrija los siguientes puntos antes de enviar:\n\n" + detail,
            )
            return

        answer = QMessageBox.question(
            self,
            "Confirmar envío de trayectoria",
            "Se creará o actualizará el objeto trajectory con los siguientes datos:\n\n"
            f"Servidor: {target.display_name or target.key}\n"
            f"Pozo: {batch.uid_well}\n"
            f"Rama: {batch.uid_wellbore}\n"
            f"Trayectoria: {batch.uid_trajectory}\n"
            f"Estaciones: {len(batch.stations)}\n"
            f"MD: {batch.md_mn:.2f}–{batch.md_mx:.2f} m\n\n"
            "¿Desea continuar?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return

        self._set_busy(True)
        self._set_status(
            "ENVIANDO TRAYECTORIA...",
            BadgeSeverity.PENDING,
            "Esperando respuesta del servidor WITSML.",
        )
        self._start_worker(
            "send",
            self.trajectory_service.send,
            target,
            batch,
            on_done=self._on_send_done,
        )

    def _on_send_done(self, ok: bool, message: str, data) -> None:
        self._set_busy(False)
        if ok:
            latency = getattr(data, "latency_ms", 0.0)
            self._set_status(
                "TRAYECTORIA ENVIADA",
                BadgeSeverity.SUCCESS,
                f"{message} ({latency:.0f} ms)",
            )
            self.lbl_detail.setText(f"{message} Latencia: {latency:.0f} ms.")
        else:
            self._set_status(
                "ERROR DE ENVÍO",
                BadgeSeverity.ERROR,
                message,
            )
            self.lbl_detail.setText(message)
            QMessageBox.warning(self, "Error de envío", message)

    # -------------------------------------------------------------------------
    # Consulta remota
    # -------------------------------------------------------------------------
    def query_remote(self) -> None:
        if not self._module_available or self.trajectory_service is None:
            return
        target = self._current_target()
        uid_well = self.txt_uid_well.text().strip()
        uid_wellbore = self.txt_uid_wellbore.text().strip()
        if target is None or not uid_well or not uid_wellbore:
            self._set_status(
                "CONTEXTO INCOMPLETO",
                BadgeSeverity.WARNING,
                "Seleccione un servidor e indique UID de pozo y rama.",
            )
            return

        self._set_busy(True)
        self._set_status(
            "CONSULTANDO TRAYECTORIAS...",
            BadgeSeverity.PENDING,
            "Esperando respuesta del servidor WITSML.",
        )
        self._start_worker(
            "query",
            self.trajectory_service.fetch_trajectories,
            target,
            uid_well,
            uid_wellbore,
            on_done=self._on_query_done,
        )

    def _on_query_done(self, ok: bool, message: str, data) -> None:
        self._set_busy(False)
        self.cbo_remote.clear()
        self.btn_load_remote.setEnabled(False)
        if not ok:
            self._set_status("ERROR DE CONSULTA", BadgeSeverity.ERROR, message)
            self.lbl_detail.setText(message)
            return

        trajectories = data if isinstance(data, list) else []
        for item in trajectories:
            if not isinstance(item, dict):
                continue
            uid = str(item.get("uid", "")).strip()
            name = str(item.get("name", "")).strip() or uid
            if uid:
                self.cbo_remote.addItem(name, uid)
        if trajectories:
            self.btn_load_remote.setEnabled(True)
            self._set_status(
                "TRAYECTORIAS ENCONTRADAS",
                BadgeSeverity.SUCCESS,
                message,
            )
            self.lbl_detail.setText(
                f"{len(trajectories)} trayectorias disponibles. "
                "Seleccione una y presione 'Cargar' para previsualizarla."
            )
        else:
            self._set_status(
                "SIN TRAYECTORIAS EN EL SERVIDOR",
                BadgeSeverity.INFO,
                message,
            )
            self.lbl_detail.setText(message)

    def load_remote(self) -> None:
        if not self._module_available or self.trajectory_service is None:
            return
        target = self._current_target()
        uid_well = self.txt_uid_well.text().strip()
        uid_wellbore = self.txt_uid_wellbore.text().strip()
        uid_trajectory = str(self.cbo_remote.currentData() or "").strip()
        if target is None or not uid_well or not uid_wellbore or not uid_trajectory:
            self._set_status(
                "SELECCIÓN INCOMPLETA",
                BadgeSeverity.WARNING,
                "Seleccione una trayectoria existente y complete el contexto.",
            )
            return

        self._set_busy(True)
        self._set_status(
            "CARGANDO TRAYECTORIA...",
            BadgeSeverity.PENDING,
            "Descargando estaciones desde el servidor WITSML.",
        )
        self._start_worker(
            "load",
            self.trajectory_service.fetch_trajectory,
            target,
            uid_well,
            uid_wellbore,
            uid_trajectory,
            on_done=self._on_load_done,
        )

    def _on_load_done(self, ok: bool, message: str, data) -> None:
        self._set_busy(False)
        if not ok or not isinstance(data, TrajectoryDataBatch):
            self._set_status("ERROR AL CARGAR", BadgeSeverity.ERROR, message)
            self.lbl_detail.setText(message)
            return
        target = self._current_target()
        source = f"WITSML:{target.key}" if target is not None else "WITSML"
        result = TrajectoryImportResult(
            batch=data,
            source_path=source,
            source_format="WITSML remoto",
            source_units="m; dega; dega/30m",
        )
        self._set_result(result)
        self._set_status(
            "TRAYECTORIA REMOTA CARGADA",
            BadgeSeverity.SUCCESS,
            message,
        )
        self.lbl_detail.setText(
            f"{message} Revise las estaciones antes de reenviar."
        )

    # -------------------------------------------------------------------------
    # Workers
    # -------------------------------------------------------------------------
    def _start_worker(self, key: str, function: Callable, *args, on_done: Callable) -> None:
        if key in self._workers:
            return
        worker = _TrajectoryWorker(function, *args, parent=self)
        self._workers[key] = (worker, on_done)
        worker.finished_signal.connect(self._on_worker_done)
        worker.start()

    def _on_worker_done(self, ok: bool, message: str, data) -> None:
        worker = self.sender()
        key = next(
            (
                worker_key
                for worker_key, (active_worker, _callback) in self._workers.items()
                if active_worker is worker
            ),
            None,
        )
        if key is None:
            return
        entry = self._workers.pop(key, None)
        if entry is not None:
            active_worker, callback = entry
            active_worker.wait(500)
            callback(ok, message, data)

    def shutdown(self) -> None:
        for worker, _callback in list(self._workers.values()):
            worker.wait(3000)
        self._workers.clear()

    # -------------------------------------------------------------------------
    # Estado
    # -------------------------------------------------------------------------
    def refresh_license_state(self) -> None:
        self._module_available = (
            self.trajectory_service is not None
            and self.trajectory_service.is_available()
        )
        if self.trajectory_service is None:
            self._set_status(
                "SERVICIO NO DISPONIBLE",
                BadgeSeverity.INFO,
                "El servicio de trayectorias no fue inyectado en esta instancia.",
            )
            self.lbl_detail.setText(
                "El servicio de trayectorias no está disponible en esta instancia."
            )
        elif not self._module_available:
            self._set_status(
                "MÓDULO TRAYECTORIA RESTRINGIDO",
                BadgeSeverity.WARNING,
                "Active el módulo 'trajectory' en su licencia para importar, "
                "consultar o enviar trayectorias.",
            )
            self.lbl_detail.setText(
                "Active el módulo 'trajectory' desde 'Sistema' > 'Licencia...'."
            )
        elif self._result is None:
            self._set_status("LISTO PARA IMPORTAR", BadgeSeverity.INFO, "")
            self.lbl_detail.setText(
                "Seleccione un servidor, importe una trayectoria y valide antes de enviar."
            )
        else:
            self._set_status(
                "TRAYECTORIA CARGADA",
                BadgeSeverity.SUCCESS,
                "Licencia verificada; la trayectoria está lista para validar o enviar.",
            )
            self.lbl_detail.setText(
                "Trayectoria cargada. Valide el survey antes de enviarlo al servidor."
            )
        self._update_action_state()

    def _update_action_state(self) -> None:
        available = self._module_available and not self._busy
        has_result = self._result is not None
        has_target = self._current_target() is not None
        self.btn_import_excel.setEnabled(available)
        self.btn_import_xml.setEnabled(available)
        self.btn_clear.setEnabled(has_result and not self._busy)
        self.btn_validate.setEnabled(available and has_result and has_target)
        self.btn_send.setEnabled(available and has_result and has_target)
        self.btn_query_remote.setEnabled(available and has_target)
        self.btn_load_remote.setEnabled(
            available
            and has_target
            and self.cbo_remote.count() > 0
        )
        self.cbo_target.setEnabled(not self._busy)
        self.txt_uid_well.setEnabled(not self._busy)
        self.txt_uid_wellbore.setEnabled(not self._busy)
        self.txt_uid_trajectory.setEnabled(not self._busy)
        self.txt_name_trajectory.setEnabled(not self._busy)

    def _set_busy(self, busy: bool) -> None:
        self._busy = bool(busy)
        self._update_action_state()

    def _set_status(self, text: str, severity: BadgeSeverity, tooltip: str = "") -> None:
        self.badge_status.set_status(text, severity, AppIcon.INFO)
        self.badge_status.setToolTip(tooltip or text)

    # -------------------------------------------------------------------------
    # Ayuda contextual
    # -------------------------------------------------------------------------
    def show_context_help(self) -> None:
        dialog = ContextHelpDialog(
            title="Ayuda: Trayectoria WITSML",
            subtitle="Importación, validación y envío del objeto trajectory.",
            sections=self._help_sections(),
            parent=self,
        )
        dialog.exec()

    def _help_sections(self) -> list[HelpSection]:
        return [
            HelpSection(
                "Destino y contexto",
                "Seleccione el servidor habilitado y confirme los UID de pozo, "
                "rama y trayectoria. La pestaña no depende de la tarjeta de "
                "servidor, por lo que puede ajustar el contexto sin alterar el "
                "perfil de transmisión de logs.",
                (
                    "Use 'Actualizar' para refrescar los servidores habilitados.",
                    "El UID de trayectoria debe existir o ser válido para el servidor.",
                    "La versión WITSML se toma automáticamente del tipo de servidor.",
                ),
            ),
            HelpSection(
                "Importar Excel o XML",
                "El lector XLSX usa la biblioteca estándar, detecta la cabecera "
                "de la hoja, acepta columnas MD, TVD, Inc, Azi, N/S, E/W, VSEC "
                "y DLS, y convierte longitudes, ángulos y dogleg severity a "
                "unidades métricas WITSML.",
                (
                    "Se aceptan MD, Inc y Azi como columnas mínimas.",
                    "Si falta TVD o DLS, se calculan por curvatura mínima.",
                    "El XML debe contener un objeto <trajectory> de WITSML.",
                ),
            ),
            HelpSection(
                "Validación antes del envío",
                "La validación comprueba UID únicos, MD estrictamente creciente, "
                "rangos de inclinación y azimut, valores finitos y contexto "
                "mínimo de pozo, rama y trayectoria.",
                (
                    "Revise las advertencias de importación en la tarjeta de origen.",
                    "Use 'Validar' para ver el detalle sin modificar el servidor.",
                ),
            ),
            HelpSection(
                "Consulta remota",
                "Indique pozo y rama, presione 'Consultar' y seleccione una "
                "trayectoria existente. 'Cargar' descarga el objeto completo "
                "para previsualizarlo o reenviarlo.",
                (
                    "La consulta y el envío requieren el módulo 'trajectory'.",
                    "Si el servidor no devuelve estaciones, revise el contexto y la versión WITSML.",
                ),
            ),
            HelpSection(
                "Envío y licencia",
                "El envío usa WMLS_UpdateInStore para crear o actualizar el "
                "objeto trajectory. La operación queda registrada en la "
                "auditoría SOAP cuando el repositorio está disponible.",
                (
                    "Confirme el servidor y los UID antes de enviar.",
                    "El módulo 'trajectory' debe estar activo en la licencia.",
                ),
            ),
        ]

    # -------------------------------------------------------------------------
    # Tema
    # -------------------------------------------------------------------------
    def _apply_theme(self, tokens: ThemeTokens) -> None:
        self._tokens = tokens
        self.lbl_title.setStyleSheet(
            f"color: {tokens.text_primary}; font-size: {self._density.font_size_title + 1}px; "
            "font-weight: bold;"
        )
        self.lbl_subtitle.setStyleSheet(
            f"color: {tokens.text_secondary}; font-size: {self._density.font_size_small}px;"
        )
        for label in self._field_labels:
            label.setStyleSheet(
                f"color: {tokens.text_secondary}; font-size: {self._density.font_size_small}px;"
            )
        self.lbl_source.setStyleSheet(
            f"color: {tokens.text_primary}; font-size: {self._density.font_size_small}px;"
        )
        self.lbl_units.setStyleSheet(
            f"color: {tokens.text_secondary}; font-size: {self._density.font_size_small}px;"
        )
        self.lbl_warnings.setStyleSheet(
            f"color: {tokens.semantic_warning}; font-size: {self._density.font_size_small}px;"
        )
        self.lbl_detail.setStyleSheet(
            f"color: {tokens.text_secondary}; font-size: {self._density.font_size_small}px;"
        )
        self.btn_refresh_targets.setIcon(
            IconProvider.get_icon(AppIcon.ACTION_REFRESH, color=tokens.text_secondary)
        )
        self.btn_query_remote.setIcon(
            IconProvider.get_icon(AppIcon.ACTION_SEARCH, color=tokens.text_secondary)
        )
        self.btn_load_remote.setIcon(
            IconProvider.get_icon(AppIcon.ACTION_IMPORT, color=tokens.text_secondary)
        )
        self.btn_import_excel.setIcon(
            IconProvider.get_icon(AppIcon.FILE_EXCEL, color=tokens.text_secondary)
        )
        self.btn_import_xml.setIcon(
            IconProvider.get_icon(AppIcon.FILE_XML, color=tokens.text_secondary)
        )
        self.btn_clear.setIcon(
            IconProvider.get_icon(AppIcon.ACTION_DELETE, color=tokens.text_secondary)
        )
        self.btn_validate.setIcon(
            IconProvider.get_icon(AppIcon.CHECK, color=tokens.text_secondary)
        )
        self.btn_send.setIcon(
            IconProvider.get_icon(AppIcon.UPLOAD, color=tokens.text_on_accent)
        )
