"""Serviço de leitura, validação segura e renderização de documentos PDF via PyMuPDF."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

import pymupdf
from PIL import Image

from anonimizador.config.settings import AppSettings
from anonimizador.domain.exceptions import (
    DocumentLimitError,
    EncryptedDocumentError,
    InvalidDocumentError,
)

logger = logging.getLogger(__name__)

PDF_MAGIC_PREFIX = b"%PDF-"


@dataclass(frozen=True, slots=True)
class PdfMetadataSummary:
    """Metadados técnicos seguros sobre o documento (sem dados pessoais)."""

    page_count: int
    file_size_bytes: int
    is_encrypted: bool
    has_digital_signatures: bool
    has_embedded_files: bool


class PdfService:
    """Encapsula abertura validada e renderização segura de PDFs (somente leitura)."""

    def __init__(self, settings: AppSettings | None = None) -> None:
        self.settings = settings or AppSettings()

    def validate_file_path(self, path: Path) -> int:
        """Valida existência, extensão, assinatura mágica PDF e tamanho do arquivo."""
        if not path.exists() or not path.is_file():
            raise InvalidDocumentError(
                "O arquivo selecionado não existe ou não é um arquivo válido."
            )

        if path.suffix.lower() != ".pdf":
            raise InvalidDocumentError("Apenas arquivos com extensão .pdf são suportados.")

        file_size = path.stat().st_size
        if file_size == 0:
            raise InvalidDocumentError("O arquivo PDF está vazio.")

        if file_size > self.settings.max_pdf_size_bytes:
            max_mb = self.settings.max_pdf_size_bytes / (1024 * 1024)
            raise DocumentLimitError(
                f"O arquivo excede o limite máximo permitido de {max_mb:.0f} MB."
            )

        try:
            with path.open("rb") as fh:
                header = fh.read(1024)
        except OSError as exc:
            raise InvalidDocumentError("Não foi possível ler o arquivo selecionado.") from exc

        if PDF_MAGIC_PREFIX not in header:
            raise InvalidDocumentError(
                "O conteúdo do arquivo não corresponde a um documento PDF válido."
            )

        return file_size

    @contextmanager
    def open_document(
        self,
        path: Path,
        password: str | None = None,
    ) -> Iterator[pymupdf.Document]:
        """Abre um PDF em modo somente leitura com validações de integridade, senha e limites."""
        self.validate_file_path(path)

        try:
            doc = pymupdf.open(str(path), filetype="pdf")
        except Exception as exc:
            logger.warning("Falha ao abrir documento PDF: %s", type(exc).__name__)
            raise InvalidDocumentError(
                "O documento PDF está corrompido ou em um formato inválido."
            ) from exc

        try:
            if not doc.is_pdf:
                raise InvalidDocumentError("O arquivo não é um documento PDF válido.")

            if doc.needs_pass:
                if password is None:
                    raise EncryptedDocumentError("Este documento PDF está protegido por senha.")
                auth_result = doc.authenticate(password)
                if auth_result == 0:
                    raise EncryptedDocumentError("Senha incorreta para abrir o documento PDF.")

            page_count = doc.page_count
            if page_count <= 0:
                raise InvalidDocumentError("O documento PDF não possui páginas.")

            if page_count > self.settings.max_pdf_pages:
                raise DocumentLimitError(
                    f"O documento possui {page_count} páginas, acima do limite de "
                    f"{self.settings.max_pdf_pages} páginas."
                )

            yield doc
        finally:
            doc.close()

    def inspect_document(
        self,
        path: Path,
        password: str | None = None,
    ) -> PdfMetadataSummary:
        """Lê informações técnicas seguras do documento sem alterar o arquivo original."""
        file_size = self.validate_file_path(path)
        was_encrypted = False
        try:
            probe = pymupdf.open(str(path), filetype="pdf")
        except Exception as exc:
            logger.warning("Falha ao abrir documento PDF: %s", type(exc).__name__)
            raise InvalidDocumentError(
                "O documento PDF está corrompido ou em um formato inválido."
            ) from exc
        try:
            was_encrypted = bool(probe.is_encrypted or probe.needs_pass)
        finally:
            probe.close()

        with self.open_document(path, password=password) as doc:
            has_signatures = self._detect_digital_signatures(doc)
            has_embedded = doc.embfile_count() > 0
            return PdfMetadataSummary(
                page_count=doc.page_count,
                file_size_bytes=file_size,
                is_encrypted=was_encrypted,
                has_digital_signatures=has_signatures,
                has_embedded_files=has_embedded,
            )

    def render_page_png(
        self,
        path: Path,
        page_number: int,
        dpi: int | None = None,
        password: str | None = None,
    ) -> bytes:
        """Renderiza uma página (1-indexed) para bytes PNG, respeitando limite de pixels."""
        target_dpi = dpi or self.settings.preview_dpi
        with self.open_document(path, password=password) as doc:
            page = self._get_page(doc, page_number)
            pix = self.render_fitz_page(page, dpi=target_dpi)
            return bytes(pix.tobytes("png"))

    def render_page_image(
        self,
        path: Path,
        page_number: int,
        dpi: int | None = None,
        password: str | None = None,
    ) -> Image.Image:
        """Renderiza uma página (1-indexed) para uma imagem Pillow RGB."""
        png_bytes = self.render_page_png(path, page_number=page_number, dpi=dpi, password=password)
        with Image.open(BytesIO(png_bytes)) as img:
            return img.convert("RGB")

    def render_fitz_page(self, page: pymupdf.Page, dpi: int) -> pymupdf.Pixmap:
        """Renderiza um objeto fitz.Page controlando o teto de pixels para evitar DoS."""
        rect = page.rect
        if rect.width <= 0 or rect.height <= 0:
            raise InvalidDocumentError("Dimensões inválidas da página PDF.")

        effective_dpi = self.compute_safe_dpi(rect.width, rect.height, dpi)
        scale = effective_dpi / 72.0
        matrix = pymupdf.Matrix(scale, scale)
        return page.get_pixmap(matrix=matrix, alpha=False)

    def compute_safe_dpi(self, width_pt: float, height_pt: float, requested_dpi: int) -> float:
        """Reduz o DPI proporcionalmente se a renderização exceder `max_render_pixels`."""
        scale = requested_dpi / 72.0
        est_pixels = (width_pt * scale) * (height_pt * scale)
        if est_pixels <= self.settings.max_render_pixels:
            return float(requested_dpi)

        ratio = (self.settings.max_render_pixels / est_pixels) ** 0.5
        safe_dpi = max(36.0, requested_dpi * ratio)
        logger.warning(
            "DPI reduzido de %d para %.1f devido ao limite de pixels da página.",
            requested_dpi,
            safe_dpi,
        )
        return safe_dpi

    @staticmethod
    def _get_page(doc: pymupdf.Document, page_number: int) -> pymupdf.Page:
        if page_number < 1 or page_number > doc.page_count:
            raise InvalidDocumentError(
                f"Número de página fora do intervalo: {page_number} (total: {doc.page_count})."
            )
        return doc.load_page(page_number - 1)

    @staticmethod
    def _detect_digital_signatures(doc: pymupdf.Document) -> bool:
        """Verifica se há campos de assinatura digital no PDF."""
        try:
            sig_type = getattr(pymupdf, "PDF_WIDGET_TYPE_SIGNATURE", 6)
            for idx in range(doc.page_count):
                page = doc.load_page(idx)
                for widget in page.widgets() or []:
                    if widget.field_type == sig_type:
                        return True
        except Exception:
            return False
        return False
