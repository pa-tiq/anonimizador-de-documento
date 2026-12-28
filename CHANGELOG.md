# Changelog

Todas as mudanças relevantes deste projeto serão documentadas neste arquivo.
O formato segue [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e [SemVer](https://semver.org/).

## [Unreleased]

### Added
- **Fase 0:** estrutura `src/`, `pyproject.toml`, `uv.lock`, licença `AGPL-3.0`, `THIRD_PARTY_NOTICES.md`, `SECURITY.md`, documentação de arquitetura e CI GitHub Actions.
- **Fase 1:** modelos tipados independentes de UI (`DocumentJob`, `PageContent`, `Detection`, `RedactionRegion`, `ProcessingReport`), `PdfService` (validação de extensão + magic header, limites de segurança, suporte a senha e renderização controlada) e `ExtractionService` com diagnóstico de qualidade por página.
- **Fase 2:** `OcrService` com Tesseract 5 local, saída TSV/caixas de palavras, conversão precisa pixel→PDF (incluindo rotação 0°/90°/180°/270° e `CropBox`), detecção de páginas em branco, avisos de baixa confiança e comportamento fail-closed.
- **Fase 3:** `DetectionService` com Microsoft Presidio Analyzer 100% offline (`spacy.blank("pt")`), validadores matemáticos de CPF, CNPJ e telefone brasileiro, reconhecedores de e-mail, RG, matrícula configurável e nomes em português, consolidação de sobreposições e busca literal manual.
- **Fase 4:** interface desktop PySide6 em português brasileiro com drag-and-drop, workers assíncronos canceláveis, visualizador PDF com zoom/navegação/regiões manuais, tabela de revisão com seleção em lote e filtro/busca.
- **Fase 5:** `RedactionService`, `ExportService` (redaction real + PDF achatado + sanitização de metadados + arquivo temporário privado) e `ValidationService` (validação estrutural, textual e visual obrigatória antes de promover o arquivo final), integrados à UI e cobertos por testes de segurança.
