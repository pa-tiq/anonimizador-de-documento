"""Reconhecedor Presidio de CPF brasileiro com validação dos dígitos verificadores."""

from __future__ import annotations

from typing import ClassVar

from presidio_analyzer import Pattern, PatternRecognizer

from anonimizador.recognizers.validators import is_valid_cpf


class CpfRecognizer(PatternRecognizer):
    """Detecta CPFs formatados e não formatados validando dígitos verificadores."""

    PATTERNS: ClassVar[list[Pattern]] = [
        Pattern(
            name="cpf_formatted",
            regex=r"(?<!\d)\d{3}\.\d{3}\.\d{3}-\d{2}(?!\d)",
            score=0.92,
        ),
        Pattern(
            name="cpf_compact",
            regex=r"(?<!\d)\d{11}(?!\d)",
            score=0.65,
        ),
    ]

    CONTEXT: ClassVar[list[str]] = [
        "cpf",
        "c.p.f",
        "cadastro",
        "pessoa física",
        "contribuinte",
        "documento",
        "titular",
        "portador",
    ]

    def __init__(self) -> None:
        super().__init__(
            supported_entity="CPF",
            name="BrazilianCpfRecognizer",
            supported_language="pt",
            patterns=list(self.PATTERNS),
            context=list(self.CONTEXT),
        )

    def validate_result(self, pattern_text: str) -> bool:
        return is_valid_cpf(pattern_text)
