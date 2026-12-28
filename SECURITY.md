# Política de Segurança e Privacidade

## Princípios Obrigatórios

1. **Processamento 100% local e offline:** nenhum documento PDF, texto extraído, imagem de página ou dado pessoal é enviado pela rede.
2. **Sem telemetria:** a aplicação não coleta analytics, telemetria ou relatórios de erro contendo conteúdo de documentos.
3. **Logs higienizados:** jamais registrar trechos de documentos, CPFs, CNPJs, nomes, endereços, senhas ou caminhos completos de arquivos do usuário em logs.
4. **Fail-closed:** caso uma página ou ocorrência não possa ser localizada ou validada com segurança, o aplicativo impede a exportação como segura e informa o usuário explicitamente.
5. **Original preservado:** o arquivo de entrada nunca é modificado.
6. **Saída achatada por padrão:** a exportação padrão aplica redaction real no PDF intermediário, renderiza as páginas já redigidas e cria um novo PDF somente com imagens e metadados limpos, validado antes de ser movido para o destino final.
7. **Arquivos temporários seguros:** arquivos temporários são criados em diretório privado do usuário e removidos ao concluir, falhar ou cancelar.
8. **Atualizações autenticadas (Fase 7):** somente releases estáveis do GitHub com manifesto assinado via Ed25519 e SHA-256 validado serão aceitas.

## Limitações Conhecidas

- Redaction invalida assinaturas digitais previamente existentes no PDF.
- OCR pode apresentar erros em documentos de baixa resolução, inclinados, com carimbos ou manuscritos.
- A detecção automática é um auxílio; a revisão humana antes da exportação é obrigatória.

## Reporte de Vulnerabilidades

Caso encontre uma falha de segurança (como vazamento de texto residual após redaction ou falha de validação), abra uma issue privada ou entre em contato diretamente com os mantenedores do repositório **sem incluir dados pessoais reais** no relato.
