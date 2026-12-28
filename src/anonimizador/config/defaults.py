"""Valores padrão e constantes globais da aplicação."""

from __future__ import annotations

APP_NAME = "Anonimizador de Documentos"
DEFAULT_LOG_LEVEL = "INFO"

# Limites de segurança para tratamento de PDFs não confiáveis
MAX_PDF_SIZE_BYTES = 100 * 1024 * 1024  # 100 MB
MAX_PDF_PAGES = 500
MAX_RENDER_PIXELS = 40_000_000  # ~40 MP por página para evitar exaustão de memória

# Limites de qualidade de extração nativa (abaixo disso, aciona OCR)
MIN_NATIVE_ALNUM_CHARS = 20
MIN_NATIVE_WORDS = 3
MAX_INVALID_CHAR_RATIO = 0.25

# Configurações padrão de OCR
DEFAULT_OCR_DPI = 300
DEFAULT_OCR_LANGUAGES = "por+eng"
MIN_OCR_WORD_CONFIDENCE = 30.0
LOW_OCR_PAGE_CONFIDENCE = 60.0

# Configurações de renderização e redaction
PREVIEW_DEFAULT_DPI = 150
EXPORT_FLATTEN_DPI = 200
REDACTION_PADDING_PT = 1.5
REDACTION_FILL_RGB = (0.0, 0.0, 0.0)
