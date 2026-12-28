# Plano de implementação — Anonimizador de Documentos

> **Objetivo:** criar um aplicativo desktop Windows, local e fácil de usar para identificar, revisar e remover definitivamente dados pessoais de documentos PDF. A primeira versão tratará exclusivamente PDFs. A arquitetura deverá permitir adicionar outros formatos de texto no futuro.
>
> **Princípio de segurança:** nenhum documento, texto extraído, imagem de página ou dado pessoal poderá ser enviado para serviços externos. A única comunicação de rede prevista é a consulta ao GitHub para verificar atualizações e baixar releases, sempre com consentimento do usuário.

---

## 1. Escopo e decisões iniciais

### 1.1 Escopo do MVP

- Aplicativo desktop Windows com interface em português brasileiro.
- Abrir PDF por seleção de arquivo ou arrastar e soltar.
- Processar PDFs com texto selecionável.
- Detectar automaticamente possíveis dados pessoais.
- Quando uma página não tiver texto suficiente ou parecer digitalizada, executar OCR local com Tesseract.
- Exibir ocorrências para revisão humana, com página, categoria, trecho e confiança.
- Permitir selecionar individualmente ou em lote o que será removido.
- Pré-visualizar as áreas selecionadas.
- Gerar um novo PDF anonimizado, sem sobrescrever o original.
- Validar o arquivo de saída antes de apresentá-lo como concluído.
- Verificar atualizações publicadas no GitHub ao iniciar, perguntar antes de baixar/instalar e permitir ignorar a versão.
- Funcionar sem internet para todas as operações de documentos.

### 1.2 Fora do MVP

Não implementar ainda:
- DOCX, ODT, RTF, TXT, HTML ou planilhas.
- Anonimização automática sem revisão humana.
- Envio para APIs de IA, OCR em nuvem ou serviços de terceiros.
- Sincronização ou armazenamento de documentos.
- Edição de conteúdo do PDF além da anonimização.
- Atualização silenciosa ou instalação sem consentimento.

### 1.3 Decisões que precisam ser respeitadas

1. **Local-first/offline:** processamento integral no computador.
2. **Human-in-the-loop:** nenhuma ocorrência será removida sem confirmação explícita.
3. **Fail closed:** se não for possível localizar com segurança a área de uma ocorrência, não fingir que ela foi removida. Exibir aviso e impedir a exportação segura daquela ocorrência até revisão/correção.
4. **Original preservado:** nunca modificar o arquivo de entrada.
5. **Saída segura por padrão:** exportação rasterizada/achatada para impedir recuperação de texto ou objetos subjacentes. Uma futura opção de manter texto pesquisável deverá ser explicitamente identificada como menos robusta e passar por análise própria.
6. **Sem telemetria:** não registrar conteúdo, nomes de arquivo, caminhos, CPF, nomes ou texto de documentos.
7. **Atualizações autenticadas:** nunca executar um binário baixado sem validar assinatura digital e hash.

---

## 2. Stack tecnológica recomendada

| Área | Biblioteca/ferramenta | Uso |
|---|---|---|
| Linguagem | Python 3.12 ou versão estável compatível com todas as dependências | Aplicação |
| Interface desktop | PySide6 | Janela, drag-and-drop, lista de ocorrências, pré-visualização |
| PDF | PyMuPDF | Abrir, extrair texto, obter coordenadas, renderizar e aplicar redactions |
| OCR | Tesseract 5 + pytesseract | OCR local de páginas digitalizadas |
| Dados OCR | `tesseract` + `por.traineddata` | Reconhecimento em português; incluir `eng` se necessário |
| PII | Microsoft Presidio Analyzer | Motor extensível de detecção |
| Regras nacionais | Reconhecedores próprios | CPF, CNPJ, RG, matrícula, telefone e padrões brasileiros |
| Validação de CPF/CNPJ | Código próprio pequeno e testado | Validar dígitos verificadores, sem depender apenas da regex |
| Configuração | pydantic-settings ou configuração JSON validada | Preferências locais |
| Logs | logging padrão do Python | Logs técnicos sem dados sensíveis |
| Testes | pytest | Testes unitários e de integração |
| Qualidade | Ruff + mypy (gradual) | Lint, formatação e tipagem |
| Empacotamento | PyInstaller | Gerar executável Windows |
| Instalador | Inno Setup | Instalação por usuário, sem exigir administrador |
| Atualizações | GitHub Releases API + assinatura Ed25519 | Verificar e instalar releases |
| Assinatura/verificação | `cryptography` | Verificar manifesto assinado |
| CI | GitHub Actions | Testes, build e publicação de releases |

### 2.1 Observação crítica sobre a licença do PyMuPDF

PyMuPDF é disponibilizado sob **AGPL-3.0 ou licença comercial**. Antes de distribuir o aplicativo, decidir e documentar o caminho de conformidade:

- Se o aplicativo for distribuído como software AGPL, cumprir as obrigações da licença, inclusive disponibilizar o código-fonte correspondente aos destinatários e preservar avisos/licenças.
- Se a intenção for manter o aplicativo fechado, avaliar e obter uma licença comercial da Artifex antes da distribuição.
- Não presumir que gerar um `.exe` com PyInstaller elimina as obrigações da licença.

Referência: https://pymupdf.io/licensing

O projeto deverá manter `THIRD_PARTY_NOTICES.md` com dependências, versões e licenças. Verificar também as licenças de todos os modelos OCR/NER e binários empacotados.

### 2.2 Por que essa stack

- **PyMuPDF:** oferece extração de texto com coordenadas, renderização e redaction real. É a peça central do processamento PDF.
- **Tesseract:** OCR open source, executado localmente; suporta português e não exige serviço externo. Licença Apache-2.0.
- **Presidio:** framework extensível para reconhecimento de PII por regex, regras, contexto e NER. Não deve ser tratado como detector infalível nem como solução pronta para português brasileiro.
- **PySide6:** interface desktop madura, com suporte a arrastar/soltar e widgets de visualização.
- **PyInstaller + Inno Setup:** separam o empacotamento do aplicativo da experiência de instalação/atualização.
- **GitHub Releases:** canal de distribuição versionado; não baixar código executável diretamente da branch `main`.

Referências:
- PyMuPDF: https://pymupdf.readthedocs.io/
- Presidio: https://microsoft.github.io/presidio/
- Tesseract: https://tesseract-ocr.github.io/tessdoc/
- PySide6: https://doc.qt.io/qtforpython-6/
- PyInstaller: https://pyinstaller.org/
- Inno Setup: https://jrsoftware.org/isinfo.php
- GitHub Releases API: https://docs.github.com/en/rest/releases/releases

---

## 3. Arquitetura da aplicação

Separar interface, domínio e infraestrutura. A interface não deve conter lógica de extração, detecção ou redaction.

### 3.1 Fluxo de processamento

```text
PDF original
    |
    v
Validação do arquivo (tipo, tamanho, páginas, senha/corrupção)
    |
    v
Leitura por página com PyMuPDF
    |
    +--> Texto suficiente? ---- Sim ----> Texto + coordenadas
    |                                      |
    |                                      v
    |                                Motor de PII
    |                                      |
    |                                      v
    |                                Ocorrências detectadas
    |
    +--> Não / texto insuficiente
                                           |
                                           v
                                  Renderizar página localmente
                                           |
                                           v
                                  Tesseract (por + eng)
                                           |
                                           v
                                  Texto OCR + caixas (bounding boxes)
                                           |
                                           v
                                      Motor de PII
                                           |
                                           v
                                  Ocorrências detectadas
                                           |
                                           v
                             Revisão humana na interface
                                           |
                                           v
                                Aplicar redactions reais
                                           |
                                           v
                              Renderizar páginas já redigidas
                                           |
                                           v
                            Criar novo PDF achatado/rasterizado
                                           |
                                           v
                           Sanitizar metadados e validar saída
                                           |
                                           v
                                  PDF anonimizado
```

### 3.2 Modelo de dados principal

Criar modelos tipados, independentes do PySide6:

- `DocumentJob`
  - caminho de origem;
  - número de páginas;
  - estado do processamento;
  - páginas processadas;
  - avisos.
- `PageContent`
  - número da página;
  - texto extraído;
  - método (`native_text` ou `ocr`);
  - blocos/palavras e suas coordenadas;
  - qualidade estimada.
- `Detection`
  - identificador;
  - página;
  - categoria (`CPF`, `PERSON`, `EMAIL`, etc.);
  - texto encontrado;
  - intervalo de caracteres no texto de origem;
  - uma ou mais caixas de coordenadas;
  - confiança;
  - origem (`regex`, `presidio`, `ocr`, `manual`);
  - selecionada ou não;
  - estado da revisão.
- `RedactionRegion`
  - página;
  - retângulo em coordenadas PDF;
  - detecção associada;
  - método de origem.
- `ProcessingReport`
  - páginas com texto nativo;
  - páginas submetidas a OCR;
  - detecções;
  - redactions aplicadas;
  - avisos e verificações finais.

Não persistir o texto detectado em logs. Os dados temporários devem permanecer em memória sempre que possível e ser descartados ao fechar o trabalho.

---

## 4. Extração de texto e OCR

### 4.1 Estratégia por página

Não decidir que o PDF inteiro é digitalizado apenas pela primeira página. Avaliar cada página individualmente.

1. Abrir o PDF com PyMuPDF.
2. Extrair texto e palavras com coordenadas.
3. Medir indicadores simples:
   - quantidade de caracteres alfanuméricos;
   - quantidade de palavras;
   - proporção de caracteres inválidos;
   - existência de blocos de texto;
   - área ocupada pelo texto em relação à página.
4. Se a extração estiver vazia ou abaixo de um limite configurável, renderizar a página e executar OCR.
5. PDFs mistos devem usar extração nativa em algumas páginas e OCR em outras.

Os limites devem ser configuráveis e testados com PDFs reais anonimizados/sintéticos. Não usar somente `len(text) == 0` como critério: PDFs com camada de texto defeituosa também precisam ser considerados.

### 4.2 OCR com Tesseract

- Executar Tesseract localmente.
- Idioma padrão: `por`; incluir `eng` para documentos que misturem português e inglês.
- Usar saída TSV/`image_to_data`, não somente texto simples, para obter caixas delimitadoras de palavras.
- Renderizar páginas em resolução inicial de aproximadamente 300 DPI, com possibilidade de ajuste para páginas de baixa qualidade.
- Corrigir rotação/orientação quando possível; registrar aviso se a qualidade continuar ruim.
- Tratar páginas em branco, imagens muito grandes e falhas do OCR.
- Não prometer que OCR recupera texto ilegível. Mostrar claramente páginas com baixa confiança ou sem texto reconhecido.

**Ponto crítico de coordenadas:** converter as caixas de pixels retornadas pelo OCR para coordenadas da página PDF, levando em conta DPI, rotação, CropBox/MediaBox e transformações da página. Criar testes específicos para essa conversão.

### 4.3 PDFs protegidos ou problemáticos

- Se o PDF exigir senha, solicitar a senha localmente; não gravá-la.
- Se o arquivo estiver corrompido, mostrar erro compreensível.
- Se a página não puder ser extraída nem submetida a OCR, marcá-la como não processada e impedir que o usuário receba uma indicação de anonimização completa.
- Aplicar limites de tamanho, páginas e memória para reduzir risco de travamento/negação de serviço por PDFs maliciosos.

---

## 5. Detecção de dados pessoais

### 5.1 Abordagem híbrida

Usar Presidio como estrutura extensível, mas implementar reconhecedores brasileiros próprios. A aplicação deverá combinar:

1. Regex para padrões estruturados.
2. Validação matemática para CPF/CNPJ.
3. Presidio para reconhecedores e contexto.
4. Reconhecimento de entidades/nome de pessoa, se houver modelo local em português com licença e desempenho adequados.
5. Revisão manual para corrigir falsos positivos e incluir ocorrências não detectadas.

### 5.2 Categorias do MVP

Ordem sugerida de implementação:

1. CPF — regex + validação dos dígitos verificadores.
2. E-mail — regex.
3. Telefone brasileiro — regex + normalização.
4. CNPJ — regex + validação.
5. Nome de pessoa — NER local/Presidio, sujeito a avaliação em português.
6. RG — padrões configuráveis por estado/formato; não assumir um formato nacional único.
7. Endereço — NER/contexto; recurso experimental no MVP.
8. Matrícula/identificador funcional — padrão configurável pelo usuário.

Não classificar qualquer sequência numérica como CPF/RG sem validação e contexto. Não assumir que toda ocorrência de uma data é data de nascimento.

### 5.3 Reconhecimento de nomes

É uma das partes mais sujeitas a erro. Nomes próprios podem ser confundidos com órgãos, cidades, empresas, cargos ou palavras comuns.

Requisitos:
- testar com textos em português brasileiro;
- apresentar confiança e categoria;
- permitir seleção/desseleção;
- permitir busca manual no documento;
- permitir adicionar uma expressão manualmente;
- permitir anonimizar todas as ocorrências iguais, com confirmação;
- não depender de modelo remoto ou API.

Se um modelo NER for incluído, armazenar seus arquivos localmente e documentar licença, origem, versão e hash. Não baixar modelos automaticamente durante o processamento de documentos.

### 5.4 Preservação de contexto

Planejar dois modos futuros:

- **Remover:** substituir visualmente por tarja sólida.
- **Pseudonimizar:** substituir por marcadores como `[PESSOA 1]`, `[CPF 1]`, `[ÓRGÃO 1]`.

No MVP, implementar primeiro remoção por tarja. Pseudonimização exige controle de comprimento, fonte, alinhamento e consistência entre páginas; pode ser uma fase posterior.

---

## 6. Interface do usuário

### 6.1 Janela principal

Interface simples, em português brasileiro:

- área grande de arrastar e soltar PDF;
- botão “Selecionar PDF”;
- nome do arquivo e número de páginas;
- botão “Analisar documento”;
- indicador de progresso;
- botão “Abrir outro documento”.

### 6.2 Tela de revisão

Exibir:
- lista de detecções;
- checkbox por ocorrência;
- categoria;
- trecho encontrado;
- página;
- confiança/indicador de OCR;
- ação para localizar na página;
- seleção em lote por categoria;
- busca por texto;
- opção “selecionar todas as ocorrências deste valor”.

Na pré-visualização:
- destacar cada ocorrência com uma cor;
- diferenciar ocorrências selecionadas e não selecionadas;
- permitir zoom e navegação por página;
- permitir adicionar uma área manual de redaction, mesmo que o detector não tenha identificado o texto;
- permitir remover uma seleção equivocada.

A interface deve deixar explícito que a lista representa **possíveis** dados pessoais e que a revisão é responsabilidade do usuário.

### 6.3 Exportação

- Botão “Gerar PDF anonimizado”.
- Sugerir nome `arquivo_anonimizado.pdf`.
- Nunca sobrescrever o original.
- Exibir resumo do processamento e avisos.
- Só mostrar sucesso se as validações obrigatórias passarem.
- Abrir a pasta de destino; não abrir automaticamente o arquivo sem necessidade.

---

## 7. Redaction e garantia de remoção

Esta é a parte mais importante do projeto. Cobrir o texto com um retângulo desenhado não é anonimização.

### 7.1 Aplicação de redactions

- Converter cada detecção selecionada em uma ou mais regiões geométricas.
- Para texto nativo, associar intervalos de caracteres às palavras/blocos e coordenadas do PDF.
- Para OCR, converter bounding boxes dos pixels para coordenadas PDF.
- Expandir ligeiramente a região para não deixar fragmentos de caracteres nas bordas.
- Aplicar redaction real com a API do PyMuPDF.
- Usar preenchimento opaco (preto por padrão).
- Tratar texto, imagens e gráficos que estejam sob as regiões. Não presumir que remover texto remove pixels da imagem original.

### 7.2 Exportação segura padrão: PDF achatado

Depois de aplicar as redactions:

1. Renderizar cada página já redigida para imagem.
2. Criar um PDF novo usando somente essas imagens.
3. Não copiar objetos, camadas, texto, anexos, formulários ou metadados do documento original.
4. Definir metadados mínimos/limpos no PDF novo.
5. Salvar em arquivo temporário.
6. Validar o arquivo temporário.
7. Somente após validação, mover para o destino final.

Esse modo preserva a aparência visual, mas o texto deixa de ser selecionável/pesquisável. Isso é esperado e deve ser informado ao usuário.

### 7.3 Validações obrigatórias

A validação deve ser automatizada e gerar relatório:

- PDF de saída abre sem erro.
- Número de páginas esperado.
- Nenhum texto nativo residual deve existir no PDF achatado.
- Nenhum anexo, formulário, anotação, camada ou metadado original deve ter sido carregado.
- Verificar que as regiões selecionadas aparecem cobertas na imagem final.
- Comparar visualmente/regionalmente a renderização de saída com a página redigida antes do achatamento.
- Pesquisar os valores selecionados no texto extraído do PDF final; o resultado deve ser vazio.
- Se a validação falhar, apagar o arquivo temporário e informar erro. Não declarar o documento seguro.

A ausência de texto extraível, sozinha, não prova anonimização: o teste visual e a verificação das regiões também são necessários.

### 7.4 Limites e avisos

- Redaction pode invalidar assinaturas digitais existentes.
- OCR pode errar caracteres e deixar de detectar informações.
- Texto manuscrito, carimbos, tabelas complexas e imagens de baixa resolução podem exigir revisão manual.
- Tarjas não removem informações que apareçam duplicadas em outras páginas/locais, a menos que essas ocorrências também sejam selecionadas.
- O aplicativo não deve prometer anonimização juridicamente perfeita ou detecção de 100% dos dados.

---

## 8. Segurança e privacidade

Requisitos obrigatórios:

- Processamento local, sem chamadas de IA ou OCR remotos.
- Sem telemetria, analytics ou crash reporting com conteúdo de documentos.
- Não enviar conteúdo de PDF para GitHub ou qualquer outro serviço.
- Não registrar trechos detectados, CPFs, nomes, endereços ou caminhos completos em logs.
- Criar arquivos temporários em diretório privado do usuário e removê-los ao concluir/cancelar.
- Não sobrescrever o original.
- Validar extensão **e** conteúdo do arquivo; extensão `.pdf` não é prova de que o arquivo seja PDF.
- Tratar PDFs como entrada não confiável.
- Atualizar dependências com versões fixadas e revisar advisories.
- Manter inventário de dependências e licenças.
- Não executar comandos, scripts ou macros vindos do PDF.
- Não abrir links do PDF automaticamente.
- Limitar recursos consumidos por documentos grandes/malformados.
- Exibir claramente quando uma página não foi analisada com sucesso.

### 8.1 Dependências e supply chain

- Manter `pyproject.toml` e lockfile versionado.
- Fixar versões para builds de release.
- Preferir wheels oficiais e dependências mantidas.
- Gerar SBOM (por exemplo, CycloneDX) para releases.
- Rodar auditoria de dependências no CI.
- Não instalar pacotes durante a execução do aplicativo.
- Empacotar Tesseract e arquivos `.traineddata` com versões e hashes conhecidos.

---

## 9. Atualização automática via GitHub

### 9.1 Comportamento desejado

Ao iniciar:
1. Abrir o aplicativo normalmente, sem bloquear a interface.
2. Consultar a API pública do GitHub para obter a última release estável (não draft e não prerelease).
3. Comparar a versão instalada com a versão publicada.
4. Se houver versão mais nova, exibir diálogo:
   - “Uma nova versão está disponível.”
   - versão atual e nova versão;
   - resumo das mudanças (release notes);
   - botões “Atualizar agora” e “Depois”.
5. Se o usuário escolher “Depois”, não insistir durante aquela sessão. Guardar localmente a versão ignorada por um período ou até sair uma versão mais nova.
6. Se escolher atualizar, baixar o instalador, verificar assinatura e hash, e só então executá-lo.
7. O aplicativo deve fechar de forma controlada para permitir a instalação.
8. Após a atualização, abrir a nova versão ou orientar o usuário a abri-la.

Se não houver internet, a aplicação continua funcionando normalmente e informa discretamente que não foi possível verificar atualizações.

### 9.2 Publicação de releases

Usar GitHub Releases, com tags SemVer:
- `v0.1.0` — primeira versão pública;
- `v0.1.1` — correções;
- `v0.2.0` — funcionalidades compatíveis;
- `v1.0.0` — primeira versão estável.

Não atualizar a partir da branch `main`, de commits ou de artefatos de Actions não publicados como release.

### 9.3 Verificação criptográfica

Não confiar somente em HTTPS ou no hash publicado ao lado do instalador. Um invasor que consiga substituir o asset e o hash no GitHub poderia substituir ambos.

Implementar manifesto de release assinado:

- `release-manifest.json` contém versão, nome do asset, tamanho, SHA-256, URL esperada e informações mínimas de compatibilidade.
- O manifesto é assinado com chave privada Ed25519.
- A chave pública correspondente fica embutida no aplicativo.
- O aplicativo valida a assinatura do manifesto antes de confiar nos campos.
- Depois do download, calcula SHA-256 do instalador e compara com o manifesto assinado.
- Validar que o download vem do repositório/owner esperado e de uma URL HTTPS permitida.
- Rejeitar versão downgrade, asset inesperado, manifesto inválido ou hash divergente.
- Em qualquer falha, não executar o arquivo.

**Gestão da chave:** a chave privada de assinatura não deve ser incluída no repositório nem no executável. Preferir mantê-la offline e assinar o manifesto no processo de release. Se a assinatura for automatizada em GitHub Actions, usar secrets protegidos, ambiente com aprovação e permissões mínimas, entendendo o risco de comprometimento do workflow.

### 9.4 Instalação e substituição do executável

Não fazer o aplicativo substituir seu próprio `.exe` enquanto estiver em execução.

Fluxo recomendado:
1. Baixar o instalador para diretório temporário.
2. Validar assinatura e hash.
3. Pedir confirmação final.
4. Iniciar o instalador Inno Setup.
5. Encerrar o aplicativo.
6. Instalar no diretório do usuário, sem exigir privilégios administrativos.
7. Manter dados de configuração separados do diretório de instalação.
8. Reabrir o aplicativo após instalação, quando possível.

Usar instalação por usuário em `%LOCALAPPDATA%`, sem pedir senha de administrador. O instalador deverá ser idempotente e preservar configurações do usuário.

### 9.5 Segurança adicional

- Implementar timeout e tratamento de erros da API.
- Não seguir redirecionamentos para domínios inesperados.
- Não aceitar release marcada como prerelease/draft.
- Não executar instalador antes da validação completa.
- Não permitir que release notes sejam interpretadas como comandos.
- Considerar assinatura Authenticode do executável/instalador para melhorar confiança do Windows e reduzir alertas de reputação. Isso é complementar à assinatura Ed25519 do manifesto, não substituto.
- Documentar procedimento para rotação/revogação da chave pública em futuras versões.

**Limitação prática:** o Windows SmartScreen pode exibir avisos para executáveis novos sem reputação/certificado de assinatura reconhecido. A assinatura de manifesto protege a atualização, mas não elimina automaticamente os avisos do SmartScreen.

---

## 10. Estrutura de diretórios sugerida

```text
anonimizador-de-documento/
├── README.md
├── .gitignore
├── pyproject.toml
├── uv.lock
├── LICENSE
├── THIRD_PARTY_NOTICES.md
├── CHANGELOG.md
├── SECURITY.md
├── docs/
│   ├── architecture.md
│   ├── security-model.md
│   ├── release-process.md
│   └── test-corpus.md
├── src/
│   └── anonimizador/
│       ├── __init__.py
│       ├── __main__.py
│       ├── app.py
│       ├── config/
│       │   ├── settings.py
│       │   └── defaults.py
│       ├── domain/
│       │   ├── models.py
│       │   ├── detection.py
│       │   └── exceptions.py
│       ├── services/
│       │   ├── pdf_service.py
│       │   ├── extraction_service.py
│       │   ├── ocr_service.py
│       │   ├── detection_service.py
│       │   ├── redaction_service.py
│       │   ├── export_service.py
│       │   └── validation_service.py
│       ├── recognizers/
│       │   ├── cpf.py
│       │   ├── cnpj.py
│       │   ├── email.py
│       │   ├── phone.py
│       │   ├── person.py
│       │   └── registry_number.py
│       ├── updater/
│       │   ├── github_client.py
│       │   ├── manifest.py
│       │   ├── signature.py
│       │   └── update_service.py
│       ├── ui/
│       │   ├── main_window.py
│       │   ├── review_window.py
│       │   ├── pdf_viewer.py
│       │   ├── update_dialog.py
│       │   └── workers.py
│       └── resources/
│           ├── icons/
│           └── tessdata/
│               └── por.traineddata
├── installer/
│   └── anonimizador.iss
├── scripts/
│   ├── build_windows.ps1
│   ├── generate_sbom.py
│   └── sign_release_manifest.py
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── security/
│   ├── fixtures/
│   └── e2e/
└── .github/
    └── workflows/
        ├── ci.yml
        └── release.yml
```

Ajustar a estrutura durante a implementação, mas preservar a separação entre `domain`, `services`, `ui` e `updater`.

---

## 11. Plano de implementação por fases

### Fase 0 — Preparação do repositório

- [ ] Ler o `README.md` e `.gitignore` existentes antes de alterá-los.
- [ ] Definir licença do projeto e resolver a compatibilidade com AGPL do PyMuPDF.
- [ ] Criar `pyproject.toml` e lockfile.
- [ ] Configurar Python e ambiente virtual.
- [ ] Criar estrutura inicial de diretórios.
- [ ] Criar `THIRD_PARTY_NOTICES.md`.
- [ ] Configurar Ruff e pytest.
- [ ] Criar workflow CI básico.
- [ ] Registrar decisões arquiteturais em `docs/architecture.md`.

**Critério de conclusão:** projeto instala, executa uma janela vazia e roda testes no CI.

### Fase 1 — Leitura e diagnóstico de PDF

- [ ] Abrir PDF com PyMuPDF.
- [ ] Validar arquivo, páginas, senha e erros.
- [ ] Extrair texto e coordenadas por página.
- [ ] Criar avaliação de qualidade da extração.
- [ ] Criar visualização/renderização de página.
- [ ] Criar modelos `PageContent` e `DocumentJob`.
- [ ] Criar testes para PDFs digitais, vazios, mistos, rotacionados e inválidos.

**Critério de conclusão:** o programa apresenta texto e páginas corretamente, sem alterar o PDF original.

### Fase 2 — OCR local

- [ ] Integrar Tesseract 5.
- [ ] Incluir `por.traineddata` e documentar sua licença/origem.
- [ ] Implementar OCR por página quando necessário.
- [ ] Obter caixas delimitadoras via TSV/`image_to_data`.
- [ ] Converter coordenadas OCR para coordenadas PDF.
- [ ] Mostrar confiança e avisos de OCR.
- [ ] Testar páginas digitalizadas, rotacionadas, inclinadas, de baixa resolução e PDFs mistos.
- [ ] Tratar falhas sem declarar sucesso indevido.

**Critério de conclusão:** PDFs digitalizados são analisados localmente e as caixas de texto reconhecidas ficam alinhadas com o documento.

### Fase 3 — Detecção de dados pessoais

- [ ] Integrar Presidio Analyzer.
- [ ] Implementar CPF com validação de dígitos.
- [ ] Implementar CNPJ com validação.
- [ ] Implementar e-mail e telefone brasileiro.
- [ ] Criar reconhecedores de RG e matrícula configuráveis.
- [ ] Avaliar reconhecimento de nomes em português.
- [ ] Associar detecções a coordenadas.
- [ ] Consolidar duplicatas/sobreposições.
- [ ] Criar testes de precisão e falsos positivos com corpus sintético.

**Critério de conclusão:** a aplicação gera lista revisável de detecções com página, categoria, trecho e coordenadas.

### Fase 4 — Interface de revisão

- [ ] Implementar janela principal PySide6.
- [ ] Implementar drag-and-drop de PDF.
- [ ] Implementar seleção de arquivo.
- [ ] Implementar processamento em worker/thread para não congelar a interface.
- [ ] Implementar lista de detecções com checkbox.
- [ ] Implementar seleção em lote por categoria/valor.
- [ ] Implementar pré-visualização e destaque das regiões.
- [ ] Implementar zoom e navegação por página.
- [ ] Permitir adicionar região manual de redaction.
- [ ] Implementar cancelar processamento e limpar trabalho.

**Critério de conclusão:** usuário consegue abrir, analisar, revisar e selecionar dados sem usar terminal.

### Fase 5 — Redaction, achatamento e validação

- [ ] Converter detecções selecionadas em regiões.
- [ ] Aplicar redactions reais no PDF intermediário.
- [ ] Tratar conteúdo de imagem sob regiões de redaction.
- [ ] Renderizar páginas já redigidas.
- [ ] Criar novo PDF achatado a partir das páginas renderizadas.
- [ ] Limpar metadados e não copiar anexos, formulários ou objetos originais.
- [ ] Validar regiões, páginas e ausência de conteúdo textual residual.
- [ ] Criar arquivo temporário e só promover para destino final após validação.
- [ ] Criar relatório final com avisos.
- [ ] Criar testes que tentem recuperar os dados removidos.

**Critério de conclusão:** exportação padrão gera PDF visualmente correto, achatado e aprovado por todas as validações automatizadas.

### Fase 6 — Empacotamento Windows

- [ ] Criar build com PyInstaller.
- [ ] Empacotar PySide6 e recursos.
- [ ] Empacotar Tesseract e `por.traineddata` com versões/hashes documentados.
- [ ] Testar em Windows limpo, sem Python instalado.
- [ ] Criar instalador Inno Setup por usuário.
- [ ] Separar arquivos de configuração dos arquivos do programa.
- [ ] Criar atalho no menu Iniciar e opção de desinstalação.
- [ ] Verificar licenças e incluir avisos de terceiros.
- [ ] Testar instalação, atualização manual e desinstalação.

**Critério de conclusão:** uma pessoa sem Python consegue instalar e usar o aplicativo em Windows.

### Fase 7 — Atualizador GitHub

- [ ] Definir owner/repository do GitHub em configuração de build.
- [ ] Implementar consulta à última release estável.
- [ ] Implementar comparação SemVer.
- [ ] Criar diálogo de atualização com release notes.
- [ ] Implementar opção “Depois” e controle de versão ignorada.
- [ ] Definir manifesto de release.
- [ ] Implementar verificação Ed25519.
- [ ] Implementar validação SHA-256 e tamanho do asset.
- [ ] Implementar download com timeout, progresso e cancelamento.
- [ ] Executar instalador somente depois de validação.
- [ ] Implementar encerramento e reinicialização controlados.
- [ ] Testar falha de rede, assinatura inválida, hash incorreto, downgrade e asset inexistente.
- [ ] Documentar rotação de chave.

**Critério de conclusão:** uma versão instalada detecta uma release nova, pede autorização e atualiza sem acesso remoto ao computador.

### Fase 8 — Release e manutenção

- [ ] Criar workflow de release por tag.
- [ ] Executar testes antes do build.
- [ ] Gerar instalador Windows.
- [ ] Gerar SBOM e notas de versão.
- [ ] Assinar manifesto.
- [ ] Publicar assets e manifesto no GitHub Release.
- [ ] Testar atualização a partir da versão anterior.
- [ ] Manter `CHANGELOG.md`.
- [ ] Documentar como publicar uma versão nova.

**Critério de conclusão:** publicar uma tag/release é suficiente para disponibilizar a atualização aos usuários instalados.

---

## 12. Estratégia de testes

### 12.1 Corpus de testes

Criar PDFs sintéticos, sem dados pessoais reais, contendo:

- CPF com e sem pontuação;
- CPF inválido;
- CNPJ;
- nomes compostos e homônimos;
- e-mails e telefones;
- dados repetidos em várias páginas;
- texto em cabeçalho/rodapé;
- texto em tabelas e colunas;
- PDF digitalizado;
- PDF com páginas digitais e digitalizadas;
- imagem com texto;
- documento rotacionado;
- baixa resolução;
- página em branco;
- PDF protegido;
- PDF corrompido;
- PDF com anotações, links, anexos e metadados.

### 12.2 Testes de segurança

- [ ] Texto selecionado não pode ser recuperado do PDF final.
- [ ] Renderização final não pode mostrar partes dos caracteres cobertos.
- [ ] Nenhum anexo original deve permanecer.
- [ ] Metadados pessoais não devem permanecer.
- [ ] Nenhum conteúdo de documento aparece nos logs.
- [ ] Documento original permanece byte a byte inalterado.
- [ ] Falha em qualquer etapa não produz arquivo marcado como seguro.
- [ ] Arquivos temporários são removidos após sucesso/cancelamento.
- [ ] PDF malformado não executa conteúdo nem causa travamento indefinido.
- [ ] Atualizador rejeita manifesto ou hash inválido.

### 12.3 Métricas de qualidade

Medir separadamente:
- precisão de detecção (falsos positivos);
- recall de detecção (falsos negativos);
- precisão das coordenadas de redaction;
- taxa de sucesso do OCR;
- taxa de falha por tipo de documento.

Não usar apenas “quantidade de CPFs encontrados” como métrica de qualidade.

---

## 13. Critérios de aceite do MVP

O MVP só estará pronto quando:

1. Um usuário conseguir abrir um PDF por drag-and-drop.
2. O sistema extrair texto de PDFs digitais.
3. Páginas sem texto suficiente forem submetidas ao Tesseract local.
4. O sistema detectar CPFs válidos, e-mails e outros padrões iniciais.
5. O usuário conseguir revisar e selecionar cada ocorrência.
6. O usuário conseguir adicionar uma região manual.
7. O PDF final for criado sem sobrescrever o original.
8. O PDF final for achatado e passar pelas verificações de segurança.
9. O aplicativo não enviar documentos ou dados pessoais pela rede.
10. O aplicativo puder ser instalado em Windows sem Python.
11. O aplicativo consultar releases do GitHub e oferecer atualização.
12. O atualizador validar assinatura e hash antes de executar qualquer instalador.

---

## 14. Orientações para o agente/modelo que desenvolverá o projeto

- Comece lendo o `README.md` e `.gitignore` já existentes; preserve o conteúdo útil.
- Não tente implementar todas as fases em um único passo.
- Siga as fases na ordem, entregando código executável e testes a cada fase.
- Antes de adicionar uma dependência, verificar manutenção, licença, compatibilidade com Windows/PyInstaller e necessidade real.
- Não trocar PyMuPDF por uma biblioteca sem capacidade comprovada de redaction real.
- Não confundir tarja visual com remoção de conteúdo.
- Não usar APIs externas para analisar documentos.
- Não adicionar telemetria.
- Não criar atualização automática sem verificação criptográfica.
- Não executar binários baixados antes de validar assinatura e hash.
- Não armazenar dados pessoais em logs, fixtures ou screenshots.
- Se uma decisão de licença impedir a distribuição planejada, interromper e apresentar alternativas antes de continuar.
- Manter o README atualizado com instalação para desenvolvimento, execução, testes e build.
- Ao concluir cada fase, informar arquivos criados/alterados, testes executados, limitações conhecidas e próximo passo.

---

## 15. Referências oficiais

- [PyMuPDF — documentação](https://pymupdf.readthedocs.io/)
- [PyMuPDF — licenciamento](https://pymupdf.io/licensing)
- [Microsoft Presidio](https://microsoft.github.io/presidio/)
- [Tesseract OCR — documentação](https://tesseract-ocr.github.io/tessdoc/)
- [Tesseract — arquivos de idioma](https://tesseract-ocr.github.io/tessdoc/Data-Files)
- [PySide6 — documentação](https://doc.qt.io/qtforpython-6/)
- [PyInstaller — documentação](https://pyinstaller.org/)
- [Inno Setup](https://jrsoftware.org/isinfo.php)
- [GitHub REST API — Releases](https://docs.github.com/en/rest/releases/releases)
- [Python cryptography — Ed25519](https://cryptography.io/en/latest/hazmat/primitives/asymmetric/ed25519/)
- [SemVer](https://semver.org/)

