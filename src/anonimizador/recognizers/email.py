"""Reconhecedor Presidio de endereços de e-mail."""

from __future__ import annotations

from typing import ClassVar

from presidio_analyzer import Pattern, PatternRecognizer


class EmailRecognizer(PatternRecognizer):
    """Detecta endereços de e-mail."""

    PATTERNS: ClassVar[list[Pattern]] = [
        Pattern(
            name="email_standard",
            regex=r"\b[a-zA-Z0-9._%+-]+@[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+\b",
            score=0.90,
        ),
    ]

    CONTEXT: ClassVar[list[str]] = [
        "email",
        "e-mail",
        "correio",
        "contato",
        "eletrônico",
    ]

    def __init__(self) -> None:
        super().__init__(
            supported_entity="EMAIL",
            name="BrazilianEmailRecognizer",
            supported_language="pt",
            patterns=list(self.PATTERNS),
            context=list(self.CONTEXT),
        )
