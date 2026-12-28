# Modelo de Segurança e Validação

## Garantia de Remoção (Fase 5)

Cobrir texto visualmente com um retângulo desenhado **não** remove dados de um PDF. O pipeline implementado garante remoção definitiva em três camadas:

1. **Mapeamento Fail-Closed (`RedactionService.build_regions`)**
   - Cada ocorrência selecionada pelo usuário é convertida em uma ou mais regiões PDF expandidas em `1.5 pt` (configurável) para evitar fragmentos de borda.
   - Se qualquer ocorrência selecionada não possuir coordenadas válidas, a exportação é bloqueada com `RedactionMappingError`.
2. **Redaction Real + Achatamento (`ExportService`)**
   - Aplica redactions reais com PyMuPDF (`PDF_REDACT_TEXT_REMOVE`, `PDF_REDACT_IMAGE_PIXELS` e `PDF_REDACT_LINE_ART_REMOVE_IF_TOUCHED`) em memória, sem alterar o arquivo original.
   - Renderiza cada página já redigida em imagem PNG (padrão 200 DPI, limitado por `max_render_pixels`).
   - Cria um PDF novo exclusivamente a partir dessas imagens, sem copiar metadados, XMP, anexos, anotações, links, formulários ou camadas (OCG).
   - Grava primeiro em diretório temporário privado (`0700`), limpo em `finally`.
3. **Validação Automatizada Obrigatória (`ValidationService`)**
   - Verifica abertura do PDF e contagem exata de páginas.
   - Confirma ausência de texto nativo residual e ausência dos trechos selecionados.
   - Confirma ausência de anexos embutidos, anotações, links, widgets de formulário, camadas OCG e metadados sensíveis/XMP.
   - Renderiza o PDF de saída e verifica pixel a pixel a opacidade de todas as regiões redigidas e a consistência visual com o render pré-achatamento.
   - Somente após todas as verificações passarem o arquivo temporário é promovido para o destino final.
