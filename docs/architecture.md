# Arquitetura — Anonimizador de Documentos

## Visão Geral

A aplicação segue separação estrita entre **domínio**, **serviços de infraestrutura/processamento**, **reconhecedores de PII**, **interface gráfica** e **atualizador**:

```text
src/anonimizador/
├── config/       # Configurações validadas (pydantic-settings) e constantes
├── domain/       # Modelos tipados e exceções (independentes de PySide6)
├── services/     # Extração PDF, OCR, detecção, redaction, exportação e validação
├── recognizers/  # Regras nacionais (CPF, CNPJ, telefone, e-mail, RG, matrícula, nomes)
├── ui/           # Interface desktop PySide6 e workers assíncronos
└── updater/      # Verificação e validação criptográfica de releases (Fase 7)
```

## Decisões Arquiteturais (ADRs)

### ADR-001: Licença AGPL-3.0-or-later
- **Contexto:** PyMuPDF é essencial para extração precisa de coordenadas, renderização e redaction real (`add_redact_annot` / `apply_redactions`), sendo licenciado sob AGPL-3.0 ou licença comercial.
- **Decisão:** Adotar `AGPL-3.0-or-later` para o projeto e manter `THIRD_PARTY_NOTICES.md` atualizado.

### ADR-002: Separação Domínio vs. Interface
- **Decisão:** `domain/` e `services/` nunca importam `PySide6`. Isso permite testar toda a pipeline de extração, OCR, detecção, redaction e validação em ambientes headless/CI sem servidor gráfico.

### ADR-003: Exportação Segura por Padrão (PDF Achatado)
- **Decisão:** Aplicar redaction real com PyMuPDF (removendo texto, gráficos e pixels sob a região), renderizar cada página já redigida em imagem e construir um novo PDF limpo a partir das imagens, sem copiar metadados, anexos, formulários, anotações ou camadas originais.
- **Fail-closed:** O arquivo é gravado primeiro em diretório temporário privado e só movido para o destino final após passar em todas as validações automatizadas.

### ADR-004: Processamento 100% Offline para Presidio / NER
- **Decisão:** O motor Presidio é inicializado com pipeline NLP offline (`spacy.blank("pt")` ou modelo local previamente verificado). Nenhum download automático de modelo ocorre durante a análise de documentos.

### ADR-005: Logs sem Dados Sensíveis
- **Decisão:** Logs registram apenas eventos técnicos, contagens agregadas, tempos e códigos de erro. Nenhum trecho de documento, PII, senha ou caminho completo do arquivo do usuário é registrado.
