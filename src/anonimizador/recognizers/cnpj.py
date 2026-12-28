"""Reconhecedor Presidio de CNPJ brasileiro com validação dos dígitos verificadores."""

from __future__ import annotations

from typing import ClassVar

from presidio_analyzer import Pattern, PatternRecognizer

from anonimizador.recognizers.validators import is_valid_cnpj


class CnpjRecognizer(PatternRecognizer):
    """Detecta CNPJs formatados e não formatados validando dígitos verificadores."""

    PATTERNS: ClassVar[list[Pattern]] = [
        Pattern(
            name="cnpj_formatted",
            regex=r"(?<!\d)\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}(?!\d)",
            score=0.94,
        ),
        Pattern(
            name="cnpj_compact",
            regex=r"(?<!\d)\d{14}(?!\d)",
            score=0.65,
        ),
    ]

    CONTEXT: ClassVar[list[str]] = [
        "cnpj",
        "c.n.p.j",
        "empresa",
        "razão social",
        "pessoa jurídica",
        "filial",
        "matriz",
        "inscrita",
    ]

    def __init__(self) -> None:
        super().__init__(
            supported_entity="CNPJ",
            name="BrazilianCnpjRecognizer",
            supported_language="pt",
            patterns=list(self.PATTERNS),
            context=list(self.CONTEXT),
        )

    def validate_result(self, pattern_text: str) -> bool:
        return is_valid_cnpj(pattern_text)
