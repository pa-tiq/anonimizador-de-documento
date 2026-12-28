"""Serviço de extração de texto nativo, coordenadas e diagnóstico de qualidade por página."""

from __future__ import annotations

import logging
import unicodedata
from collections.abc import Callable
from pathlib import Path

import pymupdf

from anonimizador.config.settings import AppSettings
from anonimizador.domain.detection import BoundingBox
from anonimizador.domain.exceptions import OcrProcessingError, OcrUnavailableError
from anonimizador.domain.models import (
    DocumentJob,
    ExtractionMethod,
    ExtractionQuality,
    PageContent,
    ProcessingStatus,
    WordBox,
)
from anonimizador.services.ocr_service import OcrService
from anonimizador.services.pdf_service import PdfService

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[int, int], None]


class ExtractionService:
    """Extrai texto nativo e coordenadas por página e avalia necessidade de OCR."""

    def __init__(
        self,
        settings: AppSettings | None = None,
        pdf_service: PdfService | None = None,
        ocr_service: OcrService | None = None,
    ) -> None:
        self.settings = settings or AppSettings()
        self.pdf_service = pdf_service or PdfService(settings=self.settings)
        self.ocr_service = ocr_service

    def extract_document(
        self,
        path: Path,
        password: str | None = None,
        progress_cb: ProgressCallback | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> DocumentJob:
        """Lê o PDF e extrai texto nativo e diagnóstico de qualidade de todas as páginas."""
        summary = self.pdf_service.inspect_document(path, password=password)
        job = DocumentJob(
            source_path=path,
            page_count=summary.page_count,
            status=ProcessingStatus.ANALYZING,
            is_encrypted=summary.is_encrypted,
            has_digital_signatures=summary.has_digital_signatures,
        )

        if summary.has_digital_signatures:
            job.warnings.append(
                "O documento possui assinatura digital; a anonimização invalidará "
                "assinaturas existentes no arquivo gerado."
            )

        with self.pdf_service.open_document(path, password=password) as doc:
            for idx in range(doc.page_count):
                if cancel_check is not None and cancel_check():
                    job.status = ProcessingStatus.CANCELLED
                    return job

                page_number = idx + 1
                try:
                    page = doc.load_page(idx)
                    page_content = self.extract_native_page(page, page_number=page_number)
                    if (
                        page_content.quality is not None
                        and page_content.quality.needs_ocr
                        and self.settings.ocr_enabled
                        and self.ocr_service is not None
                    ):
                        page_content = self._run_ocr_for_page(
                            page=page,
                            page_number=page_number,
                            native_quality=page_content.quality,
                        )
                except Exception as exc:
                    logger.warning(
                        "Erro ao extrair página %d: %s",
                        page_number,
                        type(exc).__name__,
                    )
                    page_content = PageContent(
                        page_number=page_number,
                        width_pt=0.0,
                        height_pt=0.0,
                        rotation=0,
                        text="",
                        method=ExtractionMethod.FAILED,
                        warnings=["Falha na extração de texto desta página."],
                        error=f"Falha ao ler página {page_number}.",
                    )

                job.pages.append(page_content)
                if not page_content.is_processed:
                    job.warnings.append(
                        f"Página {page_number} não pôde ser analisada ({page_content.error})."
                    )
                if progress_cb is not None:
                    progress_cb(page_number, doc.page_count)

        job.status = ProcessingStatus.READY_FOR_REVIEW
        return job

    def extract_native_page(self, page: pymupdf.Page, page_number: int) -> PageContent:
        """Extrai palavras e coordenadas de uma página PyMuPDF e calcula qualidade."""
        rect = page.rect
        width_pt = float(rect.width)
        height_pt = float(rect.height)
        rotation = int(page.rotation)

        raw_words = page.get_text("words") or []
        # Ordena por bloco, linha e ordem da palavra para leitura consistente
        raw_words_sorted = sorted(raw_words, key=lambda w: (int(w[5]), int(w[6]), int(w[7])))

        words: list[WordBox] = []
        text_parts: list[str] = []
        cursor = 0
        prev_block: int | None = None
        prev_line: int | None = None

        for item in raw_words_sorted:
            x0, y0, x1, y1, raw_text, block_no, line_no, word_no = (
                float(item[0]),
                float(item[1]),
                float(item[2]),
                float(item[3]),
                str(item[4]),
                int(item[5]),
                int(item[6]),
                int(item[7]),
            )
            cleaned = raw_text.strip()
            if not cleaned:
                continue

            if text_parts:
                separator = "\n" if (block_no != prev_block or line_no != prev_line) else " "
                text_parts.append(separator)
                cursor += len(separator)

            start = cursor
            text_parts.append(cleaned)
            cursor += len(cleaned)
            end = cursor

            # Normaliza coordenadas caso a caixa venha invertida ou levemente fora da página
            nx0, nx1 = (x0, x1) if x0 <= x1 else (x1, x0)
            ny0, ny1 = (y0, y1) if y0 <= y1 else (y1, y0)
            bbox = BoundingBox(x0=nx0, y0=ny0, x1=nx1, y1=ny1).clip(width_pt, height_pt)

            words.append(
                WordBox(
                    text=cleaned,
                    bbox=bbox,
                    char_start=start,
                    char_end=end,
                    confidence=1.0,
                    block_no=block_no,
                    line_no=line_no,
                    word_no=word_no,
                )
            )
            prev_block = block_no
            prev_line = line_no

        full_text = "".join(text_parts)
        text_blocks = [b for b in (page.get_text("blocks") or []) if len(b) >= 7 and b[6] == 0]
        quality = self.evaluate_quality(
            text=full_text,
            words=words,
            has_text_blocks=bool(text_blocks),
            page_area=max(width_pt * height_pt, 1.0),
        )

        warnings: list[str] = []
        if quality.needs_ocr:
            warnings.append(
                f"Página {page_number}: texto nativo insuficiente ({quality.reason}); "
                "recomendado OCR local."
            )

        return PageContent(
            page_number=page_number,
            width_pt=width_pt,
            height_pt=height_pt,
            rotation=rotation,
            text=full_text,
            method=ExtractionMethod.NATIVE_TEXT,
            words=words,
            quality=quality,
            warnings=warnings,
        )

    def _run_ocr_for_page(
        self,
        page: pymupdf.Page,
        page_number: int,
        native_quality: ExtractionQuality,
    ) -> PageContent:
        """Executa OCR na página e trata falhas de modo fail-closed."""
        assert self.ocr_service is not None
        rect = page.rect
        try:
            ocr_page = self.ocr_service.ocr_page(page, page_number=page_number)
            ocr_page.quality = native_quality
            return ocr_page
        except (OcrUnavailableError, OcrProcessingError) as exc:
            return PageContent(
                page_number=page_number,
                width_pt=float(rect.width),
                height_pt=float(rect.height),
                rotation=int(page.rotation),
                text="",
                method=ExtractionMethod.FAILED,
                quality=native_quality,
                warnings=[str(exc)],
                error=str(exc),
            )

    def evaluate_quality(
        self,
        text: str,
        words: list[WordBox],
        has_text_blocks: bool,
        page_area: float,
    ) -> ExtractionQuality:
        """Avalia se o texto nativo é confiável ou se a página deve passar por OCR."""
        non_ws_chars = [ch for ch in text if not ch.isspace()]
        total_non_ws = len(non_ws_chars)
        alnum_chars = sum(1 for ch in non_ws_chars if ch.isalnum())
        invalid_chars = sum(1 for ch in non_ws_chars if _is_invalid_char(ch))
        invalid_ratio = (invalid_chars / total_non_ws) if total_non_ws > 0 else 0.0

        text_area = sum(word.bbox.area for word in words)
        text_area_ratio = min(1.0, text_area / max(page_area, 1.0))

        needs_ocr = False
        reason = "sufficient_native_text"

        if not has_text_blocks or total_non_ws == 0:
            needs_ocr = True
            reason = "no_text"
        elif invalid_ratio > self.settings.max_invalid_char_ratio:
            needs_ocr = True
            reason = "high_invalid_char_ratio"
        elif alnum_chars < self.settings.min_native_alnum_chars:
            needs_ocr = True
            reason = "low_alnum_chars"
        elif len(words) < self.settings.min_native_words:
            needs_ocr = True
            reason = "low_word_count"

        return ExtractionQuality(
            alnum_chars=alnum_chars,
            word_count=len(words),
            invalid_char_ratio=round(invalid_ratio, 4),
            has_text_blocks=has_text_blocks,
            text_area_ratio=round(text_area_ratio, 4),
            needs_ocr=needs_ocr,
            reason=reason,
        )


def _is_invalid_char(ch: str) -> bool:
    """Identifica caracteres corrompidos típicos de camada de texto defeituosa."""
    if ch == "\ufffd":
        return True
    category = unicodedata.category(ch)
    # Controle (Cc), Surrogate (Cs), Uso Privado (Co), Não atribuído (Cn)
    return category in {"Cc", "Cs", "Co", "Cn"}
