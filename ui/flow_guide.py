"""
Guía del flujo de trabajo: se muestra una vez después de instalar y se vuelve a abrir con «?» en Transmisión.

Dos caminos para llegar a transmitir:
- Recibir primero: los datos WITS0 llegan sin unidad y sin mapear; se graban mientras se arma el perfil.
- Configurar primero: con el servicio ya conocido, se deja todo listo y se inicia.
"""
from typing import List, Optional, Tuple

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

Step = Tuple[str, str, str]  # título, dónde, qué hace

RECEIVE_FIRST: List[Step] = [
    ("Fuente WITS0", "Transmisión › Nueva fuente…",
     "La conexión con el equipo de campo (TCP, UDP o serie). Pulsa Iniciar: empieza a recibir y todo lo que "
     "llega se graba en este equipo, sin mapear."),
    ("Perfil de mapeo", "Primeros pasos › Crear perfil…",
     "El asistente propone los canales con lo que está llegando. Indica en qué unidad registrar cada canal; "
     "convertir es opcional y solo entre unidades de la misma magnitud."),
    ("Servidor y destino", "Transmisión › Destinos › Agregar…",
     "Servidor, cuenta y contraseña; luego pozo, wellbore y log (o crea el log desde ahí)."),
    ("Transmitir", "Transmisión › Transmitir…",
     "Elige «solo desde ahora» o «también lo grabado desde [hora]»: primero se envía lo grabado, en orden, y "
     "después lo que va llegando, sin cortar la recepción."),
]

CONFIGURE_FIRST: List[Step] = [
    ("Servidor", "Configuración › Servidores de destino",
     "Agrega el servidor con su cuenta y su contraseña (se guarda cifrada)."),
    ("Perfil de mapeo", "Mapeo de canales › Asistente…",
     "Desde una plantilla del servicio (perforación, lodos, cementación…)."),
    ("Fuente y destino", "Transmisión › Nueva fuente… y Destinos",
     "Con un solo perfil, la fuente lo toma sola; el destino propone el nombre y el servidor."),
    ("Iniciar", "Transmisión › Iniciar",
     "Recibe, graba y transmite a la vez."),
]

ALWAYS = ("Siempre: lo que el log de profundidad no acepta (repaso o sin profundidad) va a un log por tiempo "
          "«…-repaso»; si el servidor no responde, las filas esperan en la cola en disco; y si la app se cierra o "
          "el equipo se reinicia, las transmisiones en marcha se reanudan al abrir.")


def _column(title: str, subtitle: str, steps: List[Step]) -> QFrame:
    box = QFrame()
    box.setObjectName("Surface")
    lay = QVBoxLayout(box)
    lay.setContentsMargins(16, 14, 16, 14)
    head = QLabel(title)
    head.setObjectName("Subtitle")
    lay.addWidget(head)
    sub = QLabel(subtitle)
    sub.setObjectName("Muted")
    sub.setWordWrap(True)
    lay.addWidget(sub)
    grid = QGridLayout()
    grid.setHorizontalSpacing(10)
    grid.setVerticalSpacing(10)
    for r, (name, where, what) in enumerate(steps):
        number = QLabel(str(r + 1))
        number.setObjectName("SectionTitle")
        grid.addWidget(number, r, 0, Qt.AlignmentFlag.AlignTop)
        text = QLabel(f"<b>{name}</b> · <span>{where}</span><br>{what}")
        text.setWordWrap(True)
        text.setTextFormat(Qt.TextFormat.RichText)
        grid.addWidget(text, r, 1)
    grid.setColumnStretch(1, 1)
    lay.addLayout(grid)
    lay.addStretch(1)
    return box


class FlowGuide(QDialog):
    def __init__(self, parent: Optional[QWidget] = None, *, first_time: bool = False) -> None:
        super().__init__(parent)
        self.setWindowTitle("Cómo transmitir")
        self.setMinimumSize(720, 480)
        root = QVBoxLayout(self)
        title = QLabel("Cómo llegar a transmitir")
        title.setObjectName("Title")
        root.addWidget(title)
        intro = QLabel("Los datos WITS0 llegan como códigos sin unidad. El perfil de mapeo dice qué curva es cada "
                       "código y en qué unidad se registra. Hay dos caminos; puedes mezclar los pasos.")
        intro.setWordWrap(True)
        root.addWidget(intro)
        # Cada columna con su propia barra: el texto de una no queda cortado por la otra.
        cols = QHBoxLayout()
        cols.setContentsMargins(0, 0, 0, 0)
        self.receive_first = _column("Recibir primero", "Cuando el equipo ya transmite y aún no tienes el mapeo.",
                                     RECEIVE_FIRST)
        self.configure_first = _column("Configurar primero", "Cuando ya conoces el servicio y el servidor.",
                                       CONFIGURE_FIRST)
        for column in (self.receive_first, self.configure_first):
            area = QScrollArea()
            area.setWidgetResizable(True)
            area.setFrameShape(QScrollArea.Shape.NoFrame)
            area.setWidget(column)
            cols.addWidget(area, 1)
        root.addLayout(cols, 1)
        always = QLabel(ALWAYS)
        always.setObjectName("Muted")
        always.setWordWrap(True)
        root.addWidget(always)
        bar = QHBoxLayout()
        self.dont_show = QCheckBox("No volver a mostrar al abrir")
        self.dont_show.setChecked(True)
        self.dont_show.setVisible(first_time)
        bar.addWidget(self.dont_show, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText("Entendido")
        buttons.rejected.connect(self.accept)
        buttons.accepted.connect(self.accept)
        bar.addWidget(buttons)
        root.addLayout(bar)
