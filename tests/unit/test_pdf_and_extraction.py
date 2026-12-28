"""Testes da Fase 1: leitura, validação, extração de coordenadas e qualidade de PDF."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from anonimizador.config.settings import AppSettings
from anonimizador.domain.exceptions import (
    DocumentLimitError,
    EncryptedDocumentError,
    InvalidDocumentError,
)
from anonimizador.domain.models import ExtractionMethod, ProcessingStatus
from anonimizador.services.extraction_service import ExtractionService
from anonimizador.services.pdf_service import PdfService
from tests.fixtures.pdf_factory import (
    create_mixed_pdf,
    create_scanned_image_pdf,
    create_text_pdf,
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.mark.unit
def test_extract_digital_pdf_preserves_original_and_coordinates(tmp_path: Path) -> None:
    pdf_path = create_text_pdf(
        tmp_path / "digital.pdf",
        ["Relatorio sintetico de teste para avaliacao de extracao nativa de texto."],
    )
    original_hash = _sha256(pdf_path)

    service = ExtractionService()
    job = service.extract_document(pdf_path)

    assert job.status == ProcessingStatus.READY_FOR_REVIEW
    assert job.page_count == 1
    assert len(job.pages) == 1
    page = job.pages[0]
    assert page.method == ExtractionMethod.NATIVE_TEXT
    assert page.quality is not None
    assert page.quality.needs_ocr is False
    assert "Relatorio" in page.text
    assert len(page.words) >= 8

    # Verifica que os offsets de cada WordBox batem exatamente com page.text
    for word in page.words:
        assert page.text[word.char_start : word.char_end] == word.text
        assert not word.bbox.is_empty
        assert 0.0 <= word.bbox.x0 <= word.bbox.x1 <= page.width_pt
        assert 0.0 <= word.bbox.y0 <= word.bbox.y1 <= page.height_pt

    # Original permanece byte a byte inalterado
    assert _sha256(pdf_path) == original_hash


@pytest.mark.unit
def test_blank_and_scanned_pages_flag_needs_ocr(tmp_path: Path) -> None:
    blank_pdf = create_text_pdf(tmp_path / "blank.pdf", [""])
    scanned_pdf = create_scanned_image_pdf(
        tmp_path / "scanned.pdf",
        [["Documento digitalizado sem camada de texto"]],
    )

    service = ExtractionService()
    blank_job = service.extract_document(blank_pdf)
    assert blank_job.pages[0].quality is not None
    assert blank_job.pages[0].quality.needs_ocr is True
    assert blank_job.pages[0].quality.reason == "no_text"

    scanned_job = service.extract_document(scanned_pdf)
    assert scanned_job.pages[0].quality is not None
    assert scanned_job.pages[0].quality.needs_ocr is True


@pytest.mark.unit
def test_mixed_pdf_evaluates_each_page_individually(tmp_path: Path) -> None:
    mixed_pdf = create_mixed_pdf(
        tmp_path / "mixed.pdf",
        native_text="Esta primeira pagina possui texto digital suficiente para extracao nativa.",
        scanned_lines=["Segunda pagina digitalizada"],
    )

    service = ExtractionService()
    job = service.extract_document(mixed_pdf)

    assert job.page_count == 2
    assert job.pages[0].quality is not None
    assert job.pages[0].quality.needs_ocr is False
    assert job.pages[1].quality is not None
    assert job.pages[1].quality.needs_ocr is True


@pytest.mark.unit
def test_rotated_pdf_extracts_valid_coordinates(tmp_path: Path) -> None:
    rotated_pdf = create_text_pdf(
        tmp_path / "rotated.pdf",
        ["Documento rotacionado em noventa graus com texto nativo completo."],
        rotation=90,
    )

    service = ExtractionService()
    job = service.extract_document(rotated_pdf)
    page = job.pages[0]

    assert page.rotation == 90
    assert page.width_pt > page.height_pt  # A4 em paisagem após rotação 90°
    assert page.quality is not None
    assert page.quality.needs_ocr is False
    assert len(page.words) > 0
    for word in page.words:
        assert 0.0 <= word.bbox.x0 <= word.bbox.x1 <= page.width_pt
        assert 0.0 <= word.bbox.y0 <= word.bbox.y1 <= page.height_pt


@pytest.mark.unit
def test_encrypted_pdf_requires_and_accepts_password(tmp_path: Path) -> None:
    enc_pdf = create_text_pdf(
        tmp_path / "protected.pdf",
        ["Conteudo protegido por senha para teste local de abertura."],
        password="segredo-teste",
    )

    service = ExtractionService()
    with pytest.raises(EncryptedDocumentError):
        service.extract_document(enc_pdf)

    with pytest.raises(EncryptedDocumentError):
        service.extract_document(enc_pdf, password="senha-errada")

    job = service.extract_document(enc_pdf, password="segredo-teste")
    assert job.is_encrypted is True
    assert "protegido" in job.pages[0].text


@pytest.mark.unit
def test_invalid_fake_corrupted_and_oversized_pdfs(tmp_path: Path) -> None:
    pdf_service = PdfService(settings=AppSettings(max_pdf_pages=2, max_pdf_size_bytes=50_000))

    # Arquivo inexistente
    with pytest.raises(InvalidDocumentError):
        pdf_service.inspect_document(tmp_path / "nao_existe.pdf")

    # Extensão inválida
    txt_file = tmp_path / "doc.txt"
    txt_file.write_bytes(b"%PDF-1.4\nfake")
    with pytest.raises(InvalidDocumentError):
        pdf_service.inspect_document(txt_file)

    # Extensão .pdf mas conteúdo não é PDF
    fake_pdf = tmp_path / "fake.pdf"
    fake_pdf.write_text("isto nao e um pdf", encoding="utf-8")
    with pytest.raises(InvalidDocumentError):
        pdf_service.inspect_document(fake_pdf)

    # Cabeçalho PDF mas corpo corrompido
    corrupt_pdf = tmp_path / "corrupt.pdf"
    corrupt_pdf.write_bytes(b"%PDF-1.7\ncorrompido_sem_xref_nem_estrutura")
    with pytest.raises(InvalidDocumentError):
        pdf_service.inspect_document(corrupt_pdf)

    # Limite de páginas excedido
    many_pages = create_text_pdf(tmp_path / "3pages.pdf", ["P1", "P2", "P3"])
    with pytest.raises(DocumentLimitError):
        pdf_service.inspect_document(many_pages)


@pytest.mark.unit
def test_render_page_png_and_safe_dpi(tmp_path: Path) -> None:
    pdf_path = create_text_pdf(tmp_path / "render.pdf", ["Teste de renderizacao"])
    pdf_service = PdfService(settings=AppSettings(max_render_pixels=200_000))

    png = pdf_service.render_page_png(pdf_path, page_number=1, dpi=300)
    assert png.startswith(b"\x89PNG\r\n\x1a\n")

    img = pdf_service.render_page_image(pdf_path, page_number=1, dpi=300)
    assert img.width * img.height <= 220_000  # respeitou teto com margem de arredondamento
