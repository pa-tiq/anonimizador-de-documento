"""Reconhecedores configuráveis de RG e matrícula / identificador funcional."""

from __future__ import annotations

import re
from typing import ClassVar

from presidio_analyzer import EntityRecognizer, Pattern, PatternRecognizer, RecognizerResult
from presidio_analyzer.nlp_engine import NlpArtifacts

_DEFAULT_RG_CONTEXT_RE = re.compile(
    r"(?i)\b(?:R\.?G\.?|Registro\s+Geral|Identidade|Carteira\s+de\s+Identidade)\s*"
    r"(?:n[º°o\.]?\s*)?[:\-]?\s*"
    r"([A-Z]{0,2}-?\d{1,2}\.?\d{3}\.?\d{3}(?:-[0-9Xx])?|\d{5,10}(?:-[0-9Xx])?)"
)

_DEFAULT_REGISTRY_CONTEXT_RE = re.compile(
    r"(?i)\b(?:Matr[íi]cula|SIAPE|Registro\s+Funcional|ID\s+Funcional|Prontu[áa]rio|OAB|CRM|CREA)\s*"
    r"(?:n[º°o\.]?\s*)?[:\-]?\s*"
    r"([A-Z]{0,3}[/-]?\d{4,12}(?:[-/][A-Z0-9]{1,3})?)"
)


class RgRecognizer(EntityRecognizer):
    """Detecta RGs exigindo contexto explícito ou padrões configurados pelo usuário."""

    def __init__(self, custom_patterns: list[str] | None = None) -> None:
        super().__init__(
            supported_entities=["RG"],
            name="BrazilianRgRecognizer",
            supported_language="pt",
        )
        self._custom_regexes = [re.compile(pat) for pat in (custom_patterns or []) if pat.strip()]

    def load(self) -> None:
        return None

    def analyze(
        self,
        text: str,
        entities: list[str],
        nlp_artifacts: NlpArtifacts | None = None,
    ) -> list[RecognizerResult]:
        if "RG" not in entities:
            return []

        results: list[RecognizerResult] = []
        for match in _DEFAULT_RG_CONTEXT_RE.finditer(text):
            val_start, val_end = match.span(1)
            results.append(
                RecognizerResult(
                    entity_type="RG",
                    start=val_start,
                    end=val_end,
                    score=0.80,
                )
            )

        for regex in self._custom_regexes:
            for match in regex.finditer(text):
                start, end = match.span()
                results.append(
                    RecognizerResult(
                        entity_type="RG",
                        start=start,
                        end=end,
                        score=0.82,
                    )
                )

        return results


class RegistryNumberRecognizer(EntityRecognizer):
    """Detecta matrículas e identificadores funcionais por contexto ou padrão do usuário."""

    def __init__(self, custom_patterns: list[str] | None = None) -> None:
        super().__init__(
            supported_entities=["REGISTRY_NUMBER"],
            name="BrazilianRegistryNumberRecognizer",
            supported_language="pt",
        )
        self._custom_regexes = [re.compile(pat) for pat in (custom_patterns or []) if pat.strip()]

    def load(self) -> None:
        return None

    def analyze(
        self,
        text: str,
        entities: list[str],
        nlp_artifacts: NlpArtifacts | None = None,
    ) -> list[RecognizerResult]:
        if "REGISTRY_NUMBER" not in entities:
            return []

        results: list[RecognizerResult] = []
        for match in _DEFAULT_REGISTRY_CONTEXT_RE.finditer(text):
            val_start, val_end = match.span(1)
            results.append(
                RecognizerResult(
                    entity_type="REGISTRY_NUMBER",
                    start=val_start,
                    end=val_end,
                    score=0.78,
                )
            )

        for regex in self._custom_regexes:
            for match in regex.finditer(text):
                start, end = match.span()
                results.append(
                    RecognizerResult(
                        entity_type="REGISTRY_NUMBER",
                        start=start,
                        end=end,
                        score=0.82,
                    )
                )

        return results


class ExperimentalAddressRecognizer(PatternRecognizer):
    """Reconhecedor experimental de endereços brasileiros (desativado por padrão)."""

    PATTERNS: ClassVar[list[Pattern]] = [
        Pattern(
            name="br_street_address",
            regex=(
                r"\b(?:Rua|Avenida|Av\.|Travessa|Alameda|Rodovia|Estrada|Praça)\s+"
                r"[A-ZÀ-Ý][A-Za-zÀ-ÿ0-9.\s]{2,45},\s*(?:n[º°o\.]?\s*)?\d{1,6}\b"
            ),
            score=0.65,
        ),
        Pattern(
            name="br_cep_with_label",
            regex=r"(?i)\bCEP[:\s]*\d{5}-?\d{3}\b",
            score=0.72,
        ),
    ]

    CONTEXT: ClassVar[list[str]] = [
        "endereço",
        "residente",
        "domiciliado",
        "bairro",
        "cep",
        "logradouro",
    ]

    def __init__(self) -> None:
        super().__init__(
            supported_entity="ADDRESS",
            name="BrazilianExperimentalAddressRecognizer",
            supported_language="pt",
            patterns=list(self.PATTERNS),
            context=list(self.CONTEXT),
        )
