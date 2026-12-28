"""Serviço de OCR local via Tesseract 5 com conversão precisa de coordenadas pixel -> PDF."""

from __future__ import annotations

import logging
import shutil
from collections.abc import Callable
from io import BytesIO
from pathlib import Path
from typing import Any

import pymupdf
import pytesseract
from PIL import Image, ImageStat

from anonimizador.config.settings import AppSettings
from anonimizador.domain.detection import BoundingBox
from anonimizador.domain.exceptions import OcrProcessingError, OcrUnavailableError
from anonimizador.domain.models import ExtractionMethod, PageContent, WordBox
from anonimizador.services.pdf_service import PdfService

logger = logging.getLogger(__name__)

OcrDataRunner = Callable[[Image.Image, str, str], dict[str, list[Any]]]
OsdRunner = Callable[[Image.Image, str], dict[str, Any]]


def unrotate_pixel_box(
    left: float,
    top: float,
    width: float,
    height: float,
    rotated_img_width: int,
    rotated_img_height: int,
    applied_cw_angle: int,
) -> tuple[float, float, float, float]:
    """Converte uma caixa (left, top, w, h) da imagem rotacionada de volta para a imagem original.

    `applied_cw_angle` é a rotação em graus no sentido horário (0, 90, 180, 270)
    que foi aplicada à imagem original antes de executar o OCR.
    Retorna `(x0, y0, x1, y1)` em coordenadas de pixel da imagem original.
    """
    x0_r = float(left)
    y0_r = float(top)
    x1_r = float(left + width)
    y1_r = float(top + height)

    angle = applied_cw_angle % 360
    if angle == 0:
        return (x0_r, y0_r, x1_r, y1_r)
    if angle == 90:
        # 90° CW: (W, H) -> (W'=H, H'=W); x' = H - y, y' = x  =>  x = y', y = H - x'
        orig_h = float(rotated_img_width)
        return (y0_r, orig_h - x1_r, y1_r, orig_h - x0_r)
    if angle == 180:
        # 180° CW: (W, H) -> (W, H); x' = W - x, y' = H - y
        orig_w = float(rotated_img_width)
        orig_h = float(rotated_img_height)
        return (orig_w - x1_r, orig_h - y1_r, orig_w - x0_r, orig_h - y0_r)
    if angle == 270:
        # 270° CW (90° CCW): (W, H) -> (W'=H, H'=W); x' = y, y' = W - x  =>  x = W - y', y = x'
        orig_w = float(rotated_img_height)
        return (orig_w - y1_r, x0_r, orig_w - y0_r, x1_r)

    raise ValueError(f"Ângulo de rotação não suportado: {applied_cw_angle}")


def ocr_pixel_box_to_pdf_bbox(
    pixel_x0: float,
    pixel_y0: float,
    pixel_x1: float,
    pixel_y1: float,
    image_width: int,
    image_height: int,
    page_rect: tuple[float, float, float, float],
) -> BoundingBox:
    """Converte uma caixa em pixels do pixmap renderizado para coordenadas da página PDF.

    Leva em conta dimensões reais do pixmap (independente de DPI reduzido),
    rotação já refletida em `page.rect` e eventual `CropBox` com origem diferente de (0, 0).
    """
    if image_width <= 0 or image_height <= 0:
        raise ValueError("Dimensões de imagem inválidas para conversão de coordenadas.")

    rx0, ry0, rx1, ry1 = page_rect
    rect_w = rx1 - rx0
    rect_h = ry1 - ry0

    scale_x = rect_w / float(image_width)
    scale_y = rect_h / float(image_height)

    x0 = rx0 + pixel_x0 * scale_x
    y0 = ry0 + pixel_y0 * scale_y
    x1 = rx0 + pixel_x1 * scale_x
    y1 = ry0 + pixel_y1 * scale_y

    nx0, nx1 = (x0, x1) if x0 <= x1 else (x1, x0)
    ny0, ny1 = (y0, y1) if y0 <= y1 else (y1, y0)
    return BoundingBox(x0=nx0, y0=ny0, x1=nx1, y1=ny1).clip(
        max_x=rx1,
        max_y=ry1,
        min_x=rx0,
        min_y=ry0,
    )


def rotate_image_clockwise(image: Image.Image, cw_angle: int) -> Image.Image:
    """Rotaciona uma imagem Pillow no sentido horário em múltiplos de 90°."""
    angle = cw_angle % 360
    if angle == 0:
        return image
    if angle == 90:
        return image.transpose(Image.Transpose.ROTATE_270)
    if angle == 180:
        return image.transpose(Image.Transpose.ROTATE_180)
    if angle == 270:
        return image.transpose(Image.Transpose.ROTATE_90)
    raise ValueError(f"Ângulo de rotação não suportado: {cw_angle}")


def is_blank_image(image: Image.Image, std_threshold: float = 2.0) -> bool:
    """Detecta se uma imagem renderizada é praticamente uniforme (página em branco)."""
    gray = image.convert("L")
    stat = ImageStat.Stat(gray)
    return bool(stat.stddev and stat.stddev[0] < std_threshold)


class OcrService:
    """Executa OCR local com Tesseract 5 e devolve texto e coordenadas alinhadas ao PDF."""

    def __init__(
        self,
        settings: AppSettings | None = None,
        pdf_service: PdfService | None = None,
        ocr_runner: OcrDataRunner | None = None,
        osd_runner: OsdRunner | None = None,
    ) -> None:
        self.settings = settings or AppSettings()
        self.pdf_service = pdf_service or PdfService(settings=self.settings)
        self._ocr_runner = ocr_runner
        self._osd_runner = osd_runner

    def find_tesseract_binary(self) -> str | None:
        """Localiza o executável local do Tesseract."""
        if self.settings.tesseract_cmd:
            candidate = Path(self.settings.tesseract_cmd)
            if candidate.exists():
                return str(candidate)
            found = shutil.which(self.settings.tesseract_cmd)
            if found:
                return found
            return None
        return shutil.which("tesseract")

    def find_tessdata_dir(self) -> Path | None:
        """Retorna diretório tessdata configurado ou embutido nos recursos do pacote."""
        if self.settings.tessdata_dir and self.settings.tessdata_dir.is_dir():
            return self.settings.tessdata_dir

        bundled = Path(__file__).resolve().parent.parent / "resources" / "tessdata"
        if bundled.is_dir() and any(bundled.glob("*.traineddata")):
            return bundled
        return None

    def is_available(self) -> bool:
        """Indica se o OCR local está disponível (ou se há um runner injetado para testes)."""
        if self._ocr_runner is not None:
            return True
        return self.find_tesseract_binary() is not None

    def _build_tesseract_config(self) -> str:
        parts = ["--psm 3"]
        tessdata_dir = self.find_tessdata_dir()
        if tessdata_dir is not None:
            parts.append(f'--tessdata-dir "{tessdata_dir}"')
        return " ".join(parts)

    def _configure_pytesseract(self) -> None:
        binary = self.find_tesseract_binary()
        if binary is None:
            raise OcrUnavailableError(
                "Tesseract OCR não encontrado localmente. Instale o Tesseract 5 "
                "com os dados de idioma 'por' (e opcionalmente 'eng') para processar "
                "páginas digitalizadas."
            )
        pytesseract.pytesseract.tesseract_cmd = binary

    def _resolve_languages(self) -> str:
        """Resolve os idiomas disponíveis localmente conforme configuração."""
        if self._ocr_runner is not None:
            return self.settings.ocr_languages

        self._configure_pytesseract()
        config = ""
        tessdata_dir = self.find_tessdata_dir()
        if tessdata_dir is not None:
            config = f'--tessdata-dir "{tessdata_dir}"'

        try:
            installed = set(pytesseract.get_languages(config=config))
        except Exception as exc:
            raise OcrUnavailableError(
                "Não foi possível consultar os idiomas instalados do Tesseract."
            ) from exc

        requested = [
            lang.strip() for lang in self.settings.ocr_languages.split("+") if lang.strip()
        ]
        available = [lang for lang in requested if lang in installed]
        if not available:
            raise OcrUnavailableError(
                f"Idiomas de OCR solicitados ({self.settings.ocr_languages}) não estão "
                "instalados localmente no Tesseract."
            )
        return "+".join(available)

    def _detect_orientation_cw(self, image: Image.Image, config: str) -> int:
        """Tenta detectar orientação (0, 90, 180, 270) via OSD; falha com segurança para 0°."""
        try:
            if self._osd_runner is not None:
                osd = self._osd_runner(image, config)
            else:
                osd = pytesseract.image_to_osd(
                    image,
                    config=config,
                    output_type=pytesseract.Output.DICT,
                )
            rotate = int(osd.get("rotate", 0))
            if rotate in {0, 90, 180, 270}:
                return rotate
        except Exception:
            logger.debug("OSD indisponível para esta página; mantendo orientação 0°.")
        return 0

    def ocr_page(self, page: pymupdf.Page, page_number: int) -> PageContent:
        """Renderiza a página localmente e executa OCR com extração de caixas de palavras."""
        rect = page.rect
        page_rect_tuple = (float(rect.x0), float(rect.y0), float(rect.x1), float(rect.y1))
        width_pt = float(rect.width)
        height_pt = float(rect.height)
        rotation = int(page.rotation)

        pix = self.pdf_service.render_fitz_page(page, dpi=self.settings.ocr_dpi)
        png_bytes = pix.tobytes("png")
        with Image.open(BytesIO(png_bytes)) as opened:
            image = opened.convert("RGB")

        return self.ocr_image(
            image=image,
            page_number=page_number,
            page_rect=page_rect_tuple,
            page_rotation=rotation,
            width_pt=width_pt,
            height_pt=height_pt,
        )

    def ocr_image(
        self,
        image: Image.Image,
        page_number: int,
        page_rect: tuple[float, float, float, float],
        page_rotation: int = 0,
        width_pt: float | None = None,
        height_pt: float | None = None,
    ) -> PageContent:
        """Executa OCR em uma imagem já renderizada e mapeia caixas para coordenadas PDF."""
        rx0, ry0, rx1, ry1 = page_rect
        w_pt = width_pt if width_pt is not None else (rx1 - rx0)
        h_pt = height_pt if height_pt is not None else (ry1 - ry0)

        if is_blank_image(image):
            return PageContent(
                page_number=page_number,
                width_pt=w_pt,
                height_pt=h_pt,
                rotation=page_rotation,
                text="",
                method=ExtractionMethod.OCR,
                words=[],
                ocr_confidence=0.0,
                warnings=[
                    f"Página {page_number}: imagem em branco ou sem contraste suficiente para OCR."
                ],
            )

        lang = self._resolve_languages()
        config = self._build_tesseract_config()

        orig_w, orig_h = image.size
        applied_cw_angle = self._detect_orientation_cw(image, config=config)
        ocr_input = rotate_image_clockwise(image, applied_cw_angle)
        rot_w, rot_h = ocr_input.size

        try:
            if self._ocr_runner is not None:
                tsv_data = self._ocr_runner(ocr_input, lang, config)
            else:
                self._configure_pytesseract()
                tsv_data = pytesseract.image_to_data(
                    ocr_input,
                    lang=lang,
                    config=config,
                    output_type=pytesseract.Output.DICT,
                )
        except OcrUnavailableError:
            raise
        except Exception as exc:
            logger.warning("Falha no OCR local da página %d: %s", page_number, type(exc).__name__)
            raise OcrProcessingError(
                f"Falha ao executar OCR local na página {page_number}."
            ) from exc

        return self._build_page_content_from_tsv(
            tsv_data=tsv_data,
            page_number=page_number,
            page_rect=page_rect,
            page_rotation=page_rotation,
            width_pt=w_pt,
            height_pt=h_pt,
            orig_img_size=(orig_w, orig_h),
            rot_img_size=(rot_w, rot_h),
            applied_cw_angle=applied_cw_angle,
        )

    def _build_page_content_from_tsv(
        self,
        *,
        tsv_data: dict[str, list[Any]],
        page_number: int,
        page_rect: tuple[float, float, float, float],
        page_rotation: int,
        width_pt: float,
        height_pt: float,
        orig_img_size: tuple[int, int],
        rot_img_size: tuple[int, int],
        applied_cw_angle: int,
    ) -> PageContent:
        texts = tsv_data.get("text", [])
        confs = tsv_data.get("conf", [])
        lefts = tsv_data.get("left", [])
        tops = tsv_data.get("top", [])
        widths = tsv_data.get("width", [])
        heights = tsv_data.get("height", [])
        blocks = tsv_data.get("block_num", [0] * len(texts))
        lines = tsv_data.get("line_num", [0] * len(texts))
        word_nums = tsv_data.get("word_num", list(range(len(texts))))

        words: list[WordBox] = []
        text_parts: list[str] = []
        confidences: list[float] = []
        cursor = 0
        prev_block: int | None = None
        prev_line: int | None = None
        low_conf_skipped = 0

        orig_w, orig_h = orig_img_size
        rot_w, rot_h = rot_img_size

        for i in range(len(texts)):
            token = str(texts[i]).strip()
            if not token:
                continue

            try:
                conf = float(confs[i])
            except (TypeError, ValueError):
                conf = -1.0

            if conf < 0.0:
                continue
            if conf < self.settings.min_ocr_word_confidence:
                low_conf_skipped += 1
                continue

            left = float(lefts[i])
            top = float(tops[i])
            bw = float(widths[i])
            bh = float(heights[i])
            if bw <= 0 or bh <= 0:
                continue

            px0, py0, px1, py1 = unrotate_pixel_box(
                left=left,
                top=top,
                width=bw,
                height=bh,
                rotated_img_width=rot_w,
                rotated_img_height=rot_h,
                applied_cw_angle=applied_cw_angle,
            )
            bbox = ocr_pixel_box_to_pdf_bbox(
                pixel_x0=px0,
                pixel_y0=py0,
                pixel_x1=px1,
                pixel_y1=py1,
                image_width=orig_w,
                image_height=orig_h,
                page_rect=page_rect,
            )
            if bbox.is_empty:
                continue

            block_no = int(blocks[i])
            line_no = int(lines[i])
            word_no = int(word_nums[i])

            if text_parts:
                sep = "\n" if (block_no != prev_block or line_no != prev_line) else " "
                text_parts.append(sep)
                cursor += len(sep)

            start = cursor
            text_parts.append(token)
            cursor += len(token)
            end = cursor

            words.append(
                WordBox(
                    text=token,
                    bbox=bbox,
                    char_start=start,
                    char_end=end,
                    confidence=round(conf / 100.0, 4),
                    block_no=block_no,
                    line_no=line_no,
                    word_no=word_no,
                )
            )
            confidences.append(conf)
            prev_block = block_no
            prev_line = line_no

        full_text = "".join(text_parts)
        mean_conf = round(sum(confidences) / len(confidences), 2) if confidences else 0.0

        warnings: list[str] = []
        if applied_cw_angle != 0:
            warnings.append(
                f"Página {page_number}: orientação ajustada automaticamente ({applied_cw_angle}°) "
                "durante o OCR."
            )
        if not words:
            warnings.append(
                f"Página {page_number}: OCR não reconheceu texto legível. "
                "Recomenda-se revisão visual manual."
            )
        elif mean_conf < self.settings.low_ocr_page_confidence:
            warnings.append(
                f"Página {page_number}: baixa confiança média no OCR ({mean_conf:.0f}%). "
                "Revise cuidadosamente esta página."
            )
        if low_conf_skipped > 0:
            warnings.append(
                f"Página {page_number}: {low_conf_skipped} fragmento(s) com confiança muito baixa "
                "foram descartados pelo OCR."
            )

        return PageContent(
            page_number=page_number,
            width_pt=width_pt,
            height_pt=height_pt,
            rotation=page_rotation,
            text=full_text,
            method=ExtractionMethod.OCR,
            words=words,
            ocr_confidence=mean_conf,
            warnings=warnings,
        )
