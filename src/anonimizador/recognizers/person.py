"""Reconhecedor local de nomes de pessoas em português brasileiro (heurística + contexto)."""

from __future__ import annotations

import re
import unicodedata

from presidio_analyzer import EntityRecognizer, RecognizerResult
from presidio_analyzer.nlp_engine import NlpArtifacts

_NAME_PART = r"[A-ZÀ-Ý][a-zà-ÿ]{1,24}"
_CONNECTOR = r"(?:da|de|do|das|dos|e)"
_FULL_NAME_PATTERN = rf"{_NAME_PART}(?:\s+(?:{_CONNECTOR}\s+)?{_NAME_PART}){{1,4}}"

# Rótulos explícitos que normalmente introduzem nome de pessoa física em documentos BR
_LABELED_PERSON_RE = re.compile(
    rf"(?i)\b(?:Nome(?:\s+completo)?|Titular|Requerente|Reclamante|Reclamado|Autor|R[ée]u|"
    rf"Servidor(?:a)?|Funcion[áa]rio|Paciente|Interessado(?:a)?|Declarante|Outorgante|"
    rf"Outorgado|Contratante|Contratado|Signat[áa]rio|Respons[áa]vel|Advogado(?:a)?|"
    rf"Testemunha|Assinado\s+por|Sr\.?|Sra\.?|Dr\.?|Dra\.?)\s*[:\-]?\s*"
    rf"(?-i:({_FULL_NAME_PATTERN}))"
)

_STANDALONE_NAME_RE = re.compile(rf"\b({_FULL_NAME_PATTERN})\b")

# Palavras comuns de instituições, cargos, meses, títulos e lugares para reduzir falsos positivos
_NON_PERSON_TOKENS: frozenset[str] = frozenset(
    {
        "ministério",
        "secretaria",
        "tribunal",
        "juízo",
        "vara",
        "comarca",
        "estado",
        "município",
        "prefeitura",
        "governo",
        "república",
        "federativa",
        "brasil",
        "nacional",
        "federal",
        "estadual",
        "municipal",
        "público",
        "pública",
        "banco",
        "caixa",
        "agência",
        "instituto",
        "fundação",
        "universidade",
        "faculdade",
        "hospital",
        "clínica",
        "empresa",
        "companhia",
        "sociedade",
        "ltda",
        "s/a",
        "eireli",
        "rua",
        "avenida",
        "travessa",
        "alameda",
        "rodovia",
        "praça",
        "bairro",
        "centro",
        "cidade",
        "são",
        "paulo",
        "rio",
        "janeiro",
        "fevereiro",
        "março",
        "abril",
        "maio",
        "junho",
        "julho",
        "agosto",
        "setembro",
        "outubro",
        "novembro",
        "dezembro",
        "relatório",
        "documento",
        "contrato",
        "processo",
        "termo",
        "declaração",
        "certidão",
        "ofício",
        "memorando",
        "parecer",
        "cláusula",
        "capítulo",
        "seção",
        "anexo",
        "artigo",
        "lei",
        "decreto",
        "portaria",
        "resolução",
        "dados",
        "pessoais",
        "página",
        "cadastro",
        "registro",
        "geral",
        "pessoa",
        "física",
        "jurídica",
        "endereço",
        "telefone",
        "celular",
        "contato",
        "email",
        "matrícula",
        "código",
        "número",
        "valor",
        "total",
        "data",
        "assinatura",
        "belo",
        "horizonte",
        "porto",
        "alegre",
        "curitiba",
        "salvador",
        "fortaleza",
        "brasília",
        "recife",
        "manaus",
        "goiânia",
    }
)

_CONNECTORS_LOWER: frozenset[str] = frozenset({"da", "de", "do", "das", "dos", "e"})


def _fold_accents(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


_NON_PERSON_TOKENS_FOLDED: frozenset[str] = frozenset(
    _fold_accents(tok) for tok in _NON_PERSON_TOKENS
)


def _looks_like_person_name(candidate: str) -> bool:
    tokens = candidate.split()
    content_tokens = [tok for tok in tokens if tok.lower() not in _CONNECTORS_LOWER]
    if len(content_tokens) < 2:
        return False
    # Rejeita se qualquer token relevante estiver na lista de órgãos/termos não-pessoais
    return not any(_fold_accents(tok) in _NON_PERSON_TOKENS_FOLDED for tok in content_tokens)


class PortuguesePersonRecognizer(EntityRecognizer):
    """Detecta possíveis nomes próprios em português brasileiro de forma 100% local."""

    def __init__(self) -> None:
        super().__init__(
            supported_entities=["PERSON"],
            name="PortuguesePersonRecognizer",
            supported_language="pt",
        )

    def load(self) -> None:
        return None

    def analyze(
        self,
        text: str,
        entities: list[str],
        nlp_artifacts: NlpArtifacts | None = None,
    ) -> list[RecognizerResult]:
        if "PERSON" not in entities:
            return []

        results: list[RecognizerResult] = []
        covered_spans: list[tuple[int, int]] = []

        # 1. Nomes precedidos por rótulo explícito (alta confiança)
        for match in _LABELED_PERSON_RE.finditer(text):
            candidate = match.group(1).strip()
            if not _looks_like_person_name(candidate):
                continue
            start, end = match.span(1)
            results.append(
                RecognizerResult(
                    entity_type="PERSON",
                    start=start,
                    end=end,
                    score=0.82,
                )
            )
            covered_spans.append((start, end))

        # 2. Nomes próprios isolados (confiança moderada para revisão humana)
        for match in _STANDALONE_NAME_RE.finditer(text):
            start, end = match.span(1)
            if any(not (end <= s or start >= e) for s, e in covered_spans):
                continue
            candidate = match.group(1).strip()
            if not _looks_like_person_name(candidate):
                continue
            # Exige ao menos 2 palavras relevantes (ou conector típico de sobrenome BR)
            words = candidate.split()
            has_br_connector = any(w.lower() in _CONNECTORS_LOWER for w in words)
            score = 0.62 if (has_br_connector or len(words) >= 3) else 0.52
            results.append(
                RecognizerResult(
                    entity_type="PERSON",
                    start=start,
                    end=end,
                    score=score,
                )
            )
            covered_spans.append((start, end))

        return results
