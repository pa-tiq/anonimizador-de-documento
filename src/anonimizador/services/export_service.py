"""Serviço de exportação segura (redaction real + achatamento + validação fail-closed)."""

from __future__ import annotations

import logging
import os
import shutil
import tempfile
from collections.abc import Callable
from io import BytesIO
from pathlib import Path

import pymupdf
from PIL import Image

from anonimizador.config.settings import AppSettings
from anonimizador.domain.exceptions import ExportValidationError, InvalidDocumentError
from anonimizador.domain.models import DocumentJob, ExtractionMethod, ProcessingReport
from anonimizador.services.pdf_service import PdfService
from anonimizador.services.redaction_service import RedactionService
from anonimizador.services.validation_service import ValidationService

logger = logging.getLogger(__name__)

ExportProgressCallback = Callable[[int, int, str], None]


def suggest_output_path(source_path: Path) -> Path:
    """Sugere o caminho padrão `arquivo_anonimizado.pdf` na mesma pasta sem sobrescrever."""
    return source_path.with_name(f"{source_path.stem}_anonimizado.pdf")


class ExportService:
    """Executa o pipeline completo de exportação achatada segura e promoção atômica."""

    def __init__(
        self,
        settings: AppSettings | None = None,
        pdf_service: PdfService | None = None,
        redaction_service: RedactionService | None = None,
        validation_service: ValidationService | None = None,
    ) -> None:
        self.settings = settings or AppSettings()
        self.pdf_service = pdf_service or PdfService(settings=self.settings)
        self.redaction_service = redaction_service or RedactionService(settings=self.settings)
        self.validation_service = validation_service or ValidationService(
            settings=self.settings,
            pdf_service=self.pdf_service,
        )

    def export_anonymized_pdf(
        self,
        job: DocumentJob,
        output_path: Path,
        *,
        password: str | None = None,
        progress_cb: ExportProgressCallback | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> ProcessingReport:
        """Gera um novo PDF achatado, valida integralmente e só então move para `output_path`."""
        resolved_source = job.source_path.resolve()
        resolved_output = output_path.resolve()
        if resolved_output == resolved_source:
            raise InvalidDocumentError(
                "Não é permitido sobrescrever o arquivo PDF original. Escolha outro nome."
            )

        if output_path.suffix.lower() != ".pdf":
            raise InvalidDocumentError("O arquivo de destino deve possuir extensão .pdf.")

        if progress_cb:
            progress_cb(5, 100, "Validando regiões de redaction selecionadas...")

        # Fail-closed: falha imediatamente se alguma ocorrência selecionada não tiver coordenadas
        regions = self.redaction_service.build_regions(job)
        selected_texts = self.redaction_service.collect_selected_texts(job.detections)

        tmp_dir = Path(tempfile.mkdtemp(prefix="anonimizador_export_"))
        try:
            os.chmod(tmp_dir, 0o700)
        except OSError:
            logger.debug("Não foi possível ajustar permissões POSIX do diretório temporário.")

        tmp_output = tmp_dir / "output_temp.pdf"
        pre_flatten_images: dict[int, Image.Image] = {}

        try:
            if progress_cb:
                progress_cb(15, 100, "Aplicando redactions reais em memória...")

            with self.pdf_service.open_document(job.source_path, password=password) as src_doc:
                expected_page_count = src_doc.page_count
                applied_count = self.redaction_service.apply_redactions_to_document(
                    src_doc, regions
                )

                flattened = pymupdf.open()
                try:
                    for idx in range(expected_page_count):
                        if cancel_check is not None and cancel_check():
                            raise ExportValidationError("Exportação cancelada pelo usuário.")

                        page_number = idx + 1
                        if progress_cb:
                            pct = 20 + int((page_number / max(expected_page_count, 1)) * 50)
                            progress_cb(
                                pct,
                                100,
                                f"Rasterizando página {page_number} de {expected_page_count}...",
                            )

                        src_page = src_doc.load_page(idx)
                        pix = self.pdf_service.render_fitz_page(
                            src_page,
                            dpi=self.settings.export_flatten_dpi,
                        )
                        png_bytes = bytes(pix.tobytes("png"))

                        with Image.open(BytesIO(png_bytes)) as opened:
                            pre_flatten_images[page_number] = opened.convert("RGB")

                        new_page = flattened.new_page(
                            width=float(src_page.rect.width),
                            height=float(src_page.rect.height),
                        )
                        new_page.insert_image(new_page.rect, stream=png_bytes)

                    # Sanitiza completamente os metadados do PDF gerado
                    flattened.del_xml_metadata()
                    flattened.set_metadata(
                        {
                            "producer": "Anonimizador de Documentos",
                            "title": "",
                            "author": "",
                            "subject": "",
                            "keywords": "",
                            "creator": "",
                        }
                    )
                    flattened.save(
                        str(tmp_output),
                        garbage=4,
                        deflate=True,
                        clean=True,
                    )
                finally:
                    flattened.close()

            if progress_cb:
                progress_cb(80, 100, "Executando validações obrigatórias de segurança...")

            validation = self.validation_service.validate_flattened_pdf(
                tmp_output,
                expected_page_count=expected_page_count,
                regions=regions,
                selected_texts=selected_texts,
                pre_flatten_images=pre_flatten_images,
            )

            if not validation.passed:
                failed_summary = "; ".join(
                    f"{c.name}: {c.detail}" for c in validation.failed_checks
                )
                raise ExportValidationError(
                    "O arquivo gerado não passou na validação de segurança e foi descartado. "
                    f"Detalhes: {failed_summary}"
                )

            if progress_cb:
                progress_cb(95, 100, "Salvando arquivo validado no destino final...")

            output_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(tmp_output), str(output_path))

            warnings = list(job.warnings)
            warnings.extend(validation.warnings)
            if job.failed_pages:
                warnings.append(
                    "Atenção: uma ou mais páginas não puderam ser analisadas automaticamente "
                    f"({job.failed_pages}); verifique-as visualmente."
                )
            warnings.append(
                "O PDF gerado foi achatado (rasterizado) por segurança; "
                "o texto não é selecionável ou pesquisável."
            )

            report = ProcessingReport(
                total_pages=job.page_count,
                native_text_pages=sum(
                    1 for p in job.pages if p.method == ExtractionMethod.NATIVE_TEXT
                ),
                ocr_pages=sum(1 for p in job.pages if p.method == ExtractionMethod.OCR),
                failed_pages=list(job.failed_pages),
                total_detections=len(job.detections),
                selected_detections=len(job.selected_detections),
                redactions_applied=applied_count,
                regions=regions,
                validation=validation,
                warnings=warnings,
                output_path=output_path,
            )

            if progress_cb:
                progress_cb(100, 100, "Exportação concluída e validada com sucesso.")

            logger.info(
                "Exportação concluída: %d página(s), %d redaction(s) validadas.",
                report.total_pages,
                report.redactions_applied,
            )
            return report
        finally:
            pre_flatten_images.clear()
            shutil.rmtree(tmp_dir, ignore_errors=True)
