"""Serviço de detecção híbrida de dados pessoais com Presidio offline e mapeamento PDF."""

from __future__ import annotations

import logging
import re
from collections import defaultdict

import spacy
from presidio_analyzer import AnalyzerEngine, RecognizerRegistry, RecognizerResult
from presidio_analyzer.nlp_engine import SpacyNlpEngine
from spacy.language import Language

from anonimizador.config.settings import AppSettings
from anonimizador.domain.detection import (
    BoundingBox,
    Detection,
    DetectionCategory,
    DetectionSource,
)
from anonimizador.domain.models import DocumentJob, ExtractionMethod, PageContent, WordBox
from anonimizador.recognizers.cnpj import CnpjRecognizer
from anonimizador.recognizers.cpf import CpfRecognizer
from anonimizador.recognizers.email import EmailRecognizer
from anonimizador.recognizers.person import PortuguesePersonRecognizer
from anonimizador.recognizers.phone import BrazilianPhoneRecognizer
from anonimizador.recognizers.registry_number import (
    ExperimentalAddressRecognizer,
    RegistryNumberRecognizer,
    RgRecognizer,
)

logger = logging.getLogger(__name__)

_ENTITY_TO_CATEGORY: dict[str, DetectionCategory] = {
    "CPF": DetectionCategory.CPF,
    "CNPJ": DetectionCategory.CNPJ,
    "EMAIL": DetectionCategory.EMAIL,
    "PHONE": DetectionCategory.PHONE,
    "PERSON": DetectionCategory.PERSON,
    "RG": DetectionCategory.RG,
    "ADDRESS": DetectionCategory.ADDRESS,
    "REGISTRY_NUMBER": DetectionCategory.REGISTRY_NUMBER,
}

# Prioridade em caso de sobreposição exata ou conflito entre categorias
_CATEGORY_PRIORITY: dict[DetectionCategory, int] = {
    DetectionCategory.CPF: 100,
    DetectionCategory.CNPJ: 95,
    DetectionCategory.EMAIL: 90,
    DetectionCategory.PHONE: 85,
    DetectionCategory.RG: 80,
    DetectionCategory.REGISTRY_NUMBER: 75,
    DetectionCategory.ADDRESS: 60,
    DetectionCategory.PERSON: 50,
    DetectionCategory.MANUAL: 110,
}


class OfflinePortugueseNlpEngine(SpacyNlpEngine):
    """Engine NLP do Presidio usando `spacy.blank('pt')` 100% offline, sem downloads."""

    nlp: dict[str, Language]  # type: ignore[assignment]

    def __init__(self) -> None:
        super().__init__(models=[{"lang_code": "pt", "model_name": "pt"}])
        self.nlp = {"pt": spacy.blank("pt")}

    def load(self) -> None:
        if not self.nlp:
            self.nlp = {"pt": spacy.blank("pt")}

    def is_loaded(self) -> bool:
        return "pt" in self.nlp


def map_span_to_boxes(
    words: list[WordBox],
    char_start: int,
    char_end: int,
) -> list[BoundingBox]:
    """Mapeia um intervalo `[char_start, char_end)` de `PageContent.text` para caixas PDF.

    - Agrupa palavras na mesma linha (`block_no`, `line_no`) em uma caixa coesa por linha.
    - Quando o trecho começa ou termina no meio de uma palavra (ex.: `CPF:123.456.789-01`),
      recorta proporcionalmente o eixo X daquela palavra.
    """
    if char_end <= char_start or not words:
        return []

    line_boxes: dict[tuple[int, int], list[BoundingBox]] = defaultdict(list)

    for word in words:
        if word.char_end <= char_start:
            continue
        if word.char_start >= char_end:
            break

        overlap_start = max(char_start, word.char_start)
        overlap_end = min(char_end, word.char_end)
        if overlap_end <= overlap_start:
            continue

        word_len = max(1, word.char_end - word.char_start)
        if overlap_start == word.char_start and overlap_end == word.char_end:
            sub_box = word.bbox
        else:
            frac_start = (overlap_start - word.char_start) / word_len
            frac_end = (overlap_end - word.char_start) / word_len
            width = word.bbox.width
            sub_box = BoundingBox(
                x0=word.bbox.x0 + frac_start * width,
                y0=word.bbox.y0,
                x1=word.bbox.x0 + frac_end * width,
                y1=word.bbox.y1,
            )

        if not sub_box.is_empty:
            line_boxes[(word.block_no, word.line_no)].append(sub_box)

    merged: list[BoundingBox] = []
    for key in sorted(line_boxes.keys()):
        boxes = line_boxes[key]
        union_box = boxes[0]
        for extra in boxes[1:]:
            union_box = union_box.union(extra)
        merged.append(union_box)

    return merged


class DetectionService:
    """Orquestra a detecção híbrida de dados pessoais e mapeia resultados para coordenadas PDF."""

    def __init__(self, settings: AppSettings | None = None) -> None:
        self.settings = settings or AppSettings()
        self._analyzer = self._build_analyzer()

    def _build_analyzer(self) -> AnalyzerEngine:
        nlp_engine = OfflinePortugueseNlpEngine()
        registry = RecognizerRegistry(supported_languages=["pt"])

        registry.add_recognizer(CpfRecognizer())
        registry.add_recognizer(CnpjRecognizer())
        registry.add_recognizer(EmailRecognizer())
        registry.add_recognizer(BrazilianPhoneRecognizer())
        registry.add_recognizer(RgRecognizer(custom_patterns=self.settings.custom_rg_patterns))
        registry.add_recognizer(
            RegistryNumberRecognizer(custom_patterns=self.settings.custom_registry_patterns)
        )
        if self.settings.enable_person_heuristic:
            registry.add_recognizer(PortuguesePersonRecognizer())
        if self.settings.enable_address_experimental:
            registry.add_recognizer(ExperimentalAddressRecognizer())

        return AnalyzerEngine(
            nlp_engine=nlp_engine,
            registry=registry,
            supported_languages=["pt"],
            default_score_threshold=0.45,
        )

    def _enabled_entities(self) -> list[str]:
        entities = ["CPF", "CNPJ", "EMAIL", "PHONE", "RG", "REGISTRY_NUMBER"]
        if self.settings.enable_person_heuristic:
            entities.append("PERSON")
        if self.settings.enable_address_experimental:
            entities.append("ADDRESS")
        return entities

    def analyze_job(self, job: DocumentJob) -> list[Detection]:
        """Analisa todas as páginas processadas de um DocumentJob e popula `job.detections`."""
        all_detections: list[Detection] = []
        for page in job.pages:
            if not page.is_processed or not page.text:
                continue
            page_detections = self.analyze_page(page)
            all_detections.extend(page_detections)

        job.detections = all_detections
        logger.info(
            "Análise concluída: %d página(s), %d ocorrência(s) potencial(is).",
            len(job.pages),
            len(all_detections),
        )
        return all_detections

    def analyze_page(self, page: PageContent) -> list[Detection]:
        """Executa os reconhecedores sobre o texto de uma página e consolida sobreposições."""
        if not page.text.strip():
            return []

        raw_results = self._analyzer.analyze(
            text=page.text,
            language="pt",
            entities=self._enabled_entities(),
        )

        consolidated = self._consolidate_overlaps(raw_results)
        from_ocr = page.method == ExtractionMethod.OCR
        detections: list[Detection] = []

        for item in consolidated:
            category = _ENTITY_TO_CATEGORY.get(item.entity_type)
            if category is None:
                continue

            snippet = page.text[item.start : item.end].strip()
            if not snippet:
                continue

            boxes = map_span_to_boxes(page.words, item.start, item.end)
            warning: str | None = None
            if not boxes:
                warning = (
                    "Não foi possível mapear coordenadas seguras na página para esta ocorrência."
                )

            source = self._resolve_source(category, from_ocr=from_ocr)
            detections.append(
                Detection(
                    page_number=page.page_number,
                    category=category,
                    text=snippet,
                    char_start=item.start,
                    char_end=item.end,
                    boxes=boxes,
                    confidence=round(float(item.score), 3),
                    source=source,
                    selected=False,  # Human-in-the-loop: revisão obrigatória
                    from_ocr=from_ocr,
                    warning=warning,
                )
            )

        return detections

    def search_literal_in_job(
        self,
        job: DocumentJob,
        query: str,
        *,
        case_sensitive: bool = False,
        category: DetectionCategory = DetectionCategory.MANUAL,
        selected: bool = True,
    ) -> list[Detection]:
        """Busca manualmente todas as ocorrências literais de uma expressão no documento."""
        term = query.strip()
        if not term:
            return []

        flags = 0 if case_sensitive else re.IGNORECASE
        pattern = re.compile(re.escape(term), flags)
        found: list[Detection] = []

        for page in job.pages:
            if not page.is_processed or not page.text:
                continue
            from_ocr = page.method == ExtractionMethod.OCR
            for match in pattern.finditer(page.text):
                start, end = match.span()
                boxes = map_span_to_boxes(page.words, start, end)
                det = Detection(
                    page_number=page.page_number,
                    category=category,
                    text=page.text[start:end],
                    char_start=start,
                    char_end=end,
                    boxes=boxes,
                    confidence=1.0,
                    source=DetectionSource.MANUAL,
                    selected=selected,
                    from_ocr=from_ocr,
                    warning=(
                        None
                        if boxes
                        else "Coordenadas não localizadas automaticamente para esta ocorrência."
                    ),
                )
                if selected:
                    det.set_selected(True)
                found.append(det)

        return found

    @staticmethod
    def create_manual_region(
        page_number: int,
        bbox: BoundingBox,
        label: str = "[Região manual]",
    ) -> Detection:
        """Cria uma ocorrência manual diretamente a partir de uma caixa desenhada na UI."""
        det = Detection(
            page_number=page_number,
            category=DetectionCategory.MANUAL,
            text=label,
            char_start=None,
            char_end=None,
            boxes=[bbox],
            confidence=1.0,
            source=DetectionSource.MANUAL,
            selected=True,
        )
        det.set_selected(True)
        return det

    @staticmethod
    def _resolve_source(category: DetectionCategory, *, from_ocr: bool) -> DetectionSource:
        if from_ocr:
            return DetectionSource.OCR
        if category == DetectionCategory.PERSON:
            return DetectionSource.HEURISTIC
        return DetectionSource.PRESIDIO

    @staticmethod
    def _consolidate_overlaps(results: list[RecognizerResult]) -> list[RecognizerResult]:
        """Remove duplicatas e resolve sobreposições preservando prioridade e confiança."""
        if not results:
            return []

        def rank_key(r: RecognizerResult) -> tuple[float, int, int]:
            cat = _ENTITY_TO_CATEGORY.get(r.entity_type, DetectionCategory.PERSON)
            priority = _CATEGORY_PRIORITY.get(cat, 0)
            return (float(r.score), priority, r.end - r.start)

        ordered = sorted(results, key=rank_key, reverse=True)
        kept: list[RecognizerResult] = []

        for candidate in ordered:
            overlaps = any(
                not (candidate.end <= existing.start or candidate.start >= existing.end)
                for existing in kept
            )
            if not overlaps:
                kept.append(candidate)

        kept.sort(key=lambda r: (r.start, r.end))
        return kept
