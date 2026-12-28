"""Visualizador de páginas PDF com destaque de detecções, zoom e desenho de região manual."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPaintEvent, QPen, QPixmap
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from anonimizador.config.settings import AppSettings
from anonimizador.domain.detection import BoundingBox, Detection
from anonimizador.services.pdf_service import PdfService


class _PageCanvas(QWidget):
    """Canvas que desenha a página renderizada, os destaques e a seleção manual por arrasto."""

    manual_box_drawn = Signal(object)  # BoundingBox em coordenadas PDF

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._pixmap: QPixmap | None = None
        self._page_width_pt: float = 595.0
        self._page_height_pt: float = 842.0
        self._zoom: float = 1.0
        self._detections: list[Detection] = []
        self._focused_detection_id: str | None = None
        self._manual_mode: bool = False
        self._drag_origin: QPointF | None = None
        self._drag_current: QPointF | None = None
        self.setMouseTracking(True)

    def set_page_pixmap(
        self,
        pixmap: QPixmap,
        page_width_pt: float,
        page_height_pt: float,
    ) -> None:
        self._pixmap = pixmap
        self._page_width_pt = max(1.0, page_width_pt)
        self._page_height_pt = max(1.0, page_height_pt)
        self._update_canvas_size()
        self.update()

    def set_zoom(self, zoom: float) -> None:
        self._zoom = max(0.4, min(3.0, zoom))
        self._update_canvas_size()
        self.update()

    def set_detections(
        self,
        detections: list[Detection],
        focused_id: str | None = None,
    ) -> None:
        self._detections = detections
        self._focused_detection_id = focused_id
        self.update()

    def set_manual_mode(self, enabled: bool) -> None:
        self._manual_mode = enabled
        self._drag_origin = None
        self._drag_current = None
        self.setCursor(Qt.CursorShape.CrossCursor if enabled else Qt.CursorShape.ArrowCursor)
        self.update()

    def clear_page(self) -> None:
        self._pixmap = None
        self._detections = []
        self._focused_detection_id = None
        self._drag_origin = None
        self._drag_current = None
        self.resize(400, 500)
        self.update()

    def _update_canvas_size(self) -> None:
        if self._pixmap is None or self._pixmap.isNull():
            return
        target_w = max(1, int(self._pixmap.width() * self._zoom))
        target_h = max(1, int(self._pixmap.height() * self._zoom))
        self.setFixedSize(target_w, target_h)

    def _pdf_to_widget_rect(self, bbox: BoundingBox) -> QRectF:
        sx = self.width() / self._page_width_pt
        sy = self.height() / self._page_height_pt
        return QRectF(
            bbox.x0 * sx,
            bbox.y0 * sy,
            bbox.width * sx,
            bbox.height * sy,
        )

    def _widget_to_pdf_bbox(self, rect: QRectF) -> BoundingBox:
        sx = self._page_width_pt / max(1, self.width())
        sy = self._page_height_pt / max(1, self.height())
        normalized = rect.normalized()
        return BoundingBox(
            x0=normalized.left() * sx,
            y0=normalized.top() * sy,
            x1=normalized.right() * sx,
            y1=normalized.bottom() * sy,
        ).clip(self._page_width_pt, self._page_height_pt)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor(235, 235, 235))

        if self._pixmap is None or self._pixmap.isNull():
            painter.setPen(QColor(90, 90, 90))
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                "Nenhuma página carregada.",
            )
            return

        painter.drawPixmap(self.rect(), self._pixmap)

        for det in self._detections:
            is_focused = det.id == self._focused_detection_id
            if det.selected:
                fill = QColor(20, 20, 20, 185)
                border = QColor(220, 38, 38) if not is_focused else QColor(37, 99, 235)
                pen_width = 2.5 if is_focused else 1.8
            else:
                fill = QColor(250, 204, 21, 75)
                border = QColor(202, 138, 4) if not is_focused else QColor(37, 99, 235)
                pen_width = 2.5 if is_focused else 1.5

            painter.setBrush(fill)
            painter.setPen(QPen(border, pen_width))
            for box in det.boxes:
                painter.drawRect(self._pdf_to_widget_rect(box))

        if self._manual_mode and self._drag_origin is not None and self._drag_current is not None:
            drag_rect = QRectF(self._drag_origin, self._drag_current).normalized()
            painter.setBrush(QColor(37, 99, 235, 70))
            painter.setPen(QPen(QColor(37, 99, 235), 2.0, Qt.PenStyle.DashLine))
            painter.drawRect(drag_rect)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if (
            self._manual_mode
            and self._pixmap is not None
            and event.button() == Qt.MouseButton.LeftButton
        ):
            self._drag_origin = event.position()
            self._drag_current = event.position()
            self.update()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._manual_mode and self._drag_origin is not None:
            self._drag_current = event.position()
            self.update()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if (
            self._manual_mode
            and self._drag_origin is not None
            and self._drag_current is not None
            and event.button() == Qt.MouseButton.LeftButton
        ):
            drag_rect = QRectF(self._drag_origin, self._drag_current).normalized()
            self._drag_origin = None
            self._drag_current = None
            self.update()
            if drag_rect.width() >= 6.0 and drag_rect.height() >= 6.0:
                bbox = self._widget_to_pdf_bbox(drag_rect)
                if not bbox.is_empty:
                    self.manual_box_drawn.emit(bbox)
            return
        super().mouseReleaseEvent(event)


class PdfViewerWidget(QWidget):
    """Widget de pré-visualização com navegação de página, zoom e desenho manual."""

    page_changed = Signal(int)
    manual_region_added = Signal(int, object)  # (page_number, BoundingBox)

    def __init__(
        self,
        settings: AppSettings | None = None,
        pdf_service: PdfService | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.settings = settings or AppSettings()
        self.pdf_service = pdf_service or PdfService(settings=self.settings)

        self._pdf_path: Path | None = None
        self._password: str | None = None
        self._page_count: int = 0
        self._current_page: int = 1
        self._zoom: float = 1.0
        self._page_sizes: dict[int, tuple[float, float]] = {}
        self._all_detections: list[Detection] = []
        self._focused_detection_id: str | None = None

        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        toolbar = QHBoxLayout()
        self.prev_button = QPushButton("◀ Anterior", self)
        self.prev_button.clicked.connect(self.previous_page)

        self.page_spin = QSpinBox(self)
        self.page_spin.setMinimum(1)
        self.page_spin.setMaximum(1)
        self.page_spin.valueChanged.connect(self.go_to_page)

        self.total_pages_label = QLabel("/ 0", self)

        self.next_button = QPushButton("Próxima ▶", self)
        self.next_button.clicked.connect(self.next_page)

        self.zoom_out_button = QPushButton("-", self)
        self.zoom_out_button.setToolTip("Diminuir zoom")
        self.zoom_out_button.clicked.connect(lambda: self.set_zoom(self._zoom - 0.2))

        self.zoom_label = QLabel("100%", self)
        self.zoom_in_button = QPushButton("+", self)
        self.zoom_in_button.setToolTip("Aumentar zoom")
        self.zoom_in_button.clicked.connect(lambda: self.set_zoom(self._zoom + 0.2))

        self.manual_region_button = QPushButton("Adicionar área manual", self)
        self.manual_region_button.setCheckable(True)
        self.manual_region_button.toggled.connect(self._on_manual_mode_toggled)

        for widget in (
            self.prev_button,
            self.page_spin,
            self.total_pages_label,
            self.next_button,
            self.zoom_out_button,
            self.zoom_label,
            self.zoom_in_button,
            self.manual_region_button,
        ):
            toolbar.addWidget(widget)
        toolbar.addStretch()
        layout.addLayout(toolbar)

        self._canvas = _PageCanvas(self)
        self._canvas.manual_box_drawn.connect(self._on_canvas_box_drawn)

        self._scroll = QScrollArea(self)
        self._scroll.setWidgetResizable(False)
        self._scroll.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._scroll.setWidget(self._canvas)
        layout.addWidget(self._scroll, stretch=1)

        self._update_nav_buttons()

    def load_document(
        self,
        pdf_path: Path,
        page_count: int,
        page_sizes: dict[int, tuple[float, float]],
        *,
        password: str | None = None,
    ) -> None:
        self._pdf_path = pdf_path
        self._password = password
        self._page_count = max(1, page_count)
        self._page_sizes = dict(page_sizes)
        self._current_page = 1

        self.page_spin.blockSignals(True)
        self.page_spin.setMaximum(self._page_count)
        self.page_spin.setValue(1)
        self.page_spin.blockSignals(False)
        self.total_pages_label.setText(f"/ {self._page_count}")
        self._render_current_page()

    def set_detections(
        self,
        detections: list[Detection],
        focused_id: str | None = None,
    ) -> None:
        self._all_detections = list(detections)
        self._focused_detection_id = focused_id
        self._refresh_overlays()

    def focus_detection(self, detection: Detection) -> None:
        self._focused_detection_id = detection.id
        if detection.page_number != self._current_page:
            self.go_to_page(detection.page_number)
        else:
            self._refresh_overlays()

    def clear(self) -> None:
        self._pdf_path = None
        self._password = None
        self._page_count = 0
        self._current_page = 1
        self._all_detections = []
        self._focused_detection_id = None
        self.manual_region_button.setChecked(False)
        self.total_pages_label.setText("/ 0")
        self._canvas.clear_page()
        self._update_nav_buttons()

    @property
    def current_page(self) -> int:
        return self._current_page

    def previous_page(self) -> None:
        if self._current_page > 1:
            self.go_to_page(self._current_page - 1)

    def next_page(self) -> None:
        if self._current_page < self._page_count:
            self.go_to_page(self._current_page + 1)

    def go_to_page(self, page_number: int) -> None:
        if self._pdf_path is None:
            return
        clamped = max(1, min(self._page_count, page_number))
        if clamped != self._current_page:
            self._current_page = clamped
            self.page_spin.blockSignals(True)
            self.page_spin.setValue(clamped)
            self.page_spin.blockSignals(False)
            self._render_current_page()
            self.page_changed.emit(clamped)
        else:
            self._refresh_overlays()

    def set_zoom(self, zoom: float) -> None:
        self._zoom = max(0.4, min(3.0, round(zoom, 2)))
        self.zoom_label.setText(f"{int(self._zoom * 100)}%")
        self._canvas.set_zoom(self._zoom)

    def _on_manual_mode_toggled(self, checked: bool) -> None:
        self._canvas.set_manual_mode(checked)

    def _on_canvas_box_drawn(self, bbox: object) -> None:
        if isinstance(bbox, BoundingBox):
            self.manual_region_added.emit(self._current_page, bbox)
            self.manual_region_button.setChecked(False)

    def _render_current_page(self) -> None:
        if self._pdf_path is None:
            return
        png_bytes = self.pdf_service.render_page_png(
            self._pdf_path,
            page_number=self._current_page,
            dpi=self.settings.preview_dpi,
            password=self._password,
        )
        pixmap = QPixmap()
        pixmap.loadFromData(png_bytes, "PNG")
        width_pt, height_pt = self._page_sizes.get(self._current_page, (595.0, 842.0))
        self._canvas.set_page_pixmap(pixmap, width_pt, height_pt)
        self._canvas.set_zoom(self._zoom)
        self._refresh_overlays()
        self._update_nav_buttons()

    def _refresh_overlays(self) -> None:
        page_dets = [d for d in self._all_detections if d.page_number == self._current_page]
        self._canvas.set_detections(page_dets, focused_id=self._focused_detection_id)

    def _update_nav_buttons(self) -> None:
        has_doc = self._pdf_path is not None and self._page_count > 0
        self.prev_button.setEnabled(has_doc and self._current_page > 1)
        self.next_button.setEnabled(has_doc and self._current_page < self._page_count)
        self.page_spin.setEnabled(has_doc)
        self.zoom_in_button.setEnabled(has_doc)
        self.zoom_out_button.setEnabled(has_doc)
        self.manual_region_button.setEnabled(has_doc)
