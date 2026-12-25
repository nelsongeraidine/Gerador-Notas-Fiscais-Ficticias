# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## O que é este projeto

Gerador de notas fiscais fictícias em PDF (DANFE, NFS-e Simples Nacional, recibo, boleto) para uso como massa de dados de teste. Não é uma aplicação real de emissão fiscal — os documentos têm rodapé "Documento fictício... sem valor fiscal" e não têm validade jurídica.

O gerador está em `gerar_notas_fiscais.py`; o XML da NF-e, em `nfe_xml.py`; a simulação de escaneados, em `escaner.py`. Os testes ficam em `tests/test_massa.py`; não há lint nem build.

## Comandos

```
python gerar_notas_fiscais.py
```
Gera (ou regenera do zero) os PDFs em `notas-fiscais/`. `main()` gera tudo em pasta temporária e `publicar()` troca os PDFs; se algum estiver aberto em outro programa, aborta sem alterar nada. `publicar()` só sobrescreve ou apaga o que está em `.gerados.json` (manifesto na pasta de saída): nunca voltar a apagar por extensão, porque `--saida` pode apontar para uma pasta com notas reais.

Parâmetros: `--data`, `--seed`, `--quantidade`, `--escaneados`, `--saida`, `--gabarito` (ver `--help` e README). Sem `--seed`, a massa padrão de 33 documentos precisa continuar idêntica.

```
python gerar_notas_fiscais.py --gabarito
```
Além de gerar os PDFs, grava `registros.json` (lista, um registro por documento, com itens) e `registros_resumo.json` (totais esperados). `valor` é o valor contábil (0 na cancelada, negativo na devolução); `valor_documento` é o impresso no PDF.

```
pip install -r requirements-dev.txt
python -m pytest
```
Reabre os PDFs com `pdfplumber` e confere contra o gabarito. Rodar depois de qualquer mudança em layout ou dados.

No Windows, `Gerar Notas Fiscais.bat` faz duplo-clique → checa se `python` está no PATH, instala `reportlab` e `pypdfium2` via pip se faltarem, roda o script com `--gabarito` e abre `dashboard.html` + `notas-fiscais/` (Explorer) ao final.

Dependências: `pypdfium2`, só para os escaneados, e `reportlab` (inclui `reportlab.graphics.barcode.common.I2of5`, usado para o código de barras do boleto). O dashboard não tem dependências externas (CSS/HTML puro, sem CDN).

## Arquitetura

### Ancoragem de data (o ponto que mais causa confusão)

As datas de emissão/vencimento nos dados de configuração (`danfe_cfg`, `simples_cfg`, `recibo_cfg`, `boleto_cfg`) são strings fixas como `"03/06/2026"`, ancoradas em `ANCORA = date(2026, 6, 29)` (precisa ser uma segunda-feira; nenhuma emissão pode ser posterior a ela). Em toda execução:

1. `definir_data(hoje)` calcula `DATA_GRAVACAO` = segunda-feira da semana de `hoje` (`--data` ou `date.today()`).
2. `SHIFT` = diferença em dias entre essa segunda e `ANCORA`.
3. A função `d(s)` converte qualquer data string do config somando `SHIFT` dias.

Resultado: os PDFs gerados hoje têm sempre a mesma posição relativa (dias antes/depois da segunda-feira corrente) que tinham quando o roteiro foi desenhado, não importa em que ano o script rode. Para fixar uma data, use `--data`. O que está vencido é medido por `DATA_REFERENCIA`, o próprio dia simulado.

Isso significa que **não dá para editar uma data individual em `danfe_cfg` sem entender o deslocamento** — a data final só existe depois de passar por `d()`/`f()`/`ext()`/`comp()`.

### Fluxo de geração

1. Blocos de configuração (`danfe_cfg`, `simples_cfg`, `recibo_cfg`, `boleto_cfg`) são listas de tuplas com `(nome_arquivo, chave_do_fornecedor, numero_da_nota, ...)`.
2. `F` (dict) mapeia a chave do fornecedor (`"alpha"`, `"beta"`, etc.) para nome/CNPJ/IE/endereço.
3. `gerar_tudo(destino, quantidade)` chama `gerar_base()` (os 33 do roteiro, ou os primeiros de `ORDEM_BASE` se a quantidade for menor) e `gerar_extras()` (acima de 33, sorteados). As funções `emitir_*` desenham e registram cada documento. Gera itens aleatórios determinísticos via `itens(n, seed)` (usa `random.Random(_semente(seed))` — o `seed` é o nome do arquivo, combinado com `--seed` se houver, então a mesma nota sempre tem os mesmos itens/valores), desenha o PDF com a função de layout correspondente (`danfe`, `simples`, `recibo`, `boleto`) e registra o resultado em `registros` via `add(...)`.
4. `calcular_resumo()` concilia `registros` (vencidas, próximos 7 dias, total líquido, líquido por CNPJ). Terminal, gabarito e dashboard usam essa mesma função; não recalcular em outro lugar.

### Identificadores fiscais

CNPJ, chave de acesso e linha digitável têm dígitos verificadores corretos e são coerentes com o documento (UF, mês de emissão, CNPJ, série e número na chave; vencimento e valor no boleto). As funções ficam no bloco "IDENTIFICADORES FISCAIS".

**Não usar CNPJ nem banco reais.** Completar o DV das raízes inventadas originais caía em cadastros de verdade (empresas e pessoas). Fornecedor novo: raiz `99.xxx.xxx`, conferir que não existe em consulta pública, e incluir a UF em `UF_IBGE` se for nova. O banco `999` (inexistente) impede que o boleto seja pagável. A IE continua fictícia, sem validação de dígito.

### XML da NF-e (`nfe_xml.py`)

`gerar_xmls()` lê `registros` e grava `notas-fiscais-xml/<chave>-nfe.xml`, mais `<chave>-canc.xml` para a cancelada. Regras:

- Dados saem de `registros`, nunca recalculados: PDF e XML não podem divergir.
- `tpAmb=2`, sem `Signature` e sem `protNFe`, de propósito. Não fabricar assinatura nem autorização. Os testes validam no schema oficial (pacote `nfelib`) e aceitam só a falta da assinatura.
- A ordem das chaves dos `dict` em `_no()` é a ordem do schema.
- Fornecedor novo que emite NF-e precisa de entrada em `ENDERECO` (código IBGE e CRT); produto novo, em `NCM`.
- Tributos não são modelados (CSOSN 102 ou CST 41; sem IBS/CBS, que é obrigatório em notas reais: regime normal desde 03/08/2026, Simples a partir de 01/01/2027).

### Escaneados (`escaner.py`)

`escanear_pdfs()` roda depois de `gerar_tudo()` e troca alguns PDFs por imagem (padrão: só `scan_*.pdf`). Os testes de conteúdo leem a massa antes dessa etapa, porque dependem do texto. Ao mexer nos defeitos em `_envelhecer()`, conferir com um OCR de verdade: o documento precisa continuar legível.

### Acentuação

Todo texto exibido (PDF, XML, dashboard, descrições do gabarito) é acentuado, em NFC. Não têm acento, de propósito: os códigos de `tipo` (`DEVOLUCAO`, `NFS-e servico`), nomes de arquivo, chaves do JSON e mensagens do terminal. Para exibir um `tipo`, usar `TIPO_LABEL`. As fontes padrão do PDF só cobrem Latin-1 e o travessão; o schema da NF-e só aceita Latin-1 (travessão não).

### Casos especiais propositalmente embutidos nos dados

O config inclui casos que testam quem for processar os PDFs depois (ex.: outro agente somando os totais):

- `fenix-2251-CANCELADA.pdf`: nota com carimbo "CANCELADA" (watermark diagonal, ver `cancelada=True` em `danfe()`) — não deve entrar no total a pagar.
- `NFe_7755_devolucao.pdf`: devolução parcial da NF 7741 (itens e preços vêm dela), valor deve ser somado como negativo (`add(..., -t, "DEVOLUCAO", ...)`).
- `NFe_12045 (1).pdf`: duplicata proposital de `NFe_12045.pdf` (mesmo NF, arquivo diferente) — deve ser contado uma vez só.
- `boleto_*.pdf`: cobrança referente a uma NF já contabilizada como "NF-e produto" — não deve ser somado de novo.
- `NFe_34122_itaoca.pdf`: nota com 2 páginas (`pagina2=True`), itens continuam na página seguinte.

Ao alterar `danfe_cfg`/`simples_cfg`/etc., preserve esses marcadores em `tipo`/`obs` se a intenção é manter os PDFs úteis como massa de teste "com pegadinha".

### Dashboard (`dashboard.html`)

`gerar_dashboard()` roda no fim de `main()`, depois de `gerar_tudo()`, e lê a lista global `registros` (já populada em memória) para montar um painel de conciliação: total líquido a pagar, vencidas vs. próximos 7 dias vs. futuras, ranking por fornecedor e uma seção de "auditoria automática" que lista cada `CANCELADA`/`DUPLICADO`/`BOLETO`/`DEVOLUCAO` com o `obs` explicando por que aquele valor não entra na soma direta.

Ponto importante: **o HTML gerado é autocontido** — não referencia nem faz link para os arquivos em `notas-fiscais/`, todos os valores são gravados como texto estático no momento da geração. Por isso `dashboard.html` continua abrindo e mostrando os números corretos mesmo depois que a pasta `notas-fiscais/` for apagada. Só é sobrescrito na próxima vez que o script rodar (sem versionamento entre execuções — cada rodada substitui o `dashboard.html` anterior).

Regras de cor seguem a skill `dataviz` do Claude Code (paleta validada com `validate_palette.js`): vermelho `#d03b3b`/`#e66767` = atrasado (status "critical"), amarelo `#fab219` = vence em 7 dias ("warning"), verde `#0ca30c` = a vencer ("good"); azul `#2a78d6`/vermelho `#d03b3b` = par divergente para valor positivo/negativo no gráfico por fornecedor. Suporta dark mode automático via `prefers-color-scheme` (sem toggle manual). Identidade nunca depende só da cor — badges de status sempre têm texto ao lado do indicador.

### Camada visual

Paleta e componentes reutilizáveis ficam no topo do arquivo: `NAVY`, `ACCENT`, `GRAY_TXT`, `GRAY_LINE`, `ROW_ALT`, `RED_STAMP` (cores), `logotipo()` (selo com iniciais do fornecedor), `faixa_topo()` (barra superior), `rodape_disclaimer()` (rodapé fixo em todo PDF). As quatro funções de layout (`danfe`, `simples`, `recibo`, `boleto`) desenham diretamente em coordenadas absolutas via `reportlab.pdfgen.canvas` (não usa Platypus/flowables) — molduras e faixas de cabeçalho de tabela precisam ser desenhadas **antes** do conteúdo que fica dentro delas, senão o retângulo preenchido é pintado por cima do texto (bug já visto neste arquivo: mover uma `c.rect(...)` de moldura para depois do cabeçalho corta o texto do cabeçalho).
