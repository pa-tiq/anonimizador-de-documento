"""Testes de segurança da Fase 5: redaction real, achatamento, validação e privacidade."""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path

import numpy as np
import pymupdf
import pytest
from PIL import Image

from anonimizador.domain.detection import BoundingBox, Detection, DetectionCategory
from anonimizador.domain.exceptions import (
    ExportValidationError,
    InvalidDocumentError,
    RedactionMappingError,
)
from anonimizador.services.detection_service import DetectionService
from anonimizador.services.export_service import ExportService, suggest_output_path
from anonimizador.services.extraction_service import ExtractionService
from anonimizador.services.validation_service import ValidationService
from tests.fixtures.pdf_factory import create_scanned_image_pdf, create_text_pdf


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.mark.security
def test_end_to_end_flattened_export_destroys_text_metadata_attachments_and_annotations(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret_cpf = "529.982.247-25"
    secret_email = "sigiloso.teste@exemplo.org.br"
    secret_name = "Mariana Fernandes Oliveira"

    source_pdf = create_text_pdf(
        tmp_path / "confidencial.pdf",
        [
            f"Titular: {secret_name}\nCPF: {secret_cpf}\nE-mail: {secret_email}\n"
            "Texto publico comum que permanece legivel no documento.",
        ],
        metadata={
            "author": "Autor Secreto Pessoal",
            "title": "Dossie Confidencial",
            "subject": "Dados Pessoais",
            "keywords": "CPF, sigilo",
            "creator": "Sistema Interno X",
        },
        attachment=("anexo_secreto.txt", b"conteudo confidencial em anexo"),
    )

    # Adiciona também uma anotação e um link no PDF original para verificar remoção
    doc_edit = pymupdf.open(str(source_pdf))
    p0 = doc_edit.load_page(0)
    p0.add_text_annot((100, 300), "Nota confidencial em anotacao")
    p0.insert_link(
        {
            "kind": pymupdf.LINK_URI,
            "from": pymupdf.Rect(50, 320, 200, 340),
            "uri": "https://exemplo.invalid",
        }
    )
    temp_with_extras = tmp_path / "confidencial_completo.pdf"
    doc_edit.save(str(temp_with_extras))
    doc_edit.close()

    original_hash = _sha256(temp_with_extras)

    with caplog.at_level(logging.DEBUG):
        job = ExtractionService().extract_document(temp_with_extras)
        detections = DetectionService().analyze_job(job)
        for det in detections:
            det.set_selected(True)

        out_pdf = suggest_output_path(temp_with_extras)
        report = ExportService().export_anonymized_pdf(job, out_pdf)

    # 1. Original permanece byte a byte inalterado
    assert _sha256(temp_with_extras) == original_hash

    # 2. Relatório e validações aprovadas
    assert out_pdf.exists()
    assert report.validation is not None
    assert report.validation.passed is True
    assert report.redactions_applied >= 3

    # 3. Nenhuma forma de recuperação textual ou estrutural no PDF final
    out_doc = pymupdf.open(str(out_pdf))
    try:
        assert out_doc.page_count == 1
        assert out_doc.embfile_count() == 0
        out_page = out_doc.load_page(0)
        extracted = out_page.get_text("text")
        assert extracted.strip() == ""
        assert secret_cpf not in extracted
        assert secret_email not in extracted
        assert secret_name not in extracted
        assert list(out_page.annots() or []) == []
        assert list(out_page.widgets() or []) == []
        assert (out_page.get_links() or []) == []

        meta = out_doc.metadata or {}
        assert not (meta.get("author") or "").strip()
        assert not (meta.get("title") or "").strip()
        assert not (meta.get("subject") or "").strip()
        assert not (meta.get("keywords") or "").strip()
        assert not out_doc.get_xml_metadata()
    finally:
        out_doc.close()

    # 4. Os bytes brutos do PDF final também não contêm os valores sigilosos
    raw_bytes = out_pdf.read_bytes()
    assert secret_cpf.encode("utf-8") not in raw_bytes
    assert secret_email.encode("utf-8") not in raw_bytes
    assert b"Autor Secreto Pessoal" not in raw_bytes
    assert b"anexo_secreto" not in raw_bytes

    # 5. Nenhum dado pessoal ou caminho completo do documento aparece nos logs
    full_log = caplog.text
    assert secret_cpf not in full_log
    assert secret_email not in full_log
    assert secret_name not in full_log
    assert str(temp_with_extras) not in full_log


@pytest.mark.security
def test_redaction_removes_pixels_inside_scanned_image_pdf(tmp_path: Path) -> None:
    scanned_pdf = create_scanned_image_pdf(
        tmp_path / "scanned_secret.pdf",
        [["CPF 529.982.247-25", "Texto visivel abaixo"]],
        dpi=200,
    )
    job = ExtractionService().extract_document(scanned_pdf)
    # Adiciona região manual cobrindo a primeira linha da imagem digitalizada
    region_box = BoundingBox(40.0, 45.0, 320.0, 95.0)
    manual = DetectionService.create_manual_region(1, region_box)
    job.detections.append(manual)

    out_pdf = tmp_path / "scanned_secret_anonimizado.pdf"
    report = ExportService().export_anonymized_pdf(job, out_pdf)

    assert report.validation is not None
    assert report.validation.passed is True
    assert out_pdf.exists()

    # Confirma que a página digitalizada não foi apagada por completo (só a tarja ficou preta)
    out_doc = pymupdf.open(str(out_pdf))
    try:
        pix = out_doc.load_page(0).get_pixmap(dpi=150, alpha=False)
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        gray = np.asarray(img.convert("L"))
        # A maior parte da página continua clara (fundo branco preservado)
        assert float(np.mean(gray > 200)) > 0.75
    finally:
        out_doc.close()


@pytest.mark.security
def test_cannot_overwrite_original_pdf(tmp_path: Path) -> None:
    pdf_path = create_text_pdf(tmp_path / "orig.pdf", ["CPF: 529.982.247-25"])
    job = ExtractionService().extract_document(pdf_path)
    for det in DetectionService().analyze_job(job):
        det.set_selected(True)

    with pytest.raises(InvalidDocumentError):
        ExportService().export_anonymized_pdf(job, pdf_path)


@pytest.mark.security
def test_fail_closed_when_selected_detection_has_no_coordinates(tmp_path: Path) -> None:
    pdf_path = create_text_pdf(tmp_path / "fail_closed.pdf", ["CPF: 529.982.247-25"])
    job = ExtractionService().extract_document(pdf_path)

    broken_det = Detection(
        page_number=1,
        category=DetectionCategory.CPF,
        text="529.982.247-25",
        char_start=5,
        char_end=19,
        boxes=[],  # Sem coordenadas!
        selected=True,
    )
    job.detections.append(broken_det)

    out_pdf = tmp_path / "nao_deve_existir.pdf"
    with pytest.raises(RedactionMappingError):
        ExportService().export_anonymized_pdf(job, out_pdf)

    assert not out_pdf.exists()


@pytest.mark.security
def test_validation_failure_rejects_and_does_not_create_output_file(tmp_path: Path) -> None:
    """PDF com texto residual ou região descoberta deve reprovar na validação (fail-closed)."""
    unredacted = create_text_pdf(
        tmp_path / "unredacted.pdf",
        ["CPF: 529.982.247-25 ainda presente sem tarja."],
    )
    job = ExtractionService().extract_document(unredacted)
    detections = DetectionService().analyze_job(job)
    for det in detections:
        det.set_selected(True)

    # Validação direta num PDF não-redigido deve reprovar em texto residual e opacidade
    validator = ValidationService()
    from anonimizador.services.redaction_service import RedactionService

    regions = RedactionService().build_regions(job)
    result = validator.validate_flattened_pdf(
        unredacted,
        expected_page_count=1,
        regions=regions,
        selected_texts=["529.982.247-25"],
    )
    assert result.passed is False
    failed_names = {c.name for c in result.failed_checks}
    assert "no_residual_native_text" in failed_names
    assert "no_selected_values_in_text" in failed_names
    assert "redacted_regions_opaque_in_output" in failed_names

    # E no ExportService, se a validação falhar, o destino não é criado e temp é limpo
    class AlwaysFailValidator(ValidationService):
        def validate_flattened_pdf(self, *args: object, **kwargs: object) -> object:  # type: ignore[override]
            return result

    out_pdf = tmp_path / "bloqueado.pdf"
    exporter = ExportService(validation_service=AlwaysFailValidator())
    with pytest.raises(ExportValidationError):
        exporter.export_anonymized_pdf(job, out_pdf)

    assert not out_pdf.exists()
