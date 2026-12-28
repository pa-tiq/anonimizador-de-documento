# Dados de Idioma do Tesseract (`tessdata`)

Coloque aqui os arquivos `.traineddata` locais para empacotamento offline:

- `por.traineddata` (Português — obrigatório no pacote de distribuição)
- `eng.traineddata` (Inglês — recomendado para documentos mistos)

## Origem e Licença

- Repositório oficial: https://github.com/tesseract-ocr/tessdata_fast (ou `tessdata`)
- Licença: Apache-2.0

Ao adicionar arquivos `.traineddata` para release, registre neste arquivo e em `THIRD_PARTY_NOTICES.md`:
1. Versão/commit exato do repositório `tessdata_fast`
2. Hash `SHA-256` de cada arquivo `.traineddata`

Em ambiente de desenvolvimento (Linux/WSL), o aplicativo também detecta automaticamente os pacotes instalados pelo sistema (`tesseract-ocr-por` e `tesseract-ocr-eng`).
