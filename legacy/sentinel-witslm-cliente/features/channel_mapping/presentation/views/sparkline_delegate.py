"""
features/channel_mapping/presentation/views/sparkline_delegate.py
Delegado de micrográficas vectoriales (Sparklines) para telemetría en tiempo real.
Integra reactividad dinámica con la paleta Industrial Slate, visualización de offset
y alternancia fluida entre curva poligonal y lectura numérica.
"""
from typing import List
from PySide6.QtWidgets import QStyledItemDelegate, QStyleOptionViewItem, QStyle
from PySide6.QtCore import Qt, QModelIndex, QPointF
from PySide6.QtGui import QPainter, QPen, QColor, QBrush, QPolygonF, QFont

from ui.styles.theme_manager import ThemeManager


class SparklineDelegate(QStyledItemDelegate):
    """Renderiza curvas vectoriales continuas o lecturas numéricas instantáneas."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._theme = ThemeManager()

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex):
        painter.save()
        try:
            painter.setRenderHint(QPainter.Antialiasing)
            tokens = self._theme.tokens

            # 1. Fondo de celda respetando selección y offset activo
            is_selected = bool(option.state & QStyle.State_Selected)
            has_offset = bool(index.data(Qt.UserRole + 6))
            offset_val = float(index.data(Qt.UserRole + 5) or 0.0)

            if is_selected:
                bg_color = QColor(tokens.accent_primary)
            elif has_offset:
                # Fondo sutil con matiz oliva/elevado para destacar canal calibrado
                bg_color = QColor(tokens.bg_elevated)
            else:
                bg_color = QColor(tokens.bg_surface)

            painter.fillRect(option.rect, QBrush(bg_color))

            raw_history = index.data(Qt.UserRole)
            show_numeric = bool(index.data(Qt.UserRole + 1))
            uom_str = str(index.data(Qt.UserRole + 3) or "").strip()

            # Sin datos de telemetría disponibles
            if not raw_history or not isinstance(raw_history, (list, tuple)) or len(raw_history) == 0:
                painter.setPen(QColor(tokens.text_disabled))
                painter.drawText(option.rect, Qt.AlignCenter, "--")
                return

            latest_val = raw_history[-1]

            # 2. Modo Lectura Numérica Instantánea (alternado por el operador)
            if show_numeric:
                painter.setPen(QColor(tokens.semantic_success if not is_selected else "#FFFFFF"))
                font_num = painter.font()
                font_num.setBold(True)
                painter.setFont(font_num)

                delta_str = f" [Δ{offset_val:+.2f}]" if has_offset else ""
                display_str = f"{latest_val:.4f} {uom_str}{delta_str}".strip()
                painter.drawText(
                    option.rect.adjusted(6, 0, -8, 0),
                    Qt.AlignRight | Qt.AlignVCenter,
                    display_str
                )
                return

            # 3. Modo Micrográfica Vectorial (Sparkline)
            pts = [float(v) for v in raw_history if isinstance(v, (int, float))]
            if len(pts) < 2:
                painter.setPen(QColor(tokens.text_primary))
                painter.drawText(option.rect, Qt.AlignCenter, f"{latest_val:.2f}")
                return

            min_v, max_v = min(pts), max(pts)
            span = max_v - min_v if max_v != min_v else 1.0

            r = option.rect.adjusted(8, 5, -8, -5)
            step_x = r.width() / (len(pts) - 1)

            poly_pts: List[QPointF] = []
            for i, val in enumerate(pts):
                x = r.left() + i * step_x
                y = r.bottom() - (((val - min_v) / span) * r.height())
                poly_pts.append(QPointF(x, y))

            # Trazado de la curva continua
            line_color = QColor(tokens.border_focus if not is_selected else "#FFFFFF")
            painter.setPen(QPen(line_color, 1.5))
            painter.drawPolyline(QPolygonF(poly_pts))

            # Nodo terminal indicador del último valor recibido
            painter.setBrush(QBrush(QColor(tokens.semantic_success)))
            painter.setPen(Qt.NoPen)
            painter.drawEllipse(poly_pts[-1], 2.5, 2.5)

            # Insignia de Offset en la esquina del gráfico
            if has_offset:
                font_delta = QFont(painter.font().family(), 8)
                font_delta.setBold(True)
                painter.setFont(font_delta)
                painter.setPen(QColor(tokens.semantic_warning))
                painter.drawText(
                    option.rect.adjusted(4, 2, -4, 0),
                    Qt.AlignTop | Qt.AlignLeft,
                    f"Δ{offset_val:+.2f}"
                )

        finally:
            painter.restore()