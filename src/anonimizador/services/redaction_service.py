"""Serviço de conversão de detecções selecionadas em regiões e aplicação de redaction real."""

from __future__ import annotations

import logging
from collections import defaultdict

import pymupdf

from anonimizador.config import defaults
from anonimizador.config.settings import AppSettings
from anonimizador.domain.detection import Detection, RedactionRegion
from anonimizador.domain.exceptions import RedactionMappingError
from anonimizador.domain.models import DocumentJob

logger = logging.getLogger(__name__)


class RedactionService:
    """Converte detecções aprovadas em regiões PDF e aplica redaction real via PyMuPDF."""

    def __init__(self, settings: AppSettings | None = None) -> None:
        self.settings = settings or AppSettings()

    def build_regions(self, job: DocumentJob) -> list[RedactionRegion]:
        """Converte todas as detecções selecionadas em `RedactionRegion`s com política fail-closed.

        Se alguma ocorrência selecionada não tiver caixas de coordenadas válidas,
        interrompe com `RedactionMappingError` em vez de fingir que ela foi removida.
        """
        selected = job.selected_detections
        if not selected:
            raise RedactionMappingError("Nenhuma ocorrência foi selecionada para anonimização.")

        page_bounds: dict[int, tuple[float, float]] = {
            page.page_number: (page.width_pt, page.height_pt) for page in job.pages
        }

        regions: list[RedactionRegion] = []
        padding = self.settings.redaction_padding_pt

        for det in selected:
            if not det.has_valid_boxes:
                raise RedactionMappingError(
                    f"Não é possível exportar com segurança: a ocorrência na página "
                    f"{det.page_number} (categoria {det.category.label_pt}) não possui "
                    "coordenadas válidas. Desmarque-a ou adicione uma região manual."
                )

            if det.page_number < 1 or det.page_number > job.page_count:
                raise RedactionMappingError(
                    f"Página inválida ({det.page_number}) associada a uma ocorrência selecionada."
                )

            max_x, max_y = page_bounds.get(det.page_number, (10_000.0, 10_000.0))
            for raw_box in det.boxes:
                expanded = raw_box.expand(padding).clip(max_x=max_x, max_y=max_y)
                if expanded.is_empty:
                    raise RedactionMappingError(
                        f"Região de redaction vazia gerada na página {det.page_number}."
                    )
                regions.append(
                    RedactionRegion(
                        page_number=det.page_number,
                        bbox=expanded,
                        detection_id=det.id,
                        source=det.source,
                        category=det.category,
                    )
                )

        return regions

    def apply_redactions_to_document(
        self,
        doc: pymupdf.Document,
        regions: list[RedactionRegion],
        *,
        fill_rgb: tuple[float, float, float] = defaults.REDACTION_FILL_RGB,
    ) -> int:
        """Aplica redaction real (texto, pixels de imagens e gráficos) em memória no documento."""
        by_page: dict[int, list[RedactionRegion]] = defaultdict(list)
        for region in regions:
            by_page[region.page_number].append(region)

        applied = 0
        images_mode = getattr(pymupdf, "PDF_REDACT_IMAGE_PIXELS", 2)
        graphics_mode = getattr(pymupdf, "PDF_REDACT_LINE_ART_REMOVE_IF_TOUCHED", 2)
        text_mode = getattr(pymupdf, "PDF_REDACT_TEXT_REMOVE", 0)

        for page_number, page_regions in sorted(by_page.items()):
            page = doc.load_page(page_number - 1)
            page_rect = page.rect
            for region in page_regions:
                clipped = region.bbox.clip(
                    max_x=float(page_rect.x1),
                    max_y=float(page_rect.y1),
                    min_x=float(page_rect.x0),
                    min_y=float(page_rect.y0),
                )
                rect = pymupdf.Rect(clipped.x0, clipped.y0, clipped.x1, clipped.y1)
                page.add_redact_annot(rect, fill=fill_rgb)
                applied += 1

            page.apply_redactions(
                images=images_mode,
                graphics=graphics_mode,
                text=text_mode,
            )

        logger.info("Redactions aplicadas em memória: %d região(ões).", applied)
        return applied

    @staticmethod
    def collect_selected_texts(detections: list[Detection]) -> list[str]:
        """Coleta trechos textuais não-manuais selecionados para validação pós-exportação."""
        texts: list[str] = []
        seen: set[str] = set()
        for det in detections:
            if not det.selected:
                continue
            if det.char_start is None or det.char_end is None:
                continue
            cleaned = det.text.strip()
            if len(cleaned) >= 3 and cleaned not in seen:
                seen.add(cleaned)
                texts.append(cleaned)
        return texts
