"""Detalle de una operación de Auditoría: ficha y, si falló, el XML enviado y la respuesta."""
from pathlib import Path
from typing import List, Optional, Tuple

from lxml import etree
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtCore import Qt, QTimer

from features.audit.domain.entry import AuditEntry, trim_data_rows
from features.audit.presentation.labels import OPERATIONS, SOURCE_EVENTS, result, size, when


def pretty(xml: str) -> str:
    """XML con sangría; si no es XML (HTML de un proxy, texto) se devuelve tal cual."""
    try:
        root = etree.fromstring(xml.encode("utf-8"), etree.XMLParser(remove_blank_text=True, resolve_entities=False,
                                                                     no_network=True))
    except (etree.XMLSyntaxError, ValueError):
        return xml
    return etree.tostring(root, pretty_print=True, encoding="unicode")


class _XmlView(QWidget):
    """Texto de solo lectura con búsqueda."""

    def __init__(self, text: str) -> None:
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 8, 0, 0)
        bar = QHBoxLayout()
        self.find = QLineEdit()
        self.find.setPlaceholderText("Buscar en el XML (Enter: siguiente)")
        self.find.setClearButtonEnabled(True)
        bar.addWidget(self.find, 1)
        lay.addLayout(bar)
        self.text = QPlainTextEdit(text)
        self.text.setMinimumHeight(160)  # el XML siempre se ve, aunque la ficha crezca
        self.text.setReadOnly(True)
        self.text.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        lay.addWidget(self.text, 1)
        self.find.returnPressed.connect(self.find_next)

    def find_next(self) -> bool:
        needle = self.find.text()
        if not needle:
            return False
        if self.text.find(needle):
            return True
        cursor = self.text.textCursor()
        cursor.movePosition(cursor.MoveOperation.Start)
        self.text.setTextCursor(cursor)  # vuelve a empezar desde arriba
        return self.text.find(needle)


class AuditDetailDialog(QDialog):
    def __init__(self, parent: Optional[QWidget], entry: AuditEntry, xml: Optional[dict], fixer=None) -> None:
        super().__init__(parent)
        self.entry, self.xml, self.fixer = entry, xml, fixer
        self.diagnosis = None  # DiagnosisView en los errores del servidor
        self.tabs: Optional[QTabWidget] = None
        self.sent: Optional[QPlainTextEdit] = None
        self.received: Optional[QPlainTextEdit] = None
        self.setWindowTitle("Detalle de la operación")
        self.resize(900, 700 if xml else 380)
        root = QVBoxLayout(self)
        root.setSizeConstraint(QVBoxLayout.SizeConstraint.SetMinimumSize)

        title = QLabel(f"{OPERATIONS.get(entry.operation, entry.operation)} · {entry.object_type}"
                       + (f" «{entry.name}»" if entry.name else ""))
        title.setObjectName("Subtitle")
        root.addWidget(title)
        self.result_label = QLabel(result(entry) + (f" · {entry.message}" if entry.message else ""))
        self.result_label.setWordWrap(True)
        self.result_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        if entry.operation not in SOURCE_EVENTS or not entry.ok:
            self.result_label.setObjectName("Success" if entry.ok else
                                            ("Warning" if entry.operation in SOURCE_EVENTS else "Error"))
        root.addWidget(self.result_label)

        # Ficha en dos columnas: qué se envió | cómo fue el intercambio.
        self._rows: List[Tuple[str, str]] = [("Operación", OPERATIONS.get(entry.operation, entry.operation)),
                                             ("Resultado", self.result_label.text())]
        grid = QHBoxLayout()
        grid.setSpacing(32)
        what, how = self._fact_rows()
        for rows in (what, how):
            form = QFormLayout()
            form.setVerticalSpacing(4)
            for label, value in rows:
                self._add_fact(form, label, value)
            grid.addLayout(form, 1)
        self.facts = grid
        root.addLayout(grid)

        self.note = QLabel()
        self.note.setObjectName("Muted")
        self.note.setWordWrap(True)
        root.addWidget(self.note)

        if entry.operation in SOURCE_EVENTS:
            pass  # evento de una fuente: no hubo intercambio con el servidor
        elif entry.ok:
            self.note.setText("El XML de las operaciones correctas no se guarda; la ficha basta para "
                              "identificarla y el ID de correlación la ubica en la auditoría del servidor.")
        elif xml is None:
            self.note.setText("El XML de esta operación ya no está disponible: el archivo de errores rotó "
                              "o la operación es anterior a esta versión.")
        else:
            self._build_tabs(root)
        if entry.operation not in SOURCE_EVENTS and not entry.ok:
            self._build_diagnosis(root)
        QTimer.singleShot(0, self._fit)  # textos ajustados (letra grande): el alto sigue al contenido

        if self.tabs is None:
            root.addStretch(1)  # sin XML: el espacio sobrante va abajo, no entre el título y la ficha
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText("Cerrar")
        if entry.correlation_id:
            copy = QPushButton("Copiar ID de correlación")
            copy.clicked.connect(self.copy_correlation)
            buttons.addButton(copy, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def _fact_rows(self) -> Tuple[List[Tuple[str, str]], List[Tuple[str, str]]]:
        e = self.entry
        keep = lambda rows: [(k, v) for k, v in rows if v]  # noqa: E731
        if e.operation in SOURCE_EVENTS:
            return keep([("Hora", when(e.time)), ("Fuente", e.uid)]), keep([("Detalle", e.detail)])
        parents = " / ".join(x for x in (e.uid_well, e.uid_wellbore) if x)
        what = [("UID", e.uid), ("Pozo / wellbore", parents), ("Contenido", e.detail),
                ("Rango enviado", e.index_range), ("Curvas", e.curves), ("OptionsIn", e.options_in)]
        how = [("Hora", when(e.time)), ("HTTP", str(e.http_status) if e.http_status else "sin respuesta"),
               ("Tamaño", f"{size(e.bytes_out)} enviados · {size(e.bytes_in)} recibidos" if e.bytes_out else ""),
               ("Duración", f"{e.duration_ms} ms"), ("Servidor", e.server), ("Correlación", e.correlation_id)]
        return keep(what), keep(how)

    def _add_fact(self, form: QFormLayout, label: str, value: str) -> None:
        field = QLabel(value)  # sin ajuste de línea: valores cortos; el diálogo crece lo necesario
        field.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        if label in ("Correlación", "UID", "OptionsIn", "Curvas"):
            field.setObjectName("Mono")
        form.addRow(label, field)
        self._rows.append((label, value))

    def _build_tabs(self, root: QVBoxLayout) -> None:
        sent, omitted = trim_data_rows(pretty(self.xml.get("xml_in", "")))
        response = self.xml.get("response", "")
        error = self.xml.get("error", "")
        received = pretty(response) if response else f"No hubo respuesta del servidor.\n\n{error}"
        self.tabs = QTabWidget()
        sent_view, received_view = _XmlView(sent), _XmlView(received)
        self.sent, self.received = sent_view.text, received_view.text
        self.tabs.addTab(sent_view, "Enviado")
        self.tabs.addTab(received_view, "Respuesta")
        root.addWidget(self.tabs, 1)
        bar = QHBoxLayout()
        if omitted:
            hint = QLabel(f"La vista omite {omitted} filas de datos; «Guardar XML…» guarda el envío completo.")
            hint.setObjectName("Muted")
            hint.setWordWrap(True)
            bar.addWidget(hint, 1)
        else:
            bar.addStretch(1)
        copy = QPushButton("Copiar")
        save = QPushButton("Guardar XML…")
        copy.clicked.connect(lambda: QApplication.clipboard().setText(self._full(self._current())))
        save.clicked.connect(self._ask_save)
        bar.addWidget(copy)
        bar.addWidget(save)
        root.addLayout(bar)

    def _fit(self) -> None:
        lay = self.layout()
        need = lay.heightForWidth(self.width()) if lay.hasHeightForWidth() else lay.sizeHint().height()
        screen = self.screen().availableGeometry().height() if self.screen() else 1000
        if need > self.height():
            self.resize(self.width(), min(need + 12, screen - 40))

    # ---- cómo corregirlo -------------------------------------------------------------

    def context(self):
        from features.error_fixes.domain.diagnose import ErrorContext
        x = self.xml or {}
        return ErrorContext(self.entry.operation, self.entry.object_type, self.entry.code, self.entry.message,
                            x.get("xml_in", ""), x.get("options_in", self.entry.options_in),
                            self.entry.http_status, x.get("error", ""))

    def _build_diagnosis(self, root: QVBoxLayout) -> None:
        from features.error_fixes.domain.diagnose import diagnose
        from features.error_fixes.presentation.diagnosis_view import DiagnosisView
        self.diagnosis = DiagnosisView(self)
        self._diag = diagnose(self.context())
        if not self.xml:  # sin XML guardado solo se puede explicar
            self._diag.fixes = [f for f in self._diag.fixes if f.id == "password"]
        if self.fixer is None:
            self._diag.fixes = []
        self.diagnosis.show_diagnosis(self._diag)
        self.diagnosis.fix_requested.connect(self.run_fix)
        root.insertWidget(root.count() - (1 if self.tabs is None else 2), self.diagnosis)

    def _target(self) -> str:
        server = self.fixer.server_for_url(self.entry.server) if self.fixer else None
        return "la conexión del panel" if server == "" else f"«{server}»" if server else self.entry.server

    def run_fix(self, fix_id: str, confirm=None) -> None:
        """Prepara la corrección, la muestra y la reenvía solo si el operador confirma."""
        from features.error_fixes.domain.diagnose import apply_fix
        from features.error_fixes.presentation.diagnosis_view import FixPreviewDialog
        ctx = self.context()
        if fix_id == "password":
            self._ask_password()
            return
        if fix_id == "create_parents":
            if (confirm or self._confirm)("Crear el padre que falta",
                                          f"Se creará en {self._target()} el pozo o wellbore que falta y después se "
                                          "reenviará el XML original. ¿Continuar?"):
                self.fixer.create_parents(self.entry.server, ctx, lambda r: self._after_parents(r, ctx))
            return
        try:
            result = apply_fix(fix_id, ctx)
        except ValueError as exc:
            self.diagnosis.show_result(str(exc), False)
            return
        if confirm is not None:
            accepted = confirm("preview", result)
        else:
            accepted = FixPreviewDialog(self, result, ctx.xml_in, self._target()).exec()
        if accepted:
            self.last_fix = result
            self.diagnosis.show_result("Reenviando…", True)
            self.fixer.resend(self.entry.server, result.operation, self.entry.object_type,
                              result.batches or [result.xml_in], result.options_in, self._sent)

    def _confirm(self, title: str, text: str) -> bool:
        from PySide6.QtWidgets import QMessageBox
        return QMessageBox.question(self, title, text) == QMessageBox.StandardButton.Yes

    def _after_parents(self, result, ctx) -> None:
        if isinstance(result, str):
            self.diagnosis.show_result(f"No se pudo crear: {result}", False)
            return
        created = ", ".join(result) or "nada (ya existían)"
        self.diagnosis.show_result(f"Creado: {created}. Reenviando…", True)
        self.fixer.resend(self.entry.server, ctx.operation, ctx.object_type, [ctx.xml_in], ctx.options_in, self._sent)

    def _sent(self, result) -> None:
        if isinstance(result, str):
            self.diagnosis.show_result(f"No se pudo reenviar: {result}", False)
        elif result and result[0] > 0:
            self.diagnosis.show_result("Reenviado: el servidor lo aceptó. Queda una entrada nueva en Auditoría.", True)
        else:
            code, msg = result if result else (0, "")
            self.diagnosis.show_result(f"El servidor volvió a rechazarlo ({code}): {msg}", False)

    def _ask_password(self) -> None:
        from features.wits0_ingestion.presentation.sources_panel import PasswordDialog
        name = self.fixer.server_for_url(self.entry.server) if self.fixer else None
        if not name:
            self.diagnosis.show_result("Es la conexión del panel: vuelve a conectarte en «Servidor WMLS» con la "
                                       "contraseña correcta." if name == "" else
                                       "Ese servidor no está en el catálogo (Configuración › Servidores de destino).",
                                       False)
            return
        server = self.fixer.c.server(name)
        dlg = PasswordDialog(self, server)
        if dlg.exec():
            self.fixer.c.set_password(server, dlg.password.text(), dlg.remember.isChecked())
            self.diagnosis.show_result("Contraseña guardada. Los destinos de ese servidor se reintentan.", True)

    def _current(self) -> str:
        return "sent" if self.tabs is None or self.tabs.currentIndex() == 0 else "received"

    def _full(self, which: str) -> str:
        if which == "sent":
            return pretty(self.xml.get("xml_in", ""))
        return self.xml.get("response", "") or self.xml.get("error", "")

    def facts_text(self) -> str:
        return "\n".join(f"{k}: {v}" for k, v in self._rows)

    def copy_correlation(self) -> None:
        QApplication.clipboard().setText(self.entry.correlation_id)

    def save_xml(self, path: Path, which: str) -> None:
        Path(path).write_text(self._full(which), encoding="utf-8")

    def _ask_save(self) -> None:
        which = self._current()
        stem = f"{self.entry.uid or 'operacion'}-{'enviado' if which == 'sent' else 'respuesta'}.xml"
        path, _ = QFileDialog.getSaveFileName(self, "Guardar XML", str(Path.home() / stem), "XML (*.xml)")
        if path:
            self.save_xml(Path(path), which)
