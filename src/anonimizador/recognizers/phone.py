"""Reconhecedor Presidio de telefones brasileiros com validação de DDD e formato."""

from __future__ import annotations

from typing import ClassVar

from presidio_analyzer import Pattern, PatternRecognizer

from anonimizador.recognizers.validators import is_valid_br_phone


class BrazilianPhoneRecognizer(PatternRecognizer):
    """Detecta telefones fixos e celulares brasileiros."""

    PATTERNS: ClassVar[list[Pattern]] = [
        Pattern(
            name="br_phone_with_parentheses",
            regex=r"(?:\+55\s*)?\(\d{2}\)\s*(?:9\s?\d{4}|\d{4})[-\s]?\d{4}\b",
            score=0.88,
        ),
        Pattern(
            name="br_phone_country_or_spaced",
            regex=r"(?:\+55\s+)\d{2}\s+(?:9\s?\d{4}|\d{4})[-\s]?\d{4}\b",
            score=0.85,
        ),
        Pattern(
            name="br_phone_plain_ddd_hyphen",
            regex=r"(?<!\d)\d{2}\s+(?:9\d{4}|\d{4})-\d{4}(?!\d)",
            score=0.78,
        ),
    ]

    CONTEXT: ClassVar[list[str]] = [
        "telefone",
        "celular",
        "whatsapp",
        "fone",
        "tel",
        "contato",
        "ligar",
    ]

    def __init__(self) -> None:
        super().__init__(
            supported_entity="PHONE",
            name="BrazilianPhoneRecognizer",
            supported_language="pt",
            patterns=list(self.PATTERNS),
            context=list(self.CONTEXT),
        )

    def validate_result(self, pattern_text: str) -> bool:
        return is_valid_br_phone(pattern_text)
