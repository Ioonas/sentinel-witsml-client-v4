"""
Sección «Transmisión»: el recorrido completo de una fuente en una página.

① Fuente (conexión y recepción) → ② Mapeo (perfil) → ③ Canales que se transmiten
→ ④ Destinos (servidores del catálogo o el panel), con el estado en vivo de cada
destino y su cola en disco debajo. Los cambios se guardan al momento; con la
fuente recibiendo aplican al reiniciarla.
"""
import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QEvent, QSize, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QFileDialog,
    QToolButton,
    QMenu,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from features.channel_mapping.domain.catalog import describe_code
from features.channel_mapping.domain.mapping import wits_value
from features.wits0_ingestion.domain.not_sent import not_sent, not_sent_text, review_count
from features.channel_mapping.domain.routing import live_candidates, route_problems
from features.transmission.domain.health import COLORS as HEALTH_COLORS
from features.transmission.presentation.route_dialog import RouteDialog
from features.wits0_ingestion.domain.destinations import effective_channels
from features.wits0_ingestion.domain.sources import TRANSPORT_LABELS, SourceConfig, TransportKind
from features.wits0_ingestion.presentation.sources_panel import _DEST_STATE, _queue_text
from features.wits0_ingestion.presentation.sparkline import SparklineDelegate, TrendHistory
from ui import layout_memory
from ui.empty_state import EmptyState
from ui.styles.lists import style_source_list
from ui.icons import apply_icons
from ui.tables import bulk_update, numeric_item

CHANNEL_COLUMNS = ["Enviar", "Código", "Llega en", "Mnemónico", "Unidad", "Último valor", "Tendencia"]
COL_SEND, COL_CODE, COL_PHYS, COL_MNEM, COL_UNIT, COL_VALUE, COL_TREND = range(7)
TREND_WIDTH = 160  # cabe la micrográfica de 60 puntos
# Lo que se vigila primero (estado y cola) a la izquierda; la ubicación al final, recortada al centro si no cabe.
DEST_COLUMNS = ["Destino", "Estado", "Enviadas", "Al repaso", "Sin enviar", "En cola", "Canales", "Servidor", "Ubicación"]
COL_DEST_NAME, COL_DEST_STATE, COL_DEST_SENT, COL_DEST_REVIEW, COL_DEST_SKIPPED = 0, 1, 2, 3, 4
COL_DEST_QUEUE, COL_DEST_CHANNELS, COL_DEST_SERVER, COL_DEST_WHERE = 5, 6, 7, 8
_DEST_NUMERIC = (COL_DEST_SENT, COL_DEST_REVIEW, COL_DEST_SKIPPED, COL_DEST_QUEUE, COL_DEST_CHANNELS)
_STATE_COL = COL_DEST_STATE


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"



@dataclass
class _DestRow:
    """Contenido de una fila de la tabla de destinos, antes de escribirla."""
    state: str
    cells: List[str]
    tips: Dict[int, str]
    color: str
    health: object

class StepCard(QFrame):
    """Tarjeta de un paso: número y título, valor principal, detalle y una acción."""

    def __init__(self, number: int, title: str, button: str = "") -> None:
        super().__init__()
        self.setObjectName("Surface")  # mismo fondo y borde que tablas y paneles
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(4)
        head = QLabel(f"{number}  {title.upper()}")
        head.setObjectName("SectionTitle")
        lay.addWidget(head)
        self.value = QLabel()
        self.value.setObjectName("Subtitle")
        self.value.setWordWrap(True)
        lay.addWidget(self.value)
        self.detail = QLabel()
        self.detail.setObjectName("Muted")
        self.detail.setWordWrap(True)
        lay.addWidget(self.detail)
        self.body = QVBoxLayout()
        lay.addLayout(self.body)
        lay.addStretch(1)
        self.button = QPushButton(button) if button else None
        if self.button:
            self.button.setToolTip(f"{button.rstrip('…')} · paso {number}: {title.lower()}")
            lay.addWidget(self.button, 0, Qt.AlignmentFlag.AlignLeft)


    # Con texto que se parte en varias líneas (letra grande), la tarjeta pide el alto que de verdad
    # necesita a su ancho actual; si no, el layout la aplasta y el texto se encima.
    def minimumSizeHint(self) -> QSize:  # noqa: N802
        base = super().minimumSizeHint()
        lay = self.layout()
        if self.width() > 0 and lay is not None and lay.hasHeightForWidth():
            return QSize(base.width(), max(base.height(), lay.totalHeightForWidth(self.width())))
        return base

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if event.oldSize().width() != event.size().width():
            self.updateGeometry()


class FirstSteps(QFrame):
    """Guía del primer arranque: fuente → perfil → servidor → destinos (recibir primero), con lo hecho marcado."""

    def __init__(self, panel: "TransmissionPanel") -> None:
        super().__init__()
        self.panel = panel
        self.setObjectName("Surface")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        title = QLabel("Para empezar a transmitir")
        title.setObjectName("Subtitle")
        lay.addWidget(title)
        hint = QLabel("Cuatro pasos; puedes hacerlos en cualquier orden y lo hecho se marca solo. Si el equipo ya "
                      "transmite, empieza por la fuente: lo que llega se graba y lo envías cuando el mapeo esté listo.")
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        self.rows = {}
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(12)
        steps = [
            ("fuente", "Fuente WITS0", "La conexión con el equipo de campo (TCP, UDP o puerto serie). Al iniciarla "
             "empieza a grabar lo que llega.", "Nueva fuente…"),
            ("perfil", "Perfil de mapeo", "Convierte los códigos WITS0 en curvas del log; con la fuente recibiendo, "
             "el asistente propone los canales que llegan.", "Crear perfil…"),
            ("servidor", "Servidor de destino", "Un servidor con su cuenta y contraseña, o el panel Servidor WMLS "
             "conectado.", "Agregar servidor…"),
            ("destinos", "Destinos", "Con la fuente creada, elige aquí su perfil, los canales y a qué servidores "
             "enviar.", ""),
        ]
        for r, (key, name, text, button) in enumerate(steps):
            mark = QLabel()
            mark.setObjectName("Mono")
            label = QLabel(f"<b>{name}</b><br>{text}")
            label.setWordWrap(True)
            grid.addWidget(mark, r, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(label, r, 1)
            btn = QPushButton(button) if button else None
            if btn:
                btn.setToolTip(f"{button.rstrip('…')} · {text}")
                grid.addWidget(btn, r, 2, Qt.AlignmentFlag.AlignTop)
            self.rows[key] = (mark, btn)
        grid.setColumnStretch(1, 1)
        lay.addLayout(grid)
        self.guide_btn = QPushButton("¿Cómo funciona?")
        self.guide_btn.setToolTip("Cómo funciona · los dos caminos para transmitir: recibir primero o configurar primero")
        lay.addWidget(self.guide_btn, 0, Qt.AlignmentFlag.AlignLeft)
        lay.addStretch(1)
        self.guide_btn.clicked.connect(panel.open_guide)
        self.rows["servidor"][1].clicked.connect(self._add_server)
        self.rows["perfil"][1].clicked.connect(panel.open_mapping.emit)
        self.rows["fuente"][1].clicked.connect(panel._new_source)

    def refresh(self) -> None:
        c = self.panel.c
        done = {"servidor": bool(c.servers) or c.wmls.is_connected, "perfil": bool(c.profiles),
                "fuente": bool(c.sources), "destinos": any(s.destinations for s in c.sources)}
        first = next((k for k in ("fuente", "perfil", "servidor", "destinos") if not done[k]), None)
        for key, (mark, btn) in self.rows.items():
            mark.setText("✓" if done[key] else "○")
            mark.setObjectName("Success" if done[key] else "Muted")
            mark.style().unpolish(mark)
            mark.style().polish(mark)
            if btn:
                btn.setObjectName("Primary" if key == first else "")
                btn.style().unpolish(btn)
                btn.style().polish(btn)

    def _add_server(self) -> None:
        from features.settings.presentation.servers_group import ServerDialog
        dlg = ServerDialog(self)
        if dlg.exec():
            try:
                self.panel.c.put_server(dlg.server())
                dlg.apply_password(self.panel.c)
            except ValueError as exc:
                QMessageBox.warning(self, "Servidor", str(exc))
        self.refresh()


class TransmissionPanel(QWidget):
    open_profile = Signal(str)
    open_mapping = Signal()  # «Crear perfil…» de los primeros pasos

    def __init__(self, controller, fixer=None) -> None:
        super().__init__()
        self.c = controller
        self.fixer = fixer  # módulo de corrección (Cómo corregirlo, Cuarentena)
        self.trend = TrendHistory()
        self._live: Dict[str, List[dict]] = {}
        self._rejected = None  # destino cuyo lote rechazado muestra la barra
        self._loading = False
        self._without_profile = ""  # fuente sin perfil que ya se trajo a la pestaña Canales
        self._own_channel_change = False  # guardar canales desde la tabla no la vuelve a llenar
        root = QVBoxLayout(self)
        title = QLabel("Transmisión")
        title.setObjectName("Title")
        root.addWidget(title)
        hint = QLabel("Fuente WITS0 → perfil de mapeo → canales → servidores de destino, en un solo lugar.")
        hint.setObjectName("Muted")
        root.addWidget(hint)

        split = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        self.sources = QListWidget()
        style_source_list(self.sources)
        self.sources.setWordWrap(True)
        self.sources.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        lv.addWidget(self.sources, 1)
        self.new_source_btn = QPushButton("Nueva fuente…")
        lv.addWidget(self.new_source_btn)
        split.addWidget(left)

        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(8, 0, 0, 0)
        head = QHBoxLayout()
        self.name_label = QLabel()
        self.name_label.setObjectName("Subtitle")
        self.badge = QLabel()
        self.badge.setObjectName("Badge")
        self.start_btn, self.stop_btn = QPushButton("Iniciar"), QPushButton("Detener")
        self.start_btn.setObjectName("Primary")
        # Recibir primero: con la fuente recibiendo (y grabando), «Transmitir…» empieza a enviar sin cortarla.
        self.transmit_btn = QPushButton("Transmitir…")
        self.transmit_btn.setObjectName("Primary")
        self.stop_sending_btn = QPushButton("Dejar de transmitir")
        self.guide_btn = QToolButton()
        head.addWidget(self.name_label)
        head.addStretch(1)
        head.addWidget(self.badge)
        self.duplicate_btn = QPushButton("Duplicar…")
        self.duplicate_btn.setToolTip("Copia conexión, perfil, canales y destinos a una fuente nueva "
                                      "(cada destino de la copia elige su propio log).")
        head.addWidget(self.duplicate_btn)
        head.addWidget(self.guide_btn)
        head.addWidget(self.start_btn)
        head.addWidget(self.transmit_btn)
        head.addWidget(self.stop_sending_btn)
        head.addWidget(self.stop_btn)
        rv.addLayout(head)
        self.missing = QLabel()  # qué falta para transmitir (hasta que se pueda)
        self.missing.setObjectName("Muted")
        self.missing.setWordWrap(True)
        self.missing.hide()
        rv.addWidget(self.missing)
        self.applies_note = QLabel()
        self.applies_note.setObjectName("Warning")
        self.applies_note.setWordWrap(True)
        self.applies_note.hide()
        rv.addWidget(self.applies_note)
        self.next_step = QLabel()  # siguiente paso sugerido (p. ej. tras duplicar)
        self.next_step.setObjectName("Muted")
        self.next_step.setWordWrap(True)
        self.next_step.hide()
        rv.addWidget(self.next_step)

        self.cards = {
            "fuente": StepCard(1, "Fuente", "Editar conexión…"),
            "mapeo": StepCard(2, "Mapeo", "Editar en Mapeo"),
            "canales": StepCard(3, "Canales", "Elegir canales"),
            "destinos": StepCard(4, "Destinos", "Agregar destino…"),
        }
        fuente = self.cards["fuente"]
        self.recording_label = QLabel()
        self.recording_label.setObjectName("Muted")
        self.recording_label.setWordWrap(True)
        fuente.body.addWidget(self.recording_label)
        # «Editar conexión…» y «Opciones» en una fila: con letra grande la tarjeta no crece una línea más.
        self.recording_btn = QToolButton()
        self.recording_btn.setText("Opciones")
        self.recording_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.recording_menu = QMenu(self.recording_btn)
        self.resume_check = self.recording_menu.addAction("Reanudar al abrir la aplicación")
        self.resume_check.setCheckable(True)
        self.resume_check.setToolTip("Si estaba en marcha al cerrar la app (corte de luz, reinicio), arranca sola al "
                                     "abrirla. Detenerla a mano evita que se reanude.")
        self.recording_menu.setToolTipsVisible(True)
        self.recording_menu.addSeparator()
        self.export_recording_action = self.recording_menu.addAction("Exportar lo grabado…")
        self.delete_recording_action = self.recording_menu.addAction("Borrar lo grabado…")
        self.recording_btn.setMenu(self.recording_menu)
        self.recording_btn.setToolTip("Opciones · reanudar al abrir y lo grabado de esta fuente")
        card_lay = fuente.layout()
        card_lay.removeWidget(fuente.button)
        actions = QHBoxLayout()
        actions.addWidget(fuente.button)
        actions.addStretch(1)
        actions.addWidget(self.recording_btn)
        card_lay.addLayout(actions)
        mapping = self.cards["mapeo"]
        mapping.combo = QComboBox()
        mapping.body.insertWidget(0, mapping.combo)
        self.card_grid = QGridLayout()
        self.card_grid.setSpacing(8)
        for i, card in enumerate(self.cards.values()):
            self.card_grid.addWidget(card, 0, i)
            self.card_grid.setColumnStretch(i, 1)
        # Tarjetas, barra de rechazo y pestañas se desplazan juntas si no caben (letra grande a 1280×720):
        # así nada se encima; con espacio de sobra las pestañas ocupan el resto.
        self.detail = QWidget()
        detail = QVBoxLayout(self.detail)
        detail.setContentsMargins(0, 0, 0, 0)
        detail.addLayout(self.card_grid)
        self.detail_scroll = QScrollArea()
        self.detail_scroll.setWidgetResizable(True)
        self.detail_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.detail_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.detail_scroll.setWidget(self.detail)
        self._card_cols = 4

        self.tabs = QTabWidget()
        # Canales
        ch = QWidget()
        cv = QVBoxLayout(ch)
        cbar = QHBoxLayout()
        self.all_btn, self.none_btn = QPushButton("Todos"), QPushButton("Ninguno")
        self.with_data_btn = QPushButton("Solo con datos")
        self.with_data_btn.setToolTip("Marca solo los canales que llegaron en la última trama recibida.")
        for b in (self.all_btn, self.none_btn, self.with_data_btn):
            cbar.addWidget(b)
        cbar.addStretch(1)
        cv.addLayout(cbar)
        # Re-enrutamiento físico en su propio renglón: a 14 pt, todo en uno no cabe en el panel.
        rbar = QHBoxLayout()
        self.route_btn = QPushButton("Re-enrutar…")
        self.unroute_btn = QPushButton("Quitar re-enrutamiento")
        for b in (self.route_btn, self.unroute_btn):
            b.setEnabled(False)
            rbar.addWidget(b)
        rbar.addStretch(1)
        cv.addLayout(rbar)
        self.route_note = QLabel()
        self.route_note.setObjectName("Muted")
        self.route_note.setWordWrap(True)
        self.route_note.hide()
        cv.addWidget(self.route_note)
        self.channel_warning = QLabel()
        self.channel_warning.setObjectName("Warning")
        self.channel_warning.setWordWrap(True)
        self.channel_warning.hide()
        cv.addWidget(self.channel_warning)
        self.channel_table = QTableWidget(0, len(CHANNEL_COLUMNS))
        self.channel_table.setHorizontalHeaderLabels(CHANNEL_COLUMNS)
        self.channel_table.verticalHeader().hide()
        self.channel_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.channel_table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self.channel_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.channel_table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        hh = self.channel_table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.channel_table.setItemDelegateForColumn(COL_TREND, SparklineDelegate(self.channel_table))
        layout_memory.remember_header("transmision.canales", hh)  # ancho y orden de las columnas
        # Tendencia no se estira: sin datos en vivo sería un hueco. Un layout guardado cuando se estiraba
        # tampoco la devuelve ancha; el ancho que ajuste el operador sí se respeta.
        if hh.sectionResizeMode(COL_TREND) != QHeaderView.ResizeMode.Interactive:
            hh.setSectionResizeMode(COL_TREND, QHeaderView.ResizeMode.Interactive)
            hh.resizeSection(COL_TREND, TREND_WIDTH)
        # Tendencia es la última y tiene ancho fijo: sin esto quedaba un hueco gris a su derecha.
        hh.setSectionResizeMode(COL_VALUE, QHeaderView.ResizeMode.Stretch)
        cv.addWidget(self.channel_table, 1)
        self.no_profile = EmptyState("Esta fuente no tiene perfil de mapeo. Elige un perfil en Mapeo de canales.",
                                     "sliders-horizontal")  # en lugar de una tabla de canales vacía
        self.no_profile.hide()
        cv.addWidget(self.no_profile, 1)
        self.tabs.addTab(ch, "Canales")
        # Destinos
        de = QWidget()
        dv = QVBoxLayout(de)
        dbar = QHBoxLayout()
        self.add_dest_btn, self.edit_dest_btn = QPushButton("Agregar…"), QPushButton("Editar…")
        self.remove_dest_btn, self.retry_btn = QPushButton("Quitar"), QPushButton("Reintentar")
        self.password_btn = QPushButton("Contraseña…")
        self.password_btn.setToolTip("Escribe la contraseña de la cuenta del servidor del destino seleccionado.")
        self.remove_dest_btn.setObjectName("Danger")
        for b in (self.add_dest_btn, self.edit_dest_btn, self.remove_dest_btn):
            dbar.addWidget(b)
        dbar.addStretch(1)
        self.quarantine_btn = QPushButton("Cuarentena")
        self.quarantine_btn.setToolTip("Lotes apartados del destino seleccionado: corregir, reintegrar o descartar.")
        dbar.addWidget(self.quarantine_btn)
        self.check_btn = QPushButton("Comprobar servidores")
        self.check_btn.setToolTip("Pregunta ahora a cada servidor si responde (se comprueba solo cada 30 s).")
        dbar.addWidget(self.check_btn)
        dbar.addWidget(self.password_btn)
        dbar.addWidget(self.retry_btn)
        dv.addLayout(dbar)
        self.rejection_bar = QFrame()
        self.rejection_bar.setObjectName("Message")
        self.rejection_bar.setProperty("kind", "error")
        rb_outer = QVBoxLayout(self.rejection_bar)  # mensaje arriba y acciones abajo: cabe con letra grande
        rb_outer.setContentsMargins(10, 6, 6, 6)
        rb_outer.setSpacing(4)
        self.rejection_text = QLabel()
        self.rejection_text.setWordWrap(True)
        self.set_aside_btn, self.discard_btn = QPushButton("Apartar y continuar"), QPushButton("Descartar lote…")
        self.fix_btn = QPushButton("Cómo corregirlo…")
        rb_outer.addWidget(self.rejection_text)
        rb = QHBoxLayout()
        rb.addStretch(1)
        rb_outer.addLayout(rb)
        rb.addWidget(self.fix_btn)
        rb.addWidget(self.set_aside_btn)
        rb.addWidget(self.discard_btn)
        self.rejection_bar.hide()
        self.dest_table = QTableWidget(0, len(DEST_COLUMNS))
        self.dest_table.setHorizontalHeaderLabels(DEST_COLUMNS)
        self.dest_table.verticalHeader().hide()
        self.dest_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.dest_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.dest_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        dh = self.dest_table.horizontalHeader()
        dh.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        # Ubicación no se recorta con letra grande: cada columna cabe en su contenido y la tabla se desplaza.
        dh.setStretchLastSection(False)
        dh.setSectionResizeMode(len(DEST_COLUMNS) - 1, QHeaderView.ResizeMode.ResizeToContents)
        dh.setMinimumSectionSize(60)
        layout_memory.remember_header("transmision.destinos", dh)  # ancho y orden de las columnas
        self.dest_table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        dv.addWidget(self.dest_table, 1)
        # Íconos antes de que la pestaña Destinos se mida: los botones de solo ícono pierden su texto, y si
        # se aplica después, la página oculta conserva el ancho mínimo con texto y el detalle sale recortado.
        apply_icons(self, (
            ("new_source_btn", "plus", "Nueva fuente · crea una fuente WITS0 y su transmisión", False),
            ("start_btn", "play", "Iniciar · empieza a recibir y a grabar; si ya tiene perfil y destino, también "
                                  "transmite", False),
            ("transmit_btn", "send", "Transmitir · empieza a enviar sin cortar la recepción, desde ahora o desde lo "
                                     "grabado", False),
            ("stop_sending_btn", "", "Dejar de transmitir · deja de enviar y sigue recibiendo y grabando", False),
            ("guide_btn", "circle-help", "Cómo funciona · los dos caminos para llegar a transmitir", True),
            ("stop_btn", "square", "Detener · deja de recibir; lo pendiente queda en la cola", False),
            ("duplicate_btn", "copy-plus", "Duplicar · copia esta transmisión con otro nombre (los destinos quedan sin log)", True),
            ("all_btn", "", "Todos · marca todos los canales del perfil", False),
            ("none_btn", "", "Ninguno · desmarca todo; la curva índice se transmite siempre", False),
            ("with_data_btn", "", "Solo con datos · marca los canales que llegaron en la última trama", False),
            ("add_dest_btn", "plus", "Agregar destino · envía esta fuente a otro servidor o log", False),
            ("edit_dest_btn", "pencil", "Editar destino · cambia el servidor, la ubicación o los canales", True),
            ("remove_dest_btn", "", "Quitar destino · deja de enviar ahí; pide confirmación si hay datos en cola", False),
            ("retry_btn", "rotate-ccw", "Reintentar · vuelve a enviar ya lo pendiente del destino elegido", True),
            ("password_btn", "key-round", "Contraseña · guarda la contraseña del servidor de este destino", True),
            ("quarantine_btn", "shield-alert", "Cuarentena · lotes apartados por error: revísalos, corrígelos o reenvíalos", False),
            ("route_btn", "arrow-left-right",
             "Re-enrutar · lee los canales seleccionados de otro código de la trama, sin cambiar el perfil", False),
            ("unroute_btn", "undo-2", "Quitar re-enrutamiento · los canales seleccionados vuelven a su código del perfil",
             False),
            ("check_btn", "activity", "Comprobar servidores · prueba ahora la conexión a cada servidor (GetVersion)", True),
            ("set_aside_btn", "", "Apartar y continuar · mueve el lote rechazado a cuarentena y sigue enviando", False),
            ("discard_btn", "", "Descartar lote · borra el lote rechazado; no se puede deshacer", False),
            ("fix_btn", "wrench", "Cómo corregirlo · muestra el diagnóstico y las correcciones posibles", False),
        ))
        self.tabs.addTab(de, "Destinos")
        detail.addWidget(self.rejection_bar)  # sobre las pestañas: un rechazo se ve desde cualquier pestaña
        self.tabs.setMinimumHeight(240)
        detail.addWidget(self.tabs, 1)
        self.empty = FirstSteps(self)  # primer arranque: los pasos en orden, con su botón
        detail.addWidget(self.empty, 1)
        rv.addWidget(self.detail_scroll, 1)
        split.addWidget(right)
        split.setStretchFactor(1, 1)
        split.setSizes([260, 900])
        layout_memory.remember_splitter("transmision.principal", split)
        root.addWidget(split, 1)
        # El divisor cambia el ancho del detalle sin cambiar el del panel: el reflujo también corre con el viewport.
        self.detail_scroll.viewport().installEventFilter(self)

        # señales
        self.sources.currentItemChanged.connect(lambda *_: self._show())
        self.new_source_btn.clicked.connect(self._new_source)
        self.cards["fuente"].button.clicked.connect(self._edit_connection)
        mapping.button.clicked.connect(lambda: self.open_profile.emit(self._source().profile_name)
                                       if self._source() and self._source().profile_name else None)
        mapping.combo.currentIndexChanged.connect(self._profile_changed)
        self.cards["canales"].button.clicked.connect(lambda: self.tabs.setCurrentIndex(0))
        self.cards["destinos"].button.clicked.connect(self.add_destination)
        self.all_btn.clicked.connect(self.check_all)
        self.none_btn.clicked.connect(self.check_none)
        self.with_data_btn.clicked.connect(self.check_with_data)
        self.channel_table.itemChanged.connect(self._channel_toggled)
        self.channel_table.itemSelectionChanged.connect(self._update_route_buttons)
        self.channel_table.customContextMenuRequested.connect(
            lambda pos: self.channel_menu().exec(self.channel_table.viewport().mapToGlobal(pos)))
        self.route_btn.clicked.connect(self.open_route_dialog)
        self.unroute_btn.clicked.connect(self.clear_routes)
        self.add_dest_btn.clicked.connect(self.add_destination)
        self.edit_dest_btn.clicked.connect(self.edit_destination)
        self.dest_table.cellDoubleClicked.connect(lambda *_: self.edit_destination())
        self.remove_dest_btn.clicked.connect(self.remove_destination)
        self.retry_btn.clicked.connect(self._retry)
        self.password_btn.clicked.connect(self._ask_password)
        self.check_btn.clicked.connect(lambda: self.c.check_servers(force=True))
        self.fix_btn.clicked.connect(self.open_fix)
        self.quarantine_btn.clicked.connect(self.open_quarantine)
        if hasattr(self.c, "health"):
            self.c.health.connect(lambda *_: self._show_destinations_only())
        self.set_aside_btn.clicked.connect(self._set_aside)
        self.discard_btn.clicked.connect(self._discard)
        self.dest_table.itemSelectionChanged.connect(self._update_dest_actions)
        self.duplicate_btn.clicked.connect(self.duplicate)
        self.sources.currentItemChanged.connect(lambda *_: self.next_step.hide())
        self.start_btn.clicked.connect(lambda: self.c.start(self.selected()) if self.selected() else None)
        self.transmit_btn.clicked.connect(self.open_transmit)
        self.stop_sending_btn.clicked.connect(
            lambda: self.c.stop_sending(self.selected()) if self.selected() else None)
        self.guide_btn.clicked.connect(self.open_guide)
        self.resume_check.toggled.connect(self._resume_toggled)
        self.export_recording_action.triggered.connect(self.export_recording)
        self.delete_recording_action.triggered.connect(self.delete_recording)
        if hasattr(self.c, "metrics"):  # lo grabado crece: se refresca la línea de la tarjeta Fuente
            self.c.metrics.connect(lambda name, *_: self._show_recording() if name == self.selected() else None)
        self.stop_btn.clicked.connect(lambda: self.c.stop(self.selected()) if self.selected() else None)
        self.c.sources_changed.connect(self._reload)
        self.c.profiles_changed.connect(self._show)   # perfiles nuevos, renombrados o importados
        self.c.servers_changed.connect(self._show)    # nombres del catálogo en la tabla
        wmls = getattr(self.c, "wmls", None)
        if wmls is not None and hasattr(wmls, "connected"):  # el panel conectado cuenta como servidor de destino
            wmls.connected.connect(lambda *_: self._show())
            wmls.disconnected.connect(self._show)
        self.c.running_changed.connect(lambda *_: self._reload())
        self.c.frame.connect(self._on_frame)
        self.c.send_state.connect(self._on_send_state)
        self._reload()

    # ---- lista -----------------------------------------------------------------------

    def selected(self) -> str:
        item = self.sources.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else ""

    def _source(self) -> Optional[SourceConfig]:
        return self.c.source(self.selected()) if self.selected() else None

    def select(self, name: str) -> None:
        for i in range(self.sources.count()):
            if self.sources.item(i).data(Qt.ItemDataRole.UserRole) == name:
                self.sources.setCurrentRow(i)
                self._show()
                return

    def _reload(self) -> None:
        keep = self.selected()
        self.sources.blockSignals(True)
        self.sources.clear()
        for s in self.c.sources:
            running = "● " if self.c.is_running(s.name) else "○ "
            if s.profile_name:
                detail = f"{s.profile_name} → {_plural(len(s.destinations), 'destino', 'destinos')}"
            else:
                detail = "Sin transmisión (solo monitoreo)"
            item = QListWidgetItem(f"{running}{s.name}\n   {detail}")
            item.setData(Qt.ItemDataRole.UserRole, s.name)
            item.setToolTip(f"{s.name}\n{TRANSPORT_LABELS[s.kind]}")  # un nombre largo se parte en la lista
            self.sources.addItem(item)
        names = [s.name for s in self.c.sources]
        if names:  # sin señal: si no, la fila elegida dispara otro _show() completo
            self.sources.setCurrentRow(names.index(keep) if keep in names else 0)
        self.sources.blockSignals(False)
        self._show()

    # ---- detalle ----------------------------------------------------------------------

    def _show(self) -> None:
        cfg = self._source()
        self._set_visibility(cfg)
        if cfg is None:
            self._without_profile = ""
            return
        self._loading = True
        sending, running = self._fill_run_controls(cfg)
        self._fill_source_card(cfg, running)
        profile = self.c.profile(cfg.profile_name)
        self._fill_mapping_card(cfg, sending, profile)
        self._fill_channels(cfg, profile)
        self._fill_destinations(cfg)
        self._enable_content(profile)
        self._reset_tab_on_arrival(cfg, profile)
        self._loading = False

    def _set_visibility(self, cfg) -> None:
        if cfg is None:
            self.empty.refresh()
        for w in (self.tabs, self.name_label, self.badge, self.start_btn, self.stop_btn, self.duplicate_btn,
                  self.guide_btn):
            w.setVisible(cfg is not None)
        if cfg is None:
            for w in (self.transmit_btn, self.stop_sending_btn, self.missing):
                w.hide()
        for card in self.cards.values():
            card.setVisible(cfg is not None)
        self.empty.setVisible(cfg is None)

    def _fill_run_controls(self, cfg: SourceConfig) -> Tuple[bool, bool]:
        """Badge, Iniciar/Detener/Transmitir y el aviso de lo que falta. Devuelve (enviando, recibiendo)."""
        running = self.c.is_running(cfg.name)
        sending = self.c.is_sending(cfg.name) if hasattr(self.c, "is_sending") else running
        recording = self._recording_on()
        self.name_label.setText(cfg.name)
        self.badge.setText("Transmitiendo" if sending else
                           ("Recibiendo y grabando" if recording else "Recibiendo") if running else "Detenida")
        self.badge.setProperty("state", "ok" if sending else "busy" if running else "idle")
        self.badge.style().unpolish(self.badge)
        self.badge.style().polish(self.badge)
        self.start_btn.setEnabled(not running)
        self.stop_btn.setEnabled(running)
        problems = self.c.can_transmit(cfg.name) if hasattr(self.c, "can_transmit") else []
        summary = self._summary(cfg.name)
        # «Transmitir…» cuando ya recibe (monitoreo) o cuando hay algo grabado que enviar; si no, Iniciar basta.
        self.transmit_btn.setVisible(not sending and (running or bool(summary and summary.frames)))
        self.transmit_btn.setEnabled(not problems)
        self.transmit_btn.setToolTip("Transmitir · " + ("falta: " + " ".join(problems) if problems else
                                     "empieza a enviar sin cortar la recepción, desde ahora o desde lo grabado"))
        self.start_btn.setObjectName("" if self.transmit_btn.isVisible() else "Primary")
        self.start_btn.style().unpolish(self.start_btn)
        self.start_btn.style().polish(self.start_btn)
        self.stop_sending_btn.setVisible(sending)
        self.missing.setVisible(bool(problems) and not sending)
        self.missing.setText("Para transmitir falta: " + " · ".join(p.rstrip(".") for p in problems) + "."
                             + (" Mientras tanto, lo que llega se graba." if running and recording else ""))
        self.resume_check.blockSignals(True)
        self.resume_check.setChecked(cfg.resume_on_open)
        self.resume_check.blockSignals(False)
        self._show_recording()
        return sending, running

    def _fill_source_card(self, cfg: SourceConfig, running: bool) -> None:
        f = self.cards["fuente"]
        f.value.setText(TRANSPORT_LABELS[cfg.kind])
        shared = self.c.shared_with(cfg.name) if running else []
        f.detail.setText(self._address(cfg) + (f"\nComparte la conexión con {', '.join(shared)}" if shared else ""))
        f.detail.setToolTip("Una sola conexión al equipo: las transmisiones que lo leen reciben los mismos datos."
                            if shared else "")

    def _fill_mapping_card(self, cfg: SourceConfig, sending: bool, profile) -> None:
        m = self.cards["mapeo"]
        m.combo.blockSignals(True)
        m.combo.clear()
        m.combo.addItem("Sin perfil (solo monitoreo)", "")
        for p in self.c.profiles:
            m.combo.addItem(p.name, p.name)
        m.combo.setCurrentIndex(max(0, m.combo.findData(cfg.profile_name)))
        m.combo.blockSignals(False)
        m.combo.setEnabled(not sending)
        m.combo.setToolTip("Detén la transmisión para cambiar su perfil de mapeo." if sending else
                           "Perfil de mapeo: convierte los códigos WITS0 en las curvas del log")
        m.value.hide()  # el combo ya muestra el perfil
        m.detail.setText(f"Índice {profile.index_mnemonic} ({profile.index_unit or 'tiempo'}) · "
                         f"{_plural(len(profile.channels), 'curva', 'curvas')}" if profile else
                         "Elige un perfil para transmitir; sin perfil la fuente solo se monitorea.")
        m.button.setEnabled(profile is not None)

    def _enable_content(self, profile) -> None:
        for key in ("canales", "destinos"):
            self.cards[key].setEnabled(profile is not None)
        for i in range(self.tabs.count()):  # se bloquea el contenido; la barra de pestañas sigue usable
            self.tabs.widget(i).setEnabled(profile is not None)

    def _reset_tab_on_arrival(self, cfg: SourceConfig, profile) -> None:
        without = "" if profile else cfg.name
        if without and without != self._without_profile:  # solo al llegar: un refresco no cambia la pestaña
            self.tabs.setCurrentIndex(0)  # ahí está el paso siguiente
        self._without_profile = without

    # ---- grabación y transmitir ---------------------------------------------------------

    def _recording_on(self) -> bool:
        return getattr(self.c, "recording", None) is not None

    def _summary(self, name: str):
        if getattr(self.c, "recording", None) is None:
            return None
        try:
            return self.c.recording.summary(name)
        except Exception:  # grabación ilegible: la página sigue
            return None

    def _show_recording(self) -> None:
        cfg = self._source()
        if cfg is None:
            return
        summary = self._summary(cfg.name)
        has = bool(summary and summary.frames)
        self.export_recording_action.setEnabled(has)
        self.delete_recording_action.setEnabled(has)
        failed = getattr(getattr(self.c, "recorder", None), "failed", "")
        if failed:
            self.recording_label.setText(f"No se está grabando: {failed}")
            self.recording_label.setObjectName("Warning")
        elif not self._recording_on():
            self.recording_label.setText("Grabación desactivada (Configuración › Grabación WITS0).")
            self.recording_label.setObjectName("Muted")
        elif has:
            first = summary.first_at.astimezone()
            span = summary.last_at - summary.first_at
            hours, rest = divmod(int(span.total_seconds()), 3600)
            dur = f"{hours} h {rest // 60} min" if hours else f"{rest // 60} min {rest % 60} s"
            self.recording_label.setText(f"Grabado: {summary.frames:,} tramas · {dur} · desde "
                                         f"{first.strftime('%d/%m %H:%M')}".replace(",", " "))
            self.recording_label.setObjectName("Muted")
        else:
            self.recording_label.setText("Nada grabado todavía: se graba al iniciar.")
            self.recording_label.setObjectName("Muted")
        self.recording_label.style().unpolish(self.recording_label)
        self.recording_label.style().polish(self.recording_label)

    def transmit_dialog(self):
        from features.transmission.presentation.transmit_dialog import TransmitDialog
        name = self.selected()
        return TransmitDialog(self, name, self.c.recording_summary(name),
                              lambda since: self.c.backfill_count(name, since))

    def open_transmit(self) -> None:
        name = self.selected()
        if not name:
            return
        if getattr(self.c, "recording", None) is None or not self.c.recording_summary(name).frames:
            self.c.transmit(name)
            return
        dlg = self.transmit_dialog()
        if dlg.exec():
            self.c.transmit(name, since=dlg.since_value())

    def open_guide(self) -> None:
        from ui.flow_guide import FlowGuide
        FlowGuide(self).exec()

    def _resume_toggled(self, on: bool) -> None:
        cfg = self._source()
        if cfg is not None and not self._loading:
            self.c._update_source(cfg.name, resume_on_open=on)

    def export_recording(self) -> None:
        name = self.selected()
        if not name:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Exportar lo grabado", f"{name}-wits0.txt",
                                              "Texto (*.txt)")
        if path:
            n = self.c.export_recording(name, path)
            self.next_step.setText(f"Se exportaron {n:,} tramas a {path}.".replace(",", " "))
            self.next_step.show()

    def delete_recording(self) -> None:
        name = self.selected()
        if not name:
            return
        if QMessageBox.question(self, "Borrar lo grabado",
                                f"¿Borrar todo lo grabado de «{name}»? Lo que ya se envió sigue en el servidor; "
                                "lo no enviado ya no se podrá enviar.") == QMessageBox.StandardButton.Yes:
            self.c.delete_recording(name)
            self._show()

    @staticmethod
    def _address(cfg: SourceConfig) -> str:
        if cfg.kind == TransportKind.SERIAL:
            speed = "velocidad automática" if cfg.auto_baud else f"{cfg.baudrate} {cfg.bytesize}{cfg.parity}{cfg.stopbits}"
            return f"{cfg.serial_port} · {speed}"
        if cfg.kind == TransportKind.TCP_CLIENT:
            return f"{cfg.host}:{cfg.port}"
        return f"Escucha en {cfg.bind_host}:{cfg.port}"

    # ---- canales ----------------------------------------------------------------------

    def _fill_channels(self, cfg: SourceConfig, profile) -> None:
        self.channel_table.setVisible(profile is not None)
        self.no_profile.setVisible(profile is None)
        if self._own_channel_change:  # el cambio salió de esta tabla: ya muestra lo que se guardó
            self._update_channel_summary(cfg, profile)
            return
        with bulk_update(self.channel_table):
            self._fill_channel_rows(cfg, profile)
        self._update_channel_summary(cfg, profile)

    def _fill_channel_rows(self, cfg: SourceConfig, profile) -> None:
        t = self.channel_table
        t.blockSignals(True)
        rows = []
        if profile:
            rows.append((profile.index_code, profile.index_mnemonic, profile.index_unit or "", True))
            chosen = set(cfg.channels) if cfg.channels else None
            for ch in profile.channels:  # todos, también los que el perfil trae deshabilitados
                on = (ch.enabled if chosen is None else ch.mnemonic in chosen)
                rows.append((ch.code, ch.mnemonic, ch.unit, on))
        t.setRowCount(len(rows))
        frame = self.c.last_frame(cfg.name)
        routes = {r.code: r for r in cfg.routes}
        for r, (code, mnemonic, unit, on) in enumerate(rows):
            physical = cfg.physical(code)
            check = QTableWidgetItem()
            check.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            check.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
            if r == 0:  # la curva índice siempre va
                check.setFlags(Qt.ItemFlag.ItemIsUserCheckable)
                check.setToolTip("La curva índice siempre se transmite.")
            t.setItem(r, COL_SEND, check)
            for c, v in ((COL_CODE, code), (COL_MNEM, mnemonic), (COL_UNIT, unit),
                         (COL_VALUE, frame.get(physical, "—"))):
                item = numeric_item(v) if c == COL_VALUE else QTableWidgetItem(v)
                item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                t.setItem(r, c, item)
            t.item(r, COL_CODE).setToolTip(describe_code(code))
            route = routes.get(code)
            phys = QTableWidgetItem(f"⇄ {physical}" if route else physical)
            phys.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            phys.setData(Qt.ItemDataRole.UserRole, physical)
            if route:
                extra = f" en {route.from_unit}, convertido a {unit}" if route.from_unit else ""
                phys.setToolTip(f"Re-enrutado: {mnemonic} ({code} en el perfil) se lee del código {physical}{extra}.\n"
                                + describe_code(physical))
            else:
                phys.setToolTip(f"Se lee de su código del perfil, {code}.")
            t.setItem(r, COL_PHYS, phys)
            trend = QTableWidgetItem()
            trend.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            trend.setData(Qt.ItemDataRole.UserRole, self.trend.values(cfg.name, physical))
            trend.setToolTip(self.trend.summary(cfg.name, physical))
            t.setItem(r, COL_TREND, trend)
        t.blockSignals(False)

    def _checked(self) -> List[str]:
        t = self.channel_table
        return [t.item(r, COL_MNEM).text() for r in range(1, t.rowCount())
                if t.item(r, COL_SEND).checkState() == Qt.CheckState.Checked]

    def _update_channel_summary(self, cfg: SourceConfig, profile) -> None:
        card = self.cards["canales"]
        if not profile:
            card.value.setText("—")
            card.detail.setText("Sin perfil")
            self.channel_warning.hide()
            return
        total, on = len(profile.channels), len(self._checked())
        card.value.setText(f"{on} de {total} canales")
        card.detail.setText(f"Más la curva índice {profile.index_mnemonic}.")
        selected = set(self._checked())
        conflicts = [f"«{d.name}» ({', '.join(x for x in d.channels if x not in selected)})"
                     for d in cfg.destinations if d.channels and any(x not in selected for x in d.channels)]
        self.channel_warning.setText("Estos destinos tienen canales propios que la transmisión ya no envía: "
                                     + "; ".join(conflicts) + ". Revísalos en Destinos." if conflicts else "")
        self.channel_warning.setVisible(bool(conflicts))

    def _save_channels(self) -> None:
        cfg = self._source()
        profile = self.c.profile(cfg.profile_name) if cfg else None
        if not cfg or not profile:
            return
        checked = self._checked()
        if not checked:  # vacío significa «todos»: sin ningún canal no se guarda, se avisa
            self._update_channel_summary(cfg, profile)
            self.channel_warning.setText("Marca al menos un canal: la transmisión no puede enviar solo el índice.")
            self.channel_warning.show()
            return
        default = {ch.mnemonic for ch in profile.channels if ch.enabled}  # D6: lo que marca el perfil por defecto
        channels = [] if set(checked) == default else checked
        self._own_channel_change = True
        try:
            self._note(self.c.set_channels(cfg.name, channels))
        finally:
            self._own_channel_change = False

    def _channel_toggled(self, item: QTableWidgetItem) -> None:
        if self._loading or item.column() != 0:
            return
        self._save_channels()

    def _set_all(self, on) -> None:
        t = self.channel_table
        t.blockSignals(True)
        for r in range(1, t.rowCount()):
            physical = t.item(r, COL_PHYS).data(Qt.ItemDataRole.UserRole)
            t.item(r, COL_SEND).setCheckState(Qt.CheckState.Checked if on(physical) else Qt.CheckState.Unchecked)
        t.blockSignals(False)
        self._save_channels()

    def check_all(self) -> None:
        self._set_all(lambda code: True)

    def check_none(self) -> None:
        self._set_all(lambda code: False)

    def check_with_data(self) -> None:
        """Canales con algún valor real en las últimas tramas; los que solo traen nulos (-999.25) no."""
        name = self.selected()
        frame = self.c.last_frame(name)
        self._set_all(lambda code: wits_value(frame.get(code)) is not None or self.trend.has_values(name, code))

    def set_checked(self, mnemonic: str, on: bool) -> None:
        t = self.channel_table
        for r in range(1, t.rowCount()):
            if t.item(r, COL_MNEM).text() == mnemonic:
                t.item(r, COL_SEND).setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)

    def _on_frame(self, name: str, frame: dict) -> None:
        self.trend.add(name, frame)
        if name != self.selected():
            return
        t = self.channel_table
        with bulk_update(t):
            for r in range(t.rowCount()):
                code = t.item(r, COL_PHYS).data(Qt.ItemDataRole.UserRole)  # el valor llega por el código físico
                if code in frame:
                    t.item(r, COL_VALUE).setText(frame[code])
                    t.item(r, COL_TREND).setData(Qt.ItemDataRole.UserRole, self.trend.values(name, code))
                    t.item(r, COL_TREND).setToolTip(self.trend.summary(name, code))

    # ---- re-enrutamiento físico -------------------------------------------------------

    def _selected_codes(self) -> List[str]:
        t = self.channel_table
        rows = sorted({i.row() for i in t.selectionModel().selectedRows()})
        return [t.item(r, COL_CODE).text() for r in rows]

    def _update_route_buttons(self) -> None:
        cfg = self._source()
        codes = self._selected_codes()
        routed_codes = {r.code for r in cfg.routes} if cfg else set()
        self.route_btn.setEnabled(bool(codes) and bool(cfg and cfg.profile_name))
        self.unroute_btn.setEnabled(any(c in routed_codes for c in codes))

    def route_dialog(self) -> Optional[RouteDialog]:
        """Diálogo para los canales seleccionados (sin mostrarlo)."""
        cfg = self._source()
        profile = self.c.profile(cfg.profile_name) if cfg else None
        codes = self._selected_codes()
        if not cfg or not profile or not codes:
            return None
        current = {r.code: r for r in cfg.routes}
        units = {c.code: c.unit for c in profile.channels}
        names = {c.code: c.mnemonic for c in profile.channels}
        units[profile.index_code], names[profile.index_code] = profile.index_unit, profile.index_mnemonic
        rows = [(code, names.get(code, ""), units.get(code, ""), current.get(code)) for code in codes]
        others = [r for r in cfg.routes if r.code not in codes]
        frame = self.c.last_frame(cfg.name)

        def validate(chosen):
            return route_problems(profile, others + chosen, previous=cfg.routes, gate=self.c.gate,
                                  frame=frame or None)

        return RouteDialog(rows, live_candidates(profile, cfg.routes, frame), validate,
                           index_code=profile.index_code, frame=frame, parent=self)

    def open_route_dialog(self) -> None:
        dlg = self.route_dialog()
        if dlg is not None and dlg.exec() == RouteDialog.DialogCode.Accepted:
            self.apply_route_dialog(dlg)

    def apply_route_dialog(self, dlg: RouteDialog) -> None:
        cfg = self._source()
        keep = [r for r in cfg.routes if r.code not in dlg.codes()]
        self._save_routes(keep + dlg.routes())

    def clear_routes(self) -> None:
        cfg = self._source()
        if not cfg:
            return
        codes = set(self._selected_codes())
        self._save_routes([r for r in cfg.routes if r.code not in codes])

    def _save_routes(self, routes) -> None:
        cfg = self._source()
        try:
            text = self.c.set_routes(cfg.name, routes)
        except ValueError as exc:
            self.route_note.setObjectName("Error")
            text = str(exc)
        else:
            self.route_note.setObjectName("Warning" if "Atención" in text else "Muted")
        self.route_note.style().unpolish(self.route_note)
        self.route_note.style().polish(self.route_note)
        self.route_note.setText(text)
        self.route_note.show()
        cfg = self._source()
        self._fill_channels(cfg, self.c.profile(cfg.profile_name))
        self._update_route_buttons()

    def channel_menu(self) -> QMenu:
        menu = QMenu(self)
        menu.addAction(self.route_btn.icon(), "Re-enrutar…", self.open_route_dialog).setEnabled(self.route_btn.isEnabled())
        menu.addAction(self.unroute_btn.icon(), "Quitar re-enrutamiento", self.clear_routes).setEnabled(
            self.unroute_btn.isEnabled())
        return menu

    # ---- perfil -----------------------------------------------------------------------

    def _profile_changed(self) -> None:
        cfg = self._source()
        if self._loading or not cfg:
            return
        profile = self.cards["mapeo"].combo.currentData() or ""
        if profile != cfg.profile_name:
            # Otro perfil tiene otras curvas: la selección de canales vuelve a «todos».
            if self.c.is_sending(cfg.name):  # el selector está deshabilitado; por si acaso
                self._show()
                return
            self._note(self.c._update_source(cfg.name, profile_name=profile, channels=[]))

    def _note(self, applies_on_restart: bool) -> None:
        self.applies_note.setText("La fuente está recibiendo: los cambios aplican al detenerla y volver a iniciarla.")
        self.applies_note.setVisible(applies_on_restart)

    # ---- destinos ---------------------------------------------------------------------

    def _fill_destinations(self, cfg: SourceConfig) -> None:
        live = {d["name"]: d for d in self._live.get(cfg.name, [])}
        profile = self.c.profile(cfg.profile_name)
        total = len(profile.channels) if profile else 0
        with bulk_update(self.dest_table):
            self._fill_destination_rows(cfg, live, profile, total)

    def _fill_destination_rows(self, cfg: SourceConfig, live, profile, total) -> None:
        t = self.dest_table
        keep = t.currentRow()
        t.setRowCount(len(cfg.destinations))
        states = []
        for r, d in enumerate(cfg.destinations):
            row = self._destination_row(cfg, d, live.get(d.name, {}), profile, total)
            states.append(row.state)
            self._write_destination_row(t, r, row)
        if 0 <= keep < t.rowCount():
            t.selectRow(keep)
        self._fill_destination_card(cfg, states)
        self._update_dest_actions()

    def _destination_row(self, cfg: SourceConfig, d, s: dict, profile, total) -> "_DestRow":
        state = s.get("state") or ("stopped" if d.enabled else "paused")
        text, color = _DEST_STATE.get(state, (state, ""))
        missing = d.errors(profile) if profile and not s else []
        if missing:  # configuración incompleta (p. ej. copia sin log): se dice qué falta
            text, color = "Incompleto: " + missing[0].rstrip("."), "warning_text"
        channels = effective_channels(cfg, d, profile) if profile else []
        where = " › ".join([d.well, d.wellbore, d.log_name or d.log])
        full = _queue_text(s) if s else self._stored(cfg, d)
        queued = full.split(" · desde")[0]  # compacto en la tabla; la hora va en el tooltip
        key = "" if d.use_panel_connection else d.server
        health = self.c.health_of(key) if hasattr(self.c, "health_of") else None
        server = "● " + (d.server or d.server_label() if not d.use_panel_connection else "Panel Servidor WMLS")
        skipped = not_sent(s)
        sent = "—" if s.get("sent_rows") is None else str(s["sent_rows"])
        review = str(review_count(s)) if s else "—"
        skipped_text = str(skipped) if s else "—"
        cells = [d.name, text, sent, review, skipped_text, queued,
                 f"{len(channels)}/{total}" + (" · propios" if d.channels else ""), server, where]
        tips = self._destination_tips(d, s, missing, text, full, health)
        return _DestRow(state, cells, tips, color, health)

    @staticmethod
    def _destination_tips(d, s: dict, missing, text: str, full: str, health) -> Dict[int, str]:
        return {COL_DEST_WHERE: f"Pozo {d.well} › wellbore {d.wellbore} › log {d.log}" + (f" «{d.log_name}»" if d.log_name else ""),
                COL_DEST_STATE: s.get("message") or (" ".join(missing) if missing else text),
                COL_DEST_SENT: f"Último índice enviado: {s.get('last_index') or '—'}"
                               + (f"\nLog de repaso: {s['review_error']}" if s.get("review_error") else ""),
                COL_DEST_REVIEW: not_sent_text(s) or "Sin filas al repaso",
                COL_DEST_SKIPPED: (f"{'Repaso' if s.get('review_log') else 'No enviadas'}: {not_sent_text(s)}"
                                   if not_sent_text(s) else "Todas las filas llegaron a su destino"),
                COL_DEST_QUEUE: full + (f" · {s['quarantined']} filas en cuarentena" if s.get("quarantined") else ""),
                COL_DEST_SERVER: (f"{health.label()}" + (f" · {health.message}" if health.message else "")
                                  + (f" · comprobado a las {health.checked_at}" if health.checked_at else ""))
                if health else ""}

    def _write_destination_row(self, t, r: int, row: "_DestRow") -> None:
        for c, v in enumerate(row.cells):
            item = numeric_item(v) if c in _DEST_NUMERIC else QTableWidgetItem(v)
            item.setToolTip(row.tips.get(c, v))
            if c == COL_DEST_SERVER and row.health is not None:
                item.setForeground(QColor(getattr(self._palette(), HEALTH_COLORS[row.health.state])))
            if c == _STATE_COL:
                item.setData(Qt.ItemDataRole.UserRole, row.state)
                if row.color:
                    item.setForeground(QColor(getattr(self._palette(), row.color)))
            t.setItem(r, c, item)

    def _fill_destination_card(self, cfg: SourceConfig, states: List[str]) -> None:
        card = self.cards["destinos"]
        card.value.setText(_plural(len(cfg.destinations), "destino", "destinos"))
        problems = sum(1 for s in states if s in ("auth", "data_error", "waiting"))
        servers = {"" if d.use_panel_connection else d.server for d in cfg.destinations}
        online = [self.c.health_of(x).state for x in servers] if hasattr(self.c, "health_of") else []
        up = sum(1 for x in online if x == "online")
        down = sum(1 for x in online if x not in ("online", "unknown"))
        reach = " · ".join(t for t in (f"{up} en línea" if up else "", f"{down} sin conexión" if down else "") if t)
        status = ("Sin destinos: agrega uno para transmitir." if not cfg.destinations else
                  f"{problems} con problemas" if problems else
                  "Todos al día" if self.c.is_running(cfg.name) else "Detenidos")
        card.detail.setText(status + (f"\nServidores: {reach}" if reach else ""))

    def _show_destinations_only(self) -> None:
        cfg = self._source()
        if cfg:
            self._fill_destinations(cfg)

    def _stored(self, cfg: SourceConfig, d) -> str:
        spool = getattr(self.c, "spool", None)
        if spool is None:
            return "—"
        q = spool.summary(self.c.queue_key(cfg.name, d))
        return _queue_text({"queued_rows": q.rows, "queued_bytes": q.bytes, "oldest": q.oldest})

    @staticmethod
    def _palette():
        from PySide6.QtWidgets import QApplication

        from ui.styles.tokens import palette_named
        return palette_named(QApplication.instance().property("theme_name") or "dark")

    def _on_send_state(self, name: str, state: dict) -> None:
        self._live[name] = state.get("destinations", [])
        cfg = self._source()
        if cfg and cfg.name == name:
            self._fill_destinations(cfg)

    def _current_destination(self):
        cfg = self._source()
        row = self.dest_table.currentRow()
        return cfg.destinations[row] if cfg and 0 <= row < len(cfg.destinations) else None

    def _update_dest_actions(self) -> None:
        dest = self._current_destination()
        for b in (self.edit_dest_btn, self.remove_dest_btn):
            b.setEnabled(dest is not None)
        item = self.dest_table.item(self.dest_table.currentRow(), _STATE_COL) if dest else None
        state = item.data(Qt.ItemDataRole.UserRole) if item else ""
        running = self.c.is_running(self.selected())
        self.retry_btn.setEnabled(running and state in ("auth", "data_error", "waiting"))
        self.password_btn.setEnabled(dest is not None and not dest.use_panel_connection)
        quarantined = self._quarantined(dest) if dest else 0
        self.quarantine_btn.setText(f"Cuarentena ({quarantined})" if quarantined else "Cuarentena")
        self.quarantine_btn.setEnabled(bool(quarantined) and self.fixer is not None)
        # La barra muestra el destino rechazado elegido o, si no hay, el primero rechazado: se ve sin buscarlo.
        self._rejected = None
        if running:
            rows = range(self.dest_table.rowCount())
            states = {r: self.dest_table.item(r, _STATE_COL).data(Qt.ItemDataRole.UserRole) for r in rows}
            pick = self.dest_table.currentRow() if states.get(self.dest_table.currentRow()) == "data_error" else \
                next((r for r, st in states.items() if st == "data_error"), None)
            cfg = self._source()
            if pick is not None and cfg and pick < len(cfg.destinations):
                self._rejected = cfg.destinations[pick]
                tip = self.dest_table.item(pick, _STATE_COL).toolTip()
                code = re.search(r"código (-?\d+)", tip)
                self.rejection_text.setText(  # una línea: el detalle completo va en el tooltip
                    f"«{self._rejected.name}» rechazó un lote" + (f" (error {code.group(1)})" if code else "")
                    + "; lo demás espera en la cola.")
                self.rejection_text.setToolTip(tip)
        self.rejection_bar.setVisible(self._rejected is not None)
        self.fix_btn.setVisible(self.fixer is not None)

    def _editor(self, dest=None):
        from features.transmission.presentation.destination_editor import DestinationEditor
        return DestinationEditor(self, self.c, self._source(), dest)

    def add_destination(self) -> None:
        cfg = self._source()
        if not cfg or not cfg.profile_name:
            return
        dlg = self._editor()
        if dlg.exec():
            dest = dlg.destination()
            self.c.config.settings.last_server = dest.server  # se propone en el siguiente destino (se guarda abajo)
            self._note(self.c.set_destinations(cfg.name, [*cfg.destinations, dest]))
            self.tabs.setCurrentIndex(1)

    def edit_destination(self) -> None:
        cfg, dest = self._source(), self._current_destination()
        if not cfg or dest is None:
            return
        dlg = self._editor(dest)
        if dlg.exec():
            new = dlg.destination()
            self._note(self.c.set_destinations(cfg.name, [new if d is dest else d for d in cfg.destinations]))

    def remove_destination(self) -> None:
        cfg, dest = self._source(), self._current_destination()
        if not cfg or dest is None:
            return
        queued = self.c.queued(cfg.name, dest.name)
        text = f"¿Quitar el destino «{dest.name}» de esta transmisión?"
        if queued:
            text += (f"\n\nTiene {queued:,} filas en cola sin enviar; se descartarán y quedará registrado en "
                     "Auditoría.").replace(",", " ")
        if QMessageBox.question(self, "Quitar destino", text) != QMessageBox.StandardButton.Yes:
            return
        if queued:
            self.c.discard_queue(cfg.name, dest.name)
        self._note(self.c.set_destinations(cfg.name, [d for d in cfg.destinations if d is not dest]))

    def _quarantined(self, dest) -> int:
        spool = getattr(self.c, "spool", None)
        cfg = self._source()
        return spool.summary(self.c.queue_key(cfg.name, dest)).quarantined_rows if spool and cfg else 0

    def open_fix(self):
        from features.error_fixes.presentation.queue_dialogs import RejectedBatchDialog
        if self._rejected is None or self.fixer is None:
            return None
        dlg = RejectedBatchDialog(self, self.fixer, self.selected(), self._rejected.name)
        dlg.open()
        return dlg

    def open_quarantine(self):
        from features.error_fixes.presentation.queue_dialogs import QuarantineDialog
        dest = self._current_destination()
        if dest is None or self.fixer is None:
            return None
        dlg = QuarantineDialog(self, self.fixer, self.selected(), dest.name)
        dlg.finished.connect(lambda *_: self._show_destinations_only())
        dlg.open()
        return dlg

    def _ask_password(self) -> None:
        from features.wits0_ingestion.presentation.sources_panel import PasswordDialog
        dest = self._current_destination()
        if dest is None or dest.use_panel_connection:
            return
        dlg = PasswordDialog(self, dest)
        if dlg.exec():
            self.c.set_password(dest, dlg.password.text(), dlg.remember.isChecked())
            if self.c.is_running(self.selected()):
                self.c.retry_destination(self.selected(), dest.name)

    def _retry(self) -> None:
        dest = self._current_destination()
        if dest:
            self.c.retry_destination(self.selected(), dest.name)

    def _set_aside(self) -> None:
        dest = self._rejected
        if dest:
            self.c.set_aside(self.selected(), dest.name)

    def _discard(self) -> None:
        dest = self._rejected
        if dest and QMessageBox.question(
                self, "Descartar lote",
                f"¿Descartar el lote rechazado de «{dest.name}»? Esas filas no se enviarán y quedará registrado "
                "en Auditoría.") == QMessageBox.StandardButton.Yes:
            self.c.discard_next(self.selected(), dest.name)

    # ---- fuente -----------------------------------------------------------------------

    def _source_dialog(self, cfg=None):
        from features.wits0_ingestion.adapters.serial_tools import serial_ports
        from features.wits0_ingestion.presentation.sources_panel import SourceDialog
        return SourceDialog(self, [p.name for p in self.c.profiles], cfg,
                            [s.name for s in self.c.sources if not cfg or s.name != cfg.name],
                            gate=self.c.gate, profile_lookup=self.c.profile, link_tester=self.c.test_link,
                            port_lister=serial_ports, serial_detector=self.c.detect_serial, connection_only=True)

    def duplicate(self) -> None:
        from PySide6.QtWidgets import QInputDialog
        cfg = self._source()
        if not cfg:
            return
        name, ok = QInputDialog.getText(self, "Duplicar transmisión", "Nombre de la fuente nueva",
                                        text=self.c.suggest_copy_name(cfg.name))
        if not ok:
            return
        try:
            copy = self.c.duplicate_source(cfg.name, name)
        except ValueError as exc:
            QMessageBox.warning(self, "Duplicar transmisión", str(exc))
            return
        self.select(copy.name)
        if copy.profile_name:  # sin perfil se queda en Canales, con el paso siguiente
            self.tabs.setCurrentIndex(1)
        steps = ["Elige un log nuevo para cada destino (Editar… › Elegir en el servidor…)"] if copy.destinations else []
        steps.append("revisa la conexión si los dos equipos no deben usar la misma dirección o puerto")
        self.next_step.setText(f"«{copy.name}» se creó como copia de «{cfg.name}». " + "; ".join(steps) + ".")
        self.next_step.show()

    def _new_source(self) -> None:
        dlg = self._source_dialog()
        if dlg.exec():
            cfg = dlg.config()
            if not cfg.profile_name and len(self.c.profiles) == 1:
                cfg.profile_name = self.c.profiles[0].name  # un solo perfil: la fuente nueva lo toma
            self.c.save_source(cfg)
            self.select(cfg.name)

    def _edit_connection(self) -> None:
        cfg = self._source()
        if not cfg:
            return
        if self.c.is_running(cfg.name):
            QMessageBox.information(self, "Editar conexión", "Detén la fuente antes de cambiar su conexión.")
            return
        dlg = self._source_dialog(cfg)
        if dlg.exec():
            new = dlg.config()
            self.c.save_source(new, previous_name=cfg.name)
            self.select(new.name)

    # ---- tarjetas que se acomodan --------------------------------------------------------

    def _card_need(self) -> int:
        """Ancho mínimo de una tarjeta: su botón completo más márgenes."""
        widths = [c.button.sizeHint().width() for c in self.cards.values() if c.button is not None]
        return max(widths + [160]) + 32

    def _reflow_cards(self) -> None:
        host = self.cards["fuente"].parentWidget()
        if host is None or host.width() <= 0:
            return
        # El ancho que se ve, no el del contenido: el contenido ya ensanchado pediría cuatro columnas y no encogería.
        width = self.detail_scroll.viewport().width()
        cols = 4 if width >= 4 * self._card_need() + 3 * self.card_grid.spacing() else 2
        if cols == self._card_cols:
            return
        self._card_cols = cols
        for i, card in enumerate(self.cards.values()):
            self.card_grid.removeWidget(card)
        for c in range(4):
            self.card_grid.setColumnStretch(c, 0)
        for i, card in enumerate(self.cards.values()):
            self.card_grid.addWidget(card, i // cols, i % cols)
        for c in range(cols):
            self.card_grid.setColumnStretch(c, 1)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._reflow_cards()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if obj is self.detail_scroll.viewport() and event.type() == QEvent.Type.Resize:
            self._reflow_cards()
        return super().eventFilter(obj, event)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._reflow_cards()

