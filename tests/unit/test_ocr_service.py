"""Testes da Fase 2: OCR local, conversão de coordenadas pixel->PDF e tratamento de falhas."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from PIL import Image, ImageDraw

from anonimizador.config.settings import AppSettings
from anonimizador.domain.exceptions import OcrProcessingError, OcrUnavailableError
from anonimizador.domain.models import ExtractionMethod
from anonimizador.services.extraction_service import ExtractionService
from anonimizador.services.ocr_service import (
    OcrService,
    is_blank_image,
    ocr_pixel_box_to_pdf_bbox,
    rotate_image_clockwise,
    unrotate_pixel_box,
)
from tests.fixtures.pdf_factory import create_mixed_pdf, create_scanned_image_pdf


@pytest.mark.unit
@pytest.mark.parametrize("cw_angle", [0, 90, 180, 270])
def test_unrotate_pixel_box_exact_recovery_all_angles(cw_angle: int) -> None:
    """Desenha um retângulo preto, rotaciona a imagem e valida inversão exata das coordenadas."""
    orig_w, orig_h = 400, 600
    expected_box = (60, 120, 190, 185)  # x0, y0, x1, y1

    img = Image.new("L", (orig_w, orig_h), color=255)
    draw = ImageDraw.Draw(img)
    # PIL rectangle inclui o pixel final; desenhamos [x0, x1-1] x [y0, y1-1]
    draw.rectangle(
        [expected_box[0], expected_box[1], expected_box[2] - 1, expected_box[3] - 1],
        fill=0,
    )

    rotated = rotate_image_clockwise(img, cw_angle)
    # Encontra o bounding box dos pixels pretos na imagem rotacionada
    inverted = rotated.point(lambda p: 255 - p)
    rot_bbox = inverted.getbbox()
    assert rot_bbox is not None
    rx0, ry0, rx1, ry1 = rot_bbox

    recovered = unrotate_pixel_box(
        left=rx0,
        top=ry0,
        width=rx1 - rx0,
        height=ry1 - ry0,
        rotated_img_width=rotated.width,
        rotated_img_height=rotated.height,
        applied_cw_angle=cw_angle,
    )
    assert recovered == pytest.approx(expected_box, abs=1.0)


@pytest.mark.unit
def test_ocr_pixel_box_to_pdf_bbox_respects_cropbox_and_dpi() -> None:
    # CropBox deslocado: (20, 40) até (615, 882) => largura 595, altura 842
    page_rect = (20.0, 40.0, 615.0, 882.0)
    # Pixmap renderizado a ~200 DPI (ex.: 1190 x 1684 -> 2 px por ponto)
    bbox = ocr_pixel_box_to_pdf_bbox(
        pixel_x0=100.0,
        pixel_y0=200.0,
        pixel_x1=300.0,
        pixel_y1=260.0,
        image_width=1190,
        image_height=1684,
        page_rect=page_rect,
    )
    assert bbox.x0 == pytest.approx(20.0 + 50.0)
    assert bbox.y0 == pytest.approx(40.0 + 100.0)
    assert bbox.x1 == pytest.approx(20.0 + 150.0)
    assert bbox.y1 == pytest.approx(40.0 + 130.0)


@pytest.mark.unit
def test_blank_image_detection() -> None:
    blank = Image.new("RGB", (200, 200), color=(255, 255, 255))
    assert is_blank_image(blank) is True

    non_blank = Image.new("RGB", (200, 200), color=(255, 255, 255))
    ImageDraw.Draw(non_blank).rectangle([20, 20, 120, 60], fill=(0, 0, 0))
    assert is_blank_image(non_blank) is False


@pytest.mark.unit
def test_ocr_mixed_pdf_uses_native_on_page1_and_ocr_on_page2(tmp_path: Path) -> None:
    mixed_pdf = create_mixed_pdf(
        tmp_path / "mixed.pdf",
        native_text="Primeira pagina com texto digital perfeitamente selecionavel.",
        scanned_lines=["CPF 529.982.247-25"],
    )

    def fake_ocr_runner(image: Image.Image, lang: str, config: str) -> dict[str, list[Any]]:
        assert "por" in lang
        return {
            "text": ["", "CPF", "529.982.247-25", "ruido"],
            "conf": ["-1", "92", "88", "10"],  # 'ruido' deve ser descartado (< 30)
            "left": [0, 100, 220, 10],
            "top": [0, 150, 150, 10],
            "width": [0, 80, 260, 20],
            "height": [0, 35, 35, 10],
            "block_num": [0, 1, 1, 2],
            "line_num": [0, 1, 1, 1],
            "word_num": [0, 1, 2, 1],
        }

    ocr_service = OcrService(
        ocr_runner=fake_ocr_runner,
        osd_runner=lambda _img, _cfg: {"rotate": 0},
    )
    extraction = ExtractionService(ocr_service=ocr_service)
    job = extraction.extract_document(mixed_pdf)

    assert job.page_count == 2
    assert job.pages[0].method == ExtractionMethod.NATIVE_TEXT
    assert job.pages[1].method == ExtractionMethod.OCR
    assert job.pages[1].text == "CPF 529.982.247-25"
    assert job.pages[1].ocr_confidence == pytest.approx(90.0)
    assert len(job.pages[1].words) == 2
    for w in job.pages[1].words:
        assert job.pages[1].text[w.char_start : w.char_end] == w.text
        assert not w.bbox.is_empty


@pytest.mark.unit
def test_ocr_low_confidence_adds_warning(tmp_path: Path) -> None:
    scanned_pdf = create_scanned_image_pdf(
        tmp_path / "low_conf.pdf",
        [["Texto borrado de baixa qualidade"]],
    )

    def low_conf_runner(_img: Image.Image, _lang: str, _cfg: str) -> dict[str, list[Any]]:
        return {
            "text": ["Texto", "borrado"],
            "conf": ["42", "48"],
            "left": [50, 160],
            "top": [100, 100],
            "width": [90, 120],
            "height": [30, 30],
            "block_num": [1, 1],
            "line_num": [1, 1],
            "word_num": [1, 2],
        }

    ocr_service = OcrService(
        settings=AppSettings(low_ocr_page_confidence=60.0),
        ocr_runner=low_conf_runner,
        osd_runner=lambda _img, _cfg: {"rotate": 0},
    )
    job = ExtractionService(ocr_service=ocr_service).extract_document(scanned_pdf)
    assert job.pages[0].method == ExtractionMethod.OCR
    assert job.pages[0].ocr_confidence == pytest.approx(45.0)
    assert any("baixa confiança" in w.lower() for w in job.pages[0].warnings)


@pytest.mark.unit
def test_ocr_failure_is_fail_closed(tmp_path: Path) -> None:
    scanned_pdf = create_scanned_image_pdf(
        tmp_path / "fail.pdf",
        [["Pagina que falha no OCR"]],
    )

    def failing_runner(_img: Image.Image, _lang: str, _cfg: str) -> dict[str, list[Any]]:
        raise RuntimeError("falha simulada no tesseract")

    ocr_service = OcrService(
        ocr_runner=failing_runner,
        osd_runner=lambda _img, _cfg: {"rotate": 0},
    )
    job = ExtractionService(ocr_service=ocr_service).extract_document(scanned_pdf)

    assert job.pages[0].method == ExtractionMethod.FAILED
    assert job.pages[0].is_processed is False
    assert job.failed_pages == [1]
    assert len(job.warnings) >= 1


@pytest.mark.unit
def test_ocr_unavailable_raises_clean_error_when_binary_missing(tmp_path: Path) -> None:
    scanned_pdf = create_scanned_image_pdf(
        tmp_path / "no_tess.pdf",
        [["Sem tesseract"]],
    )
    ocr_service = OcrService(
        settings=AppSettings(tesseract_cmd="/caminho/inexistente/tesseract"),
    )
    assert ocr_service.is_available() is False
    job = ExtractionService(ocr_service=ocr_service).extract_document(scanned_pdf)
    assert job.pages[0].method == ExtractionMethod.FAILED
    assert job.failed_pages == [1]

    # Confirma tipos de exceção também quando chamado diretamente
    img = Image.new("RGB", (200, 200), color=(255, 255, 255))
    ImageDraw.Draw(img).rectangle([10, 10, 100, 60], fill=(0, 0, 0))
    with pytest.raises(OcrUnavailableError):
        ocr_service.ocr_image(img, page_number=1, page_rect=(0.0, 0.0, 595.0, 842.0))


@pytest.mark.integration
def test_real_tesseract_ocr_when_installed(tmp_path: Path) -> None:
    ocr_service = OcrService()
    if not ocr_service.is_available():
        pytest.skip("Tesseract não instalado neste ambiente local.")

    scanned_pdf = create_scanned_image_pdf(
        tmp_path / "real_ocr.pdf",
        [["Documento de teste OCR 529.982.247-25"]],
        dpi=300,
    )
    try:
        job = ExtractionService(ocr_service=ocr_service).extract_document(scanned_pdf)
    except (OcrUnavailableError, OcrProcessingError):
        pytest.skip("Idiomas por/eng do Tesseract não disponíveis neste ambiente.")

    assert job.pages[0].method == ExtractionMethod.OCR
    assert "529" in job.pages[0].text
