"""Modelos de detecção e revisão de dados pessoais (independentes de UI)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from uuid import uuid4


class DetectionCategory(StrEnum):
    """Categorias de dados pessoais suportadas."""

    CPF = "CPF"
    CNPJ = "CNPJ"
    EMAIL = "EMAIL"
    PHONE = "PHONE"
    PERSON = "PERSON"
    RG = "RG"
    ADDRESS = "ADDRESS"
    REGISTRY_NUMBER = "REGISTRY_NUMBER"
    MANUAL = "MANUAL"

    @property
    def label_pt(self) -> str:
        """Rótulo amigável em português brasileiro para a interface."""
        labels = {
            DetectionCategory.CPF: "CPF",
            DetectionCategory.CNPJ: "CNPJ",
            DetectionCategory.EMAIL: "E-mail",
            DetectionCategory.PHONE: "Telefone",
            DetectionCategory.PERSON: "Nome de pessoa",
            DetectionCategory.RG: "RG",
            DetectionCategory.ADDRESS: "Endereço (experimental)",
            DetectionCategory.REGISTRY_NUMBER: "Matrícula / ID",
            DetectionCategory.MANUAL: "Região manual",
        }
        return labels[self]


class DetectionSource(StrEnum):
    """Origem técnica de uma detecção."""

    REGEX = "regex"
    PRESIDIO = "presidio"
    OCR = "ocr"
    HEURISTIC = "heuristic"
    MANUAL = "manual"


class ReviewStatus(StrEnum):
    """Estado de revisão humana de uma detecção."""

    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


@dataclass(frozen=True, slots=True)
class BoundingBox:
    """Retângulo em coordenadas de página PDF (pontos, origem no canto superior esquerdo)."""

    x0: float
    y0: float
    x1: float
    y1: float

    def __post_init__(self) -> None:
        if self.x1 < self.x0 or self.y1 < self.y0:
            raise ValueError(f"BoundingBox inválida: ({self.x0}, {self.y0}, {self.x1}, {self.y1})")

    @property
    def width(self) -> float:
        return self.x1 - self.x0

    @property
    def height(self) -> float:
        return self.y1 - self.y0

    @property
    def area(self) -> float:
        return self.width * self.height

    @property
    def is_empty(self) -> bool:
        return self.width <= 0.0 or self.height <= 0.0

    def expand(self, padding: float) -> BoundingBox:
        """Expande igualmente os quatro lados por `padding` pontos."""
        pad = max(0.0, padding)
        return BoundingBox(
            x0=self.x0 - pad,
            y0=self.y0 - pad,
            x1=self.x1 + pad,
            y1=self.y1 + pad,
        )

    def clip(
        self,
        max_x: float,
        max_y: float,
        min_x: float = 0.0,
        min_y: float = 0.0,
    ) -> BoundingBox:
        """Restringe o retângulo aos limites da página."""
        x0 = min(max(self.x0, min_x), max_x)
        y0 = min(max(self.y0, min_y), max_y)
        x1 = min(max(self.x1, x0), max_x)
        y1 = min(max(self.y1, y0), max_y)
        return BoundingBox(x0=x0, y0=y0, x1=x1, y1=y1)

    def intersects(self, other: BoundingBox) -> bool:
        return not (
            self.x1 < other.x0 or other.x1 < self.x0 or self.y1 < other.y0 or other.y1 < self.y0
        )

    def union(self, other: BoundingBox) -> BoundingBox:
        return BoundingBox(
            x0=min(self.x0, other.x0),
            y0=min(self.y0, other.y0),
            x1=max(self.x1, other.x1),
            y1=max(self.y1, other.y1),
        )

    def to_tuple(self) -> tuple[float, float, float, float]:
        return (self.x0, self.y0, self.x1, self.y1)


@dataclass(slots=True)
class Detection:
    """Ocorrência detectada (ou marcada manualmente) aguardando revisão humana."""

    page_number: int  # 1-indexed
    category: DetectionCategory
    text: str
    char_start: int | None
    char_end: int | None
    boxes: list[BoundingBox] = field(default_factory=list)
    confidence: float = 1.0
    source: DetectionSource = DetectionSource.REGEX
    selected: bool = False  # Human-in-the-loop: nunca remover sem confirmação explícita
    review_status: ReviewStatus = ReviewStatus.PENDING
    from_ocr: bool = False
    id: str = field(default_factory=lambda: uuid4().hex[:12])
    warning: str | None = None

    @property
    def has_valid_boxes(self) -> bool:
        return bool(self.boxes) and all(not box.is_empty for box in self.boxes)

    def set_selected(self, value: bool) -> None:
        self.selected = value
        self.review_status = ReviewStatus.APPROVED if value else ReviewStatus.REJECTED


@dataclass(frozen=True, slots=True)
class RedactionRegion:
    """Região geométrica pronta para redaction real no PyMuPDF."""

    page_number: int  # 1-indexed
    bbox: BoundingBox
    detection_id: str
    source: DetectionSource
    category: DetectionCategory
