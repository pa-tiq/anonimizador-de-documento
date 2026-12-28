"""Configurações validadas do aplicativo."""

from __future__ import annotations

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from anonimizador.config import defaults


class AppSettings(BaseSettings):
    """Preferências e limites configuráveis localmente (sem telemetria)."""

    model_config = SettingsConfigDict(
        env_prefix="ANONIMIZADOR_",
        env_file=None,
        extra="ignore",
    )

    app_name: str = defaults.APP_NAME
    log_level: str = defaults.DEFAULT_LOG_LEVEL

    # Limites de entrada PDF
    max_pdf_size_bytes: int = Field(default=defaults.MAX_PDF_SIZE_BYTES, ge=1024)
    max_pdf_pages: int = Field(default=defaults.MAX_PDF_PAGES, ge=1)
    max_render_pixels: int = Field(default=defaults.MAX_RENDER_PIXELS, ge=100_000)

    # Limites de avaliação de extração nativa vs. OCR
    min_native_alnum_chars: int = Field(default=defaults.MIN_NATIVE_ALNUM_CHARS, ge=0)
    min_native_words: int = Field(default=defaults.MIN_NATIVE_WORDS, ge=0)
    max_invalid_char_ratio: float = Field(
        default=defaults.MAX_INVALID_CHAR_RATIO,
        ge=0.0,
        le=1.0,
    )

    # OCR local
    ocr_enabled: bool = True
    ocr_dpi: int = Field(default=defaults.DEFAULT_OCR_DPI, ge=72, le=600)
    ocr_languages: str = defaults.DEFAULT_OCR_LANGUAGES
    min_ocr_word_confidence: float = Field(
        default=defaults.MIN_OCR_WORD_CONFIDENCE,
        ge=0.0,
        le=100.0,
    )
    low_ocr_page_confidence: float = Field(
        default=defaults.LOW_OCR_PAGE_CONFIDENCE,
        ge=0.0,
        le=100.0,
    )
    tesseract_cmd: str | None = None
    tessdata_dir: Path | None = None

    # Detecção de PII configurável
    custom_registry_patterns: list[str] = Field(default_factory=list)
    custom_rg_patterns: list[str] = Field(default_factory=list)
    enable_person_heuristic: bool = True
    enable_address_experimental: bool = False

    # Exportação e redaction
    preview_dpi: int = Field(default=defaults.PREVIEW_DEFAULT_DPI, ge=72, le=300)
    export_flatten_dpi: int = Field(default=defaults.EXPORT_FLATTEN_DPI, ge=100, le=400)
    redaction_padding_pt: float = Field(default=defaults.REDACTION_PADDING_PT, ge=0.0, le=10.0)
