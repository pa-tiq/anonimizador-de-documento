"""Modelos de domínio do documento, páginas, trabalho e relatórios (sem dependência de UI)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from anonimizador.domain.detection import BoundingBox, Detection, RedactionRegion


class ExtractionMethod(StrEnum):
    """Método utilizado para obter o texto de uma página."""

    NATIVE_TEXT = "native_text"
    OCR = "ocr"
    FAILED = "failed"


class ProcessingStatus(StrEnum):
    """Estado do ciclo de vida de um trabalho de anonimização."""

    IDLE = "idle"
    LOADING = "loading"
    ANALYZING = "analyzing"
    READY_FOR_REVIEW = "ready_for_review"
    EXPORTING = "exporting"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class WordBox:
    """Palavra extraída com sua caixa delimitadora em coordenadas PDF e posição no texto."""

    text: str
    bbox: BoundingBox
    char_start: int
    char_end: int
    confidence: float = 1.0
    block_no: int = 0
    line_no: int = 0
    word_no: int = 0


@dataclass(frozen=True, slots=True)
class ExtractionQuality:
    """Métricas de qualidade da extração nativa de uma página."""

    alnum_chars: int
    word_count: int
    invalid_char_ratio: float
    has_text_blocks: bool
    text_area_ratio: float
    needs_ocr: bool
    reason: str


@dataclass(slots=True)
class PageContent:
    """Conteúdo e metadados extraídos de uma única página PDF."""

    page_number: int  # 1-indexed
    width_pt: float
    height_pt: float
    rotation: int
    text: str
    method: ExtractionMethod
    words: list[WordBox] = field(default_factory=list)
    quality: ExtractionQuality | None = None
    ocr_confidence: float | None = None
    warnings: list[str] = field(default_factory=list)
    error: str | None = None

    @property
    def is_processed(self) -> bool:
        return self.method != ExtractionMethod.FAILED and self.error is None


@dataclass(slots=True)
class DocumentJob:
    """Representa um documento PDF carregado em memória para análise e revisão."""

    source_path: Path
    page_count: int
    status: ProcessingStatus = ProcessingStatus.IDLE
    pages: list[PageContent] = field(default_factory=list)
    detections: list[Detection] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    requires_password: bool = False
    is_encrypted: bool = False
    has_digital_signatures: bool = False

    @property
    def failed_pages(self) -> list[int]:
        return [page.page_number for page in self.pages if not page.is_processed]

    @property
    def selected_detections(self) -> list[Detection]:
        return [det for det in self.detections if det.selected]

    def detections_for_page(self, page_number: int) -> list[Detection]:
        return [det for det in self.detections if det.page_number == page_number]

    def page_by_number(self, page_number: int) -> PageContent | None:
        for page in self.pages:
            if page.page_number == page_number:
                return page
        return None


@dataclass(frozen=True, slots=True)
class ValidationCheck:
    """Resultado de uma verificação automatizada individual do PDF de saída."""

    name: str
    passed: bool
    detail: str


@dataclass(slots=True)
class ValidationResult:
    """Resultado consolidado das validações de segurança pós-exportação."""

    passed: bool
    checks: list[ValidationCheck] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def failed_checks(self) -> list[ValidationCheck]:
        return [check for check in self.checks if not check.passed]


@dataclass(slots=True)
class ProcessingReport:
    """Resumo final seguro (sem texto sensível) da anonimização realizada."""

    total_pages: int
    native_text_pages: int
    ocr_pages: int
    failed_pages: list[int]
    total_detections: int
    selected_detections: int
    redactions_applied: int
    regions: list[RedactionRegion] = field(default_factory=list)
    validation: ValidationResult | None = None
    warnings: list[str] = field(default_factory=list)
    output_path: Path | None = None
