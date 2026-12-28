"""Testes da Fase 3: reconhecedores brasileiros, Presidio offline e mapeamento para PDF."""

from __future__ import annotations

from pathlib import Path

import pytest

from anonimizador.config.settings import AppSettings
from anonimizador.domain.detection import BoundingBox, DetectionCategory
from anonimizador.domain.models import WordBox
from anonimizador.recognizers.validators import is_valid_br_phone, is_valid_cnpj, is_valid_cpf
from anonimizador.services.detection_service import DetectionService, map_span_to_boxes
from anonimizador.services.extraction_service import ExtractionService
from tests.fixtures.pdf_factory import create_text_pdf


@pytest.mark.unit
def test_cpf_validator_accepts_valid_and_rejects_invalid() -> None:
    # CPFs matematicamente válidos (sintéticos de teste)
    assert is_valid_cpf("529.982.247-25") is True
    assert is_valid_cpf("52998224725") is True
    assert is_valid_cpf("111.444.777-35") is True

    # Inválidos: dígito errado, repetidos, tamanho incorreto
    assert is_valid_cpf("529.982.247-26") is False
    assert is_valid_cpf("111.111.111-11") is False
    assert is_valid_cpf("000.000.000-00") is False
    assert is_valid_cpf("123.456.789") is False


@pytest.mark.unit
def test_cnpj_validator_accepts_valid_and_rejects_invalid() -> None:
    assert is_valid_cnpj("11.222.333/0001-81") is True
    assert is_valid_cnpj("11222333000181") is True

    assert is_valid_cnpj("11.222.333/0001-82") is False
    assert is_valid_cnpj("00.000.000/0000-00") is False
    assert is_valid_cnpj("11222333") is False


@pytest.mark.unit
def test_br_phone_validator() -> None:
    assert is_valid_br_phone("(11) 98765-4321") is True
    assert is_valid_br_phone("+55 (21) 3344-5566") is True
    assert is_valid_br_phone("31 99876-5432") is True

    assert is_valid_br_phone("(00) 98765-4321") is False  # DDD inválido
    assert is_valid_br_phone("(11) 1234-5678") is False  # fixo não inicia com 1
    assert is_valid_br_phone("123456") is False


@pytest.mark.unit
def test_map_span_to_boxes_handles_partial_token_and_multiline() -> None:
    # Simula "CPF:529.982.247-25" em um único token e nome em 2 linhas
    words = [
        WordBox(
            text="CPF:529.982.247-25",
            bbox=BoundingBox(50.0, 100.0, 230.0, 115.0),
            char_start=0,
            char_end=18,
            block_no=0,
            line_no=0,
            word_no=0,
        ),
        WordBox(
            text="Maria",
            bbox=BoundingBox(50.0, 130.0, 95.0, 145.0),
            char_start=19,
            char_end=24,
            block_no=0,
            line_no=1,
            word_no=0,
        ),
        WordBox(
            text="Silva",
            bbox=BoundingBox(50.0, 150.0, 90.0, 165.0),
            char_start=25,
            char_end=30,
            block_no=0,
            line_no=2,
            word_no=0,
        ),
    ]

    # Apenas "529.982.247-25" (offset 4..18)
    cpf_boxes = map_span_to_boxes(words, 4, 18)
    assert len(cpf_boxes) == 1
    assert cpf_boxes[0].x0 == pytest.approx(50.0 + (4 / 18) * 180.0)
    assert cpf_boxes[0].x1 == pytest.approx(230.0)

    # Nome em duas linhas gera duas caixas separadas (uma por linha)
    name_boxes = map_span_to_boxes(words, 19, 30)
    assert len(name_boxes) == 2
    assert name_boxes[0] == BoundingBox(50.0, 130.0, 95.0, 145.0)
    assert name_boxes[1] == BoundingBox(50.0, 150.0, 90.0, 165.0)


@pytest.mark.integration
def test_detection_service_full_synthetic_corpus_precision_and_false_positives(
    tmp_path: Path,
) -> None:
    synthetic_text = (
        "Relatorio Interno do Ministerio da Fazenda em Sao Paulo.\n"
        "Titular: Joao Carlos da Silva\n"
        "CPF: 529.982.247-25\n"
        "CPF invalido para teste: 123.456.789-00\n"
        "CNPJ da empresa: 11.222.333/0001-81\n"
        "E-mail: joao.silva@exemplo.org.br\n"
        "Telefone: (11) 98765-4321\n"
        "RG: 12.345.678-9\n"
        "Matricula: 9876543\n"
        "Protocolo arbitrario sem contexto: 4455667788\n"
        "Data de emissao: 15/03/2026\n"
    )
    pdf_path = create_text_pdf(tmp_path / "corpus.pdf", [synthetic_text])

    job = ExtractionService().extract_document(pdf_path)
    detector = DetectionService()
    detections = detector.analyze_job(job)

    by_category = {
        d.category: [x.text for x in detections if x.category == d.category] for d in detections
    }

    # Precisão / Recall nos dados sintéticos esperados
    assert "529.982.247-25" in by_category.get(DetectionCategory.CPF, [])
    assert "123.456.789-00" not in by_category.get(DetectionCategory.CPF, [])
    assert "11.222.333/0001-81" in by_category.get(DetectionCategory.CNPJ, [])
    assert "joao.silva@exemplo.org.br" in by_category.get(DetectionCategory.EMAIL, [])
    assert "(11) 98765-4321" in by_category.get(DetectionCategory.PHONE, [])
    assert "12.345.678-9" in by_category.get(DetectionCategory.RG, [])
    assert "9876543" in by_category.get(DetectionCategory.REGISTRY_NUMBER, [])
    assert any(
        "Joao Carlos da Silva" in name for name in by_category.get(DetectionCategory.PERSON, [])
    )

    # Falsos positivos evitados: protocolo aleatório, data e órgãos públicos não viram PII
    all_texts = [d.text for d in detections]
    assert "4455667788" not in all_texts
    assert "15/03/2026" not in all_texts
    assert not any("Sao Paulo" in t for t in by_category.get(DetectionCategory.PERSON, []))
    assert not any("Ministerio" in t for t in by_category.get(DetectionCategory.PERSON, []))

    # Todas as detecções começam desmarcadas (human-in-the-loop) e com caixas válidas
    for det in detections:
        assert det.selected is False
        assert det.has_valid_boxes is True
        assert det.page_number == 1


@pytest.mark.unit
def test_custom_registry_pattern_and_literal_search(tmp_path: Path) -> None:
    pdf_path = create_text_pdf(
        tmp_path / "custom.pdf",
        [
            "Codigo funcional FUNC-2026-9981 pertencente a Ana Paula Souza.",
            "Segunda ocorrencia de Ana Paula Souza na pagina dois.",
        ],
    )
    job = ExtractionService().extract_document(pdf_path)
    detector = DetectionService(
        settings=AppSettings(custom_registry_patterns=[r"\bFUNC-\d{4}-\d{4}\b"])
    )
    detections = detector.analyze_job(job)

    assert any(
        d.category == DetectionCategory.REGISTRY_NUMBER and d.text == "FUNC-2026-9981"
        for d in detections
    )

    manual_hits = detector.search_literal_in_job(job, "Ana Paula Souza")
    assert len(manual_hits) == 2
    assert {h.page_number for h in manual_hits} == {1, 2}
    assert all(h.has_valid_boxes and h.selected for h in manual_hits)
