# anonimizador-de-documento

Aplicativo desktop local e offline em Python para identificar, revisar e remover definitivamente dados pessoais de documentos PDF.

> **Princípio de privacidade:** nenhum documento, texto extraído, imagem ou dado pessoal é enviado para serviços externos. Todo o processamento ocorre localmente no computador do usuário.

## Requisitos de Desenvolvimento

- Linux (WSL2) ou Windows
- [`uv`](https://docs.astral.sh/uv/) (gerencia o ambiente virtual `.venv`, Python 3.12 e o lockfile `uv.lock`)
- Tesseract OCR 5 com pacotes de idioma `por` e `eng` (para OCR local em páginas digitalizadas)

## Instalação para Desenvolvimento

```bash
# 1. Instalar dependências e criar o ambiente virtual .venv (Python 3.12)
uv sync --dev

# 2. Executar a interface gráfica
uv run anonimizador
```

## Testes e Qualidade de Código

```bash
# Lint e formatação
uv run ruff check src tests
uv run ruff format --check src tests

# Checagem estática de tipos
uv run mypy src

# Testes automatizados (em ambiente headless/WSL sem display, use QT_QPA_PLATFORM=offscreen)
QT_QPA_PLATFORM=offscreen uv run pytest
```

## Estrutura do Projeto

Consulte [docs/architecture.md](docs/architecture.md), [SECURITY.md](SECURITY.md) e [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Licença

Distribuído sob **GNU AGPL-3.0-or-later** (consulte [LICENSE](LICENSE) e [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)).
