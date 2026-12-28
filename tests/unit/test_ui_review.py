"""Testes da Fase 4: interface PySide6, seleção em lote, busca e região manual."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import Qt

from anonimizador.domain.detection import BoundingBox, DetectionCategory
from anonimizador.services.detection_service import DetectionService
from anonimizador.services.extraction_service import ExtractionService
from anonimizador.ui.main_window import MainWindow
from anonimizador.ui.review_window import ReviewWidget
from tests.fixtures.pdf_factory import create_text_pdf


@pytest.mark.ui
def test_main_window_select_pdf_and_analyze(qtbot: object, tmp_path: Path) -> None:
    pdf_path = create_text_pdf(
        tmp_path / "ui_sample.pdf",
        ["Titular: Carlos Eduardo Pereira\nCPF: 529.982.247-25\nE-mail: carlos@exemplo.com"],
    )

    window = MainWindow()
    qtbot.addWidget(window)  # type: ignore[attr-defined]

    assert window.select_pdf_path(pdf_path) is True
    assert "ui_sample.pdf" in window.file_info_label.text()
    assert window.analyze_button.isEnabled() is True

    with qtbot.waitSignal(window.review_widget.viewer.page_changed, raising=False, timeout=500):  # type: ignore[attr-defined]
        pass

    window.start_analysis()
    qtbot.waitUntil(lambda: window.stack.currentIndex() == 1, timeout=10_000)  # type: ignore[attr-defined]

    assert window.review_widget.current_job is not None
    assert window.review_widget.table.rowCount() >= 2
    assert window.review_widget.export_button.isEnabled() is False  # nada marcado inicialmente


@pytest.mark.ui
def test_review_widget_batch_selection_and_manual_region(qtbot: object, tmp_path: Path) -> None:
    pdf_path = create_text_pdf(
        tmp_path / "review.pdf",
        [
            "CPF: 529.982.247-25\nE-mail: teste@exemplo.com",
            "Repeticao CPF: 529.982.247-25 na segunda pagina.",
        ],
    )
    job = ExtractionService().extract_document(pdf_path)
    DetectionService().analyze_job(job)

    review = ReviewWidget()
    qtbot.addWidget(review)  # type: ignore[attr-defined]
    review.load_job(job)

    initial_rows = review.table.rowCount()
    assert initial_rows >= 3
    assert review.export_button.isEnabled() is False

    # Marcar todas as exibidas
    review.select_batch_button.click()
    assert len(job.selected_detections) == initial_rows
    assert review.export_button.isEnabled() is True

    # Desmarcar todas
    review.unselect_batch_button.click()
    assert len(job.selected_detections) == 0

    # Selecionar apenas uma ocorrência de CPF e usar "selecionar todas com este valor"
    cpf_row = next(
        r
        for r in range(review.table.rowCount())
        if review.table.item(r, 1) is not None and review.table.item(r, 1).text() == "CPF"
    )
    review.table.selectRow(cpf_row)
    review.select_same_value_button.click()
    selected_cpfs = [d for d in job.selected_detections if d.category == DetectionCategory.CPF]
    assert len(selected_cpfs) == 2

    # Adicionar região manual diretamente via sinal do visualizador
    review.viewer.manual_region_added.emit(1, BoundingBox(50.0, 50.0, 150.0, 80.0))
    manual_dets = [d for d in job.detections if d.category == DetectionCategory.MANUAL]
    assert len(manual_dets) == 1
    assert manual_dets[0].selected is True

    # Verificar estado do checkbox na tabela
    first_item = review.table.item(0, 0)
    assert first_item is not None
    first_item.setCheckState(Qt.CheckState.Checked)
    assert len(job.selected_detections) >= 3
