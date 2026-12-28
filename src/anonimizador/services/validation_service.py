"""Serviço de validação automatizada obrigatória do PDF anonimizado."""

from __future__ import annotations

import logging
from collections import defaultdict
from io import BytesIO
from pathlib import Path

import numpy as np
import pymupdf
from PIL import Image

from anonimizador.config.settings import AppSettings
from anonimizador.domain.detection import RedactionRegion
from anonimizador.domain.models import ValidationCheck, ValidationResult
from anonimizador.services.pdf_service import PdfService

logger = logging.getLogger(__name__)

_SENSITIVE_META_KEYS = ("author", "title", "subject", "keywords", "creator")


class ValidationService:
    """Executa verificações estruturais, textuais e visuais sobre o PDF achatado."""

    def __init__(
        self,
        settings: AppSettings | None = None,
        pdf_service: PdfService | None = None,
    ) -> None:
        self.settings = settings or AppSettings()
        self.pdf_service = pdf_service or PdfService(settings=self.settings)

    def validate_flattened_pdf(
        self,
        output_path: Path,
        *,
        expected_page_count: int,
        regions: list[RedactionRegion],
        selected_texts: list[str],
        pre_flatten_images: dict[int, Image.Image] | None = None,
        expected_fill_max_luma: float = 35.0,
        min_opaque_pixel_ratio: float = 0.90,
        max_visual_mae: float = 8.0,
    ) -> ValidationResult:
        """Valida o arquivo gerado antes de promovê-lo para o destino final."""
        checks: list[ValidationCheck] = []
        warnings: list[str] = []

        # 1. Arquivo abre sem erro
        try:
            doc = pymupdf.open(str(output_path), filetype="pdf")
        except Exception as exc:
            checks.append(
                ValidationCheck(
                    name="pdf_opens_cleanly",
                    passed=False,
                    detail=f"Falha ao abrir o PDF gerado ({type(exc).__name__}).",
                )
            )
            return ValidationResult(passed=False, checks=checks, warnings=warnings)

        try:
            checks.append(
                ValidationCheck(
                    name="pdf_opens_cleanly",
                    passed=bool(doc.is_pdf),
                    detail="PDF de saída aberto e reconhecido com sucesso."
                    if doc.is_pdf
                    else "Arquivo de saída não é reconhecido como PDF válido.",
                )
            )

            # 2. Número de páginas esperado
            page_count_ok = doc.page_count == expected_page_count
            checks.append(
                ValidationCheck(
                    name="expected_page_count",
                    passed=page_count_ok,
                    detail=f"Páginas: {doc.page_count} (esperado: {expected_page_count}).",
                )
            )

            # 3. Nenhum texto nativo residual + busca pelos valores selecionados
            extracted_texts: list[str] = []
            for idx in range(doc.page_count):
                page = doc.load_page(idx)
                extracted_texts.append(page.get_text("text") or "")

            combined_text = "\n".join(extracted_texts)
            no_residual_text = combined_text.strip() == ""
            checks.append(
                ValidationCheck(
                    name="no_residual_native_text",
                    passed=no_residual_text,
                    detail="Nenhum texto nativo residual encontrado no PDF achatado."
                    if no_residual_text
                    else "Texto nativo residual detectado no PDF achatado.",
                )
            )

            combined_lower = combined_text.lower()
            leaked_count = sum(
                1 for val in selected_texts if val.strip() and val.strip().lower() in combined_lower
            )
            checks.append(
                ValidationCheck(
                    name="no_selected_values_in_text",
                    passed=leaked_count == 0,
                    detail="Nenhum trecho selecionado encontrado na camada de texto."
                    if leaked_count == 0
                    else f"{leaked_count} valor(es) selecionado(s) ainda presente(s) no texto.",
                )
            )

            # 4. Nenhum anexo embutido
            emb_count = doc.embfile_count()
            checks.append(
                ValidationCheck(
                    name="no_embedded_files",
                    passed=emb_count == 0,
                    detail="Nenhum anexo embutido encontrado."
                    if emb_count == 0
                    else f"{emb_count} anexo(s) embutido(s) encontrado(s) na saída.",
                )
            )

            # 5. Nenhuma anotação, link ou formulário
            annot_count = 0
            widget_count = 0
            link_count = 0
            for idx in range(doc.page_count):
                page = doc.load_page(idx)
                annot_count += sum(1 for _ in (page.annots() or []))
                widget_count += sum(1 for _ in (page.widgets() or []))
                link_count += len(page.get_links() or [])
            clean_objects = (annot_count + widget_count + link_count) == 0
            checks.append(
                ValidationCheck(
                    name="no_annotations_forms_or_links",
                    passed=clean_objects,
                    detail="Nenhuma anotação, link ou campo de formulário presente."
                    if clean_objects
                    else (
                        f"Objetos residuais detectados: {annot_count} anotação(ões), "
                        f"{widget_count} campo(s) de formulário, {link_count} link(s)."
                    ),
                )
            )

            # 6. Camadas OCG removidas
            ocgs = doc.get_ocgs() or {}
            checks.append(
                ValidationCheck(
                    name="no_optional_content_layers",
                    passed=len(ocgs) == 0,
                    detail="Nenhuma camada opcional (OCG) presente."
                    if not ocgs
                    else f"{len(ocgs)} camada(s) opcional(is) encontrada(s).",
                )
            )

            # 7. Metadados sanitizados
            meta = doc.metadata or {}
            dirty_keys = [k for k in _SENSITIVE_META_KEYS if str(meta.get(k) or "").strip()]
            has_xmp = bool(doc.get_xml_metadata())
            meta_clean = not dirty_keys and not has_xmp
            checks.append(
                ValidationCheck(
                    name="clean_metadata",
                    passed=meta_clean,
                    detail="Metadados originais e XMP sanitizados com sucesso."
                    if meta_clean
                    else f"Metadados residuais detectados (chaves={dirty_keys}, xmp={has_xmp}).",
                )
            )

            # 8 e 9. Verificação visual das regiões cobertas e comparação com render pré-achatamento
            regions_by_page: dict[int, list[RedactionRegion]] = defaultdict(list)
            for region in regions:
                regions_by_page[region.page_number].append(region)

            uncovered_regions = 0
            visual_mismatch_pages: list[int] = []

            for idx in range(doc.page_count):
                page_number = idx + 1
                page = doc.load_page(idx)
                page_regions = regions_by_page.get(page_number, [])
                ref_img = pre_flatten_images.get(page_number) if pre_flatten_images else None

                if not page_regions and ref_img is None:
                    continue

                pix = self.pdf_service.render_fitz_page(page, dpi=self.settings.export_flatten_dpi)
                with Image.open(BytesIO(pix.tobytes("png"))) as rendered:
                    out_img = rendered.convert("RGB")

                if page_regions:
                    uncovered_regions += self._count_uncovered_regions(
                        out_img=out_img,
                        page_rect=(
                            float(page.rect.x0),
                            float(page.rect.y0),
                            float(page.rect.x1),
                            float(page.rect.y1),
                        ),
                        regions=page_regions,
                        max_luma=expected_fill_max_luma,
                        min_ratio=min_opaque_pixel_ratio,
                    )

                if ref_img is not None:
                    mae = self._compute_visual_mae(ref_img, out_img)
                    if mae > max_visual_mae:
                        visual_mismatch_pages.append(page_number)

            checks.append(
                ValidationCheck(
                    name="redacted_regions_opaque_in_output",
                    passed=uncovered_regions == 0,
                    detail=f"Todas as {len(regions)} região(ões) aparecem opacas na imagem final."
                    if uncovered_regions == 0
                    else (
                        f"{uncovered_regions} região(ões) não atingiram cobertura opaca "
                        "esperada na imagem final."
                    ),
                )
            )

            if pre_flatten_images is not None:
                checks.append(
                    ValidationCheck(
                        name="visual_consistency_with_redacted_render",
                        passed=len(visual_mismatch_pages) == 0,
                        detail="Renderização final consistente com as páginas redigidas."
                        if not visual_mismatch_pages
                        else (
                            "Divergência visual detectada após achatamento na(s) página(s): "
                            f"{visual_mismatch_pages}."
                        ),
                    )
                )

            all_passed = all(check.passed for check in checks)
            logger.info(
                "Validação do PDF anonimizado finalizada: passed=%s (%d verificações).",
                all_passed,
                len(checks),
            )
            return ValidationResult(passed=all_passed, checks=checks, warnings=warnings)
        finally:
            doc.close()

    @staticmethod
    def _count_uncovered_regions(
        *,
        out_img: Image.Image,
        page_rect: tuple[float, float, float, float],
        regions: list[RedactionRegion],
        max_luma: float,
        min_ratio: float,
    ) -> int:
        rx0, ry0, rx1, ry1 = page_rect
        rect_w = max(1.0, rx1 - rx0)
        rect_h = max(1.0, ry1 - ry0)
        img_w, img_h = out_img.size
        gray = np.asarray(out_img.convert("L"), dtype=np.float32)

        uncovered = 0
        for region in regions:
            b = region.bbox
            px0 = round(((b.x0 - rx0) / rect_w) * img_w)
            py0 = round(((b.y0 - ry0) / rect_h) * img_h)
            px1 = round(((b.x1 - rx0) / rect_w) * img_w)
            py1 = round(((b.y1 - ry0) / rect_h) * img_h)

            # Recua 1 pixel na borda para evitar antialiasing de fronteira em caixas pequenas
            ix0 = max(0, min(img_w - 1, px0 + 1 if (px1 - px0) > 4 else px0))
            iy0 = max(0, min(img_h - 1, py0 + 1 if (py1 - py0) > 4 else py0))
            ix1 = max(ix0 + 1, min(img_w, px1 - 1 if (px1 - px0) > 4 else px1))
            iy1 = max(iy0 + 1, min(img_h, py1 - 1 if (py1 - py0) > 4 else py1))

            crop = gray[iy0:iy1, ix0:ix1]
            if crop.size == 0:
                uncovered += 1
                continue

            dark_ratio = float(np.mean(crop <= max_luma))
            if dark_ratio < min_ratio:
                uncovered += 1

        return uncovered

    @staticmethod
    def _compute_visual_mae(ref_img: Image.Image, out_img: Image.Image) -> float:
        ref_rgb = ref_img.convert("RGB")
        out_rgb = out_img.convert("RGB")
        if ref_rgb.size != out_rgb.size:
            out_rgb = out_rgb.resize(ref_rgb.size, Image.Resampling.BILINEAR)
        arr_ref = np.asarray(ref_rgb, dtype=np.float32)
        arr_out = np.asarray(out_rgb, dtype=np.float32)
        return float(np.mean(np.abs(arr_ref - arr_out)))
