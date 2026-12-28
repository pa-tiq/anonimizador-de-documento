# Avisos de Terceiros (Third-Party Notices)

Este documento registra as bibliotecas, ferramentas e dados de terceiros utilizados pelo **Anonimizador de Documentos**, suas licenças e observações de conformidade.

> **Importante:** Sempre atualizar este arquivo ao adicionar, remover ou atualizar dependências ou modelos empacotados.

## Dependências Python (Runtime)

| Pacote | Licença | Uso no projeto | Origem |
|---|---|---|---|
| PyMuPDF (`fitz`) | AGPL-3.0 / Comercial (Artifex) | Leitura de PDF, extração de texto/coordenadas, renderização e redaction real | https://pymupdf.io/licensing |
| PySide6 | LGPL-3.0 / GPL-2.0 / Comercial | Interface gráfica desktop | https://doc.qt.io/qtforpython-6/ |
| Pillow | MIT-CMU | Manipulação local de imagens para OCR e validação visual | https://python-pillow.org/ |
| pytesseract | Apache-2.0 | Integração local com o executável Tesseract OCR | https://github.com/madmaze/pytesseract |
| presidio-analyzer | MIT | Motor extensível de reconhecimento de dados pessoais (PII) | https://microsoft.github.io/presidio/ |
| spaCy (dependência do Presidio) | MIT | Pipeline NLP local (usado em modo offline, sem downloads em runtime) | https://spacy.io/ |
| pydantic / pydantic-settings | MIT | Validação de configurações e modelos | https://docs.pydantic.dev/ |
| cryptography | Apache-2.0 / BSD-3-Clause | Verificação criptográfica Ed25519 de manifestos de atualização | https://cryptography.io/ |

## Ferramentas e Dados Externos (OCR / Empacotamento)

| Componente | Licença | Observações | Origem |
|---|---|---|---|
| Tesseract OCR 5 | Apache-2.0 | Executado estritamente de forma local | https://github.com/tesseract-ocr/tesseract |
| `por.traineddata` / `eng.traineddata` (`tessdata_fast` ou `tessdata`) | Apache-2.0 | Arquivos de idioma do Tesseract; registrar versão/commit e SHA-256 ao empacotar | https://github.com/tesseract-ocr/tessdata_fast |

## Conformidade de Licença

Este projeto é distribuído sob **GNU AGPL-3.0-or-later** para compatibilidade plena com a licença AGPL-3.0 do PyMuPDF. Qualquer redistribuição (incluindo executáveis empacotados com PyInstaller) deve preservar este arquivo, o arquivo `LICENSE` e oferecer acesso ao código-fonte correspondente.
