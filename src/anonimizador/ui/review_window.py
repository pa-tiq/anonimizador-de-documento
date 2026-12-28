"""Tela de revisão humana das ocorrências detectadas e pré-visualização."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from anonimizador.config.settings import AppSettings
from anonimizador.domain.detection import BoundingBox, Detection, DetectionCategory
from anonimizador.domain.models import DocumentJob
from anonimizador.services.detection_service import DetectionService
from anonimizador.ui.pdf_viewer import PdfViewerWidget


class ReviewWidget(QWidget):
    """Painel de revisão humana: lista de ocorrências, ações em lote e pré-visualização."""

    export_requested = Signal(object)  # DocumentJob
    open_another_requested = Signal()

    def __init__(
        self,
        settings: AppSettings | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.settings = settings or AppSettings()
        self._job: DocumentJob | None = None
        self._password: str | None = None
        self._displayed_ids: list[str] = []
        self._updating_table: bool = False
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)

        # Aviso obrigatório de responsabilidade humana
        banner = QLabel(
            "Atenção: os itens abaixo são possíveis dados pessoais detectados automaticamente. "
            "A revisão humana é obrigatória e nada é removido sem sua confirmação explícita.",
            self,
        )
        banner.setWordWrap(True)
        banner.setStyleSheet(
            "background-color: #FEF3C7; color: #92400E; padding: 8px; "
            "border: 1px solid #F59E0B; border-radius: 4px; font-weight: bold;"
        )
        root.addWidget(banner)

        # Barra de avisos técnicos (OCR, assinatura, páginas com falha)
        self.warnings_label = QLabel("", self)
        self.warnings_label.setWordWrap(True)
        self.warnings_label.setStyleSheet(
            "background-color: #FEE2E2; color: #991B1B; padding: 6px; "
            "border: 1px solid #EF4444; border-radius: 4px;"
        )
        self.warnings_label.hide()
        root.addWidget(self.warnings_label)

        splitter = QSplitter(Qt.Orientation.Horizontal, self)

        # Painel esquerdo: controles de lote, busca e tabela
        left_panel = QWidget(splitter)
        left_layout = QVBoxLayout(left_panel)
        left_layout.setContentsMargins(0, 0, 6, 0)

        # Busca no documento (filtrar ou adicionar termo manualmente)
        search_row = QHBoxLayout()
        self.search_input = QLineEdit(left_panel)
        self.search_input.setPlaceholderText("Buscar expressão no documento...")
        self.search_input.textChanged.connect(self._refresh_table)

        self.add_literal_button = QPushButton("Adicionar ocorrências", left_panel)
        self.add_literal_button.setToolTip(
            "Busca o texto digitado em todo o documento e adiciona todas as ocorrências."
        )
        self.add_literal_button.clicked.connect(self._on_add_literal_term)

        search_row.addWidget(self.search_input, stretch=1)
        search_row.addWidget(self.add_literal_button)
        left_layout.addLayout(search_row)

        # Seleção em lote por categoria
        batch_row = QHBoxLayout()
        self.category_combo = QComboBox(left_panel)
        self.category_combo.addItem("Todas as categorias", None)
        for cat in DetectionCategory:
            self.category_combo.addItem(cat.label_pt, cat)
        self.category_combo.currentIndexChanged.connect(self._refresh_table)

        self.select_batch_button = QPushButton("Marcar exibidas", left_panel)
        self.select_batch_button.clicked.connect(lambda: self._set_displayed_selected(True))

        self.unselect_batch_button = QPushButton("Desmarcar exibidas", left_panel)
        self.unselect_batch_button.clicked.connect(lambda: self._set_displayed_selected(False))

        batch_row.addWidget(self.category_combo, stretch=1)
        batch_row.addWidget(self.select_batch_button)
        batch_row.addWidget(self.unselect_batch_button)
        left_layout.addLayout(batch_row)

        # Tabela de detecções
        self.table = QTableWidget(0, 5, left_panel)
        self.table.setHorizontalHeaderLabels(
            ["Remover", "Categoria", "Trecho", "Página", "Confiança / Origem"]
        )
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.table.itemChanged.connect(self._on_table_item_changed)
        self.table.currentCellChanged.connect(self._on_row_focused)
        left_layout.addWidget(self.table, stretch=1)

        # Ações contextuais na ocorrência selecionada
        item_actions = QHBoxLayout()
        self.select_same_value_button = QPushButton(
            "Selecionar todas com este valor",
            left_panel,
        )
        self.select_same_value_button.clicked.connect(self._on_select_all_same_value)

        self.remove_manual_button = QPushButton("Remover região manual", left_panel)
        self.remove_manual_button.clicked.connect(self._on_remove_selected_manual)

        item_actions.addWidget(self.select_same_value_button)
        item_actions.addWidget(self.remove_manual_button)
        left_layout.addLayout(item_actions)

        # Painel direito: visualizador PDF
        self.viewer = PdfViewerWidget(settings=self.settings, parent=splitter)
        self.viewer.manual_region_added.connect(self._on_manual_region_added)

        splitter.addWidget(left_panel)
        splitter.addWidget(self.viewer)
        splitter.setSizes([460, 640])
        root.addWidget(splitter, stretch=1)

        # Rodapé com resumo e botão de exportação
        footer = QHBoxLayout()
        self.summary_label = QLabel("0 ocorrências selecionadas para remoção.", self)
        self.open_another_button = QPushButton("Abrir outro documento", self)
        self.open_another_button.clicked.connect(self.open_another_requested.emit)

        self.export_button = QPushButton("Gerar PDF anonimizado", self)
        self.export_button.setStyleSheet(
            "background-color: #1D4ED8; color: white; font-weight: bold; padding: 8px 16px;"
        )
        self.export_button.clicked.connect(self._on_export_clicked)

        footer.addWidget(self.summary_label, stretch=1)
        footer.addWidget(self.open_another_button)
        footer.addWidget(self.export_button)
        root.addLayout(footer)

    def load_job(self, job: DocumentJob, *, password: str | None = None) -> None:
        """Carrega um DocumentJob analisado na tela de revisão."""
        self._job = job
        self._password = password
        self.search_input.clear()
        self.category_combo.setCurrentIndex(0)

        page_sizes = {p.page_number: (p.width_pt, p.height_pt) for p in job.pages}
        self.viewer.load_document(
            job.source_path,
            job.page_count,
            page_sizes,
            password=password,
        )

        self._update_warnings_banner()
        self._refresh_table()
        self.viewer.set_detections(job.detections)

    def clear_job(self) -> None:
        self._job = None
        self._password = None
        self._displayed_ids = []
        self.table.setRowCount(0)
        self.warnings_label.hide()
        self.viewer.clear()
        self._update_summary()

    @property
    def current_job(self) -> DocumentJob | None:
        return self._job

    def _find_detection(self, det_id: str) -> Detection | None:
        if self._job is None:
            return None
        for det in self._job.detections:
            if det.id == det_id:
                return det
        return None

    def _filtered_detections(self) -> list[Detection]:
        if self._job is None:
            return []
        selected_cat = self.category_combo.currentData()
        query = self.search_input.text().strip().lower()

        result: list[Detection] = []
        for det in self._job.detections:
            if selected_cat is not None and det.category != selected_cat:
                continue
            if query and query not in det.text.lower():
                continue
            result.append(det)
        return result

    def _refresh_table(self) -> None:
        self._updating_table = True
        try:
            items = self._filtered_detections()
            self._displayed_ids = [d.id for d in items]
            self.table.setRowCount(len(items))

            for row, det in enumerate(items):
                check_item = QTableWidgetItem()
                check_item.setFlags(
                    Qt.ItemFlag.ItemIsEnabled
                    | Qt.ItemFlag.ItemIsUserCheckable
                    | Qt.ItemFlag.ItemIsSelectable
                )
                check_item.setCheckState(
                    Qt.CheckState.Checked if det.selected else Qt.CheckState.Unchecked
                )
                check_item.setData(Qt.ItemDataRole.UserRole, det.id)

                cat_item = QTableWidgetItem(det.category.label_pt)
                text_item = QTableWidgetItem(det.text)
                if not det.has_valid_boxes:
                    text_item.setToolTip(
                        det.warning or "Coordenadas não localizadas (impede exportação segura)."
                    )
                page_item = QTableWidgetItem(str(det.page_number))
                page_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

                origin = "OCR" if det.from_ocr else det.source.value
                conf_text = f"{int(det.confidence * 100)}% ({origin})"
                if not det.has_valid_boxes:
                    conf_text = f"⚠ {conf_text}"
                conf_item = QTableWidgetItem(conf_text)

                self.table.setItem(row, 0, check_item)
                self.table.setItem(row, 1, cat_item)
                self.table.setItem(row, 2, text_item)
                self.table.setItem(row, 3, page_item)
                self.table.setItem(row, 4, conf_item)
        finally:
            self._updating_table = False

        self._update_summary()
        if self._job is not None:
            self.viewer.set_detections(self._job.detections)

    def _on_table_item_changed(self, item: QTableWidgetItem) -> None:
        if self._updating_table or item.column() != 0 or self._job is None:
            return
        det_id = item.data(Qt.ItemDataRole.UserRole)
        det = self._find_detection(str(det_id))
        if det is None:
            return
        det.set_selected(item.checkState() == Qt.CheckState.Checked)
        self._update_summary()
        self.viewer.set_detections(self._job.detections, focused_id=det.id)

    def _on_row_focused(self, current_row: int, _col: int, _prev_row: int, _prev_col: int) -> None:
        if current_row < 0 or current_row >= len(self._displayed_ids):
            return
        det = self._find_detection(self._displayed_ids[current_row])
        if det is not None:
            self.viewer.focus_detection(det)

    def _set_displayed_selected(self, selected: bool) -> None:
        if self._job is None:
            return
        id_set = set(self._displayed_ids)
        for det in self._job.detections:
            if det.id in id_set:
                det.set_selected(selected)
        self._refresh_table()

    def _on_select_all_same_value(self) -> None:
        if self._job is None:
            return
        row = self.table.currentRow()
        if row < 0 or row >= len(self._displayed_ids):
            return
        current = self._find_detection(self._displayed_ids[row])
        if current is None:
            return
        target = current.text.strip().lower()
        for det in self._job.detections:
            if det.text.strip().lower() == target:
                det.set_selected(True)
        self._refresh_table()

    def _on_add_literal_term(self) -> None:
        if self._job is None:
            return
        term = self.search_input.text().strip()
        if not term:
            return
        detector = DetectionService(settings=self.settings)
        hits = detector.search_literal_in_job(self._job, term, selected=True)
        if not hits:
            QMessageBox.information(
                self,
                "Busca no documento",
                f"Nenhuma ocorrência encontrada para '{term}'.",
            )
            return
        self._job.detections.extend(hits)
        self.search_input.clear()
        self._refresh_table()

    def _on_manual_region_added(self, page_number: int, bbox: object) -> None:
        if self._job is None or not isinstance(bbox, BoundingBox):
            return
        manual_det = DetectionService.create_manual_region(page_number, bbox)
        self._job.detections.append(manual_det)
        self._refresh_table()
        self.viewer.focus_detection(manual_det)

    def _on_remove_selected_manual(self) -> None:
        if self._job is None:
            return
        row = self.table.currentRow()
        if row < 0 or row >= len(self._displayed_ids):
            return
        det_id = self._displayed_ids[row]
        det = self._find_detection(det_id)
        if det is None or det.category != DetectionCategory.MANUAL:
            return
        self._job.detections = [d for d in self._job.detections if d.id != det_id]
        self._refresh_table()

    def _on_export_clicked(self) -> None:
        if self._job is None:
            return
        self.export_requested.emit(self._job)

    def _update_warnings_banner(self) -> None:
        if self._job is None:
            self.warnings_label.hide()
            return
        all_warnings = list(self._job.warnings)
        for page in self._job.pages:
            all_warnings.extend(page.warnings)
        if all_warnings:
            preview = " • ".join(all_warnings[:4])
            if len(all_warnings) > 4:
                preview += f" (e mais {len(all_warnings) - 4} aviso(s))"
            self.warnings_label.setText(f"Avisos do documento: {preview}")
            self.warnings_label.show()
        else:
            self.warnings_label.hide()

    def _update_summary(self) -> None:
        if self._job is None:
            self.summary_label.setText("Nenhum documento carregado.")
            self.export_button.setEnabled(False)
            return
        total = len(self._job.detections)
        selected = len(self._job.selected_detections)
        self.summary_label.setText(
            f"Arquivo: {self._job.source_path.name} ({self._job.page_count} pág.) — "
            f"{selected} de {total} ocorrência(s) selecionada(s) para remoção."
        )
        self.export_button.setEnabled(selected > 0)
