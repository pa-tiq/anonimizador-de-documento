"""Camada de domínio — modelos tipados e exceções."""

from anonimizador.domain.detection import (
    BoundingBox,
    Detection,
    DetectionCategory,
    DetectionSource,
    RedactionRegion,
    ReviewStatus,
)
from anonimizador.domain.exceptions import (
    AnonimizadorError,
    DetectionError,
    DocumentLimitError,
    EncryptedDocumentError,
    ExportValidationError,
    InvalidDocumentError,
    OcrProcessingError,
    OcrUnavailableError,
    RedactionMappingError,
)
from anonimizador.domain.models import (
    DocumentJob,
    ExtractionMethod,
    ExtractionQuality,
    PageContent,
    ProcessingReport,
    ProcessingStatus,
    ValidationCheck,
    ValidationResult,
    WordBox,
)

__all__ = [
    "AnonimizadorError",
    "BoundingBox",
    "Detection",
    "DetectionCategory",
    "DetectionError",
    "DetectionSource",
    "DocumentJob",
    "DocumentLimitError",
    "EncryptedDocumentError",
    "ExportValidationError",
    "ExtractionMethod",
    "ExtractionQuality",
    "InvalidDocumentError",
    "OcrProcessingError",
    "OcrUnavailableError",
    "PageContent",
    "ProcessingReport",
    "ProcessingStatus",
    "RedactionMappingError",
    "RedactionRegion",
    "ReviewStatus",
    "ValidationCheck",
    "ValidationResult",
    "WordBox",
]
