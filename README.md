# Gerador de Notas Fiscais Fictícias

Gera uma massa de dados fictícia de contas a pagar: 33 documentos em PDF (DANFE, NFS-e do Simples Nacional, recibo e boleto, com código de barras real) mais um dashboard HTML de conciliação. Feito para testar fluxos de automação/IA sobre "ler PDFs de nota fiscal e somar o que precisa ser pago" sem usar dados reais.

**Não é uma aplicação de emissão fiscal.** Todo documento gerado tem o aviso "Documento fictício... sem valor fiscal" e não tem validade jurídica.

## Por que isso existe

Ferramentas de automação (agentes de IA, RPA, etc.) costumam prometer "leio suas notas e te digo o que vencer essa semana". Testar essa promessa exige dados com armadilhas reais: uma nota cancelada, uma devolução, uma nota duplicada em dois arquivos, um boleto que cobra uma NF já contada. Este gerador cria exatamente isso, com data sempre ancorada na semana atual — o mesmo roteiro funciona hoje ou daqui a três anos.

## Como usar

**Windows, sem terminal:** duplo clique em `Gerar Notas Fiscais.bat`. Ele confere se o Python está instalado, instala as dependências na primeira vez, gera os PDFs, o dashboard e o gabarito, e abre o dashboard e a pasta de PDFs automaticamente.

**Linha de comando:**

```bash
pip install reportlab pypdfium2
python gerar_notas_fiscais.py
```

Gera `notas-fiscais/` (33 PDFs) e `dashboard.html` na raiz do projeto. Rodar de novo recria os PDFs. Se algum estiver aberto em outro programa, o script avisa qual é e não altera nada.

### Parâmetros

| Parâmetro | Efeito | Padrão |
|---|---|---|
| `--data 10/03/2027` | Dia simulado como hoje: define a semana dos documentos e o que está vencido | hoje |
| `--seed 7` | Muda itens e valores; o mesmo número repete a mesma massa | massa padrão |
| `--quantidade 200` | Total de documentos, de 10 a 5000, sempre com todas as pegadinhas | 33 |
| `--escaneados 30` | Porcentagem de PDFs em imagem, sem texto, para testar OCR (0 desliga) | só os `scan_*.pdf` |
| `--saida C:\testes\massa1` | Pasta que recebe PDFs, XMLs, dashboard e gabarito | pasta do projeto |
| `--gabarito` | Grava também a resposta esperada | desligado |

```bash
python gerar_notas_fiscais.py --data 10/03/2027 --seed 7 --quantidade 200 --saida ./massa1 --gabarito
```

Com a mesma data, seed e quantidade, a massa sai igual. Acima de 33, os documentos extras têm nome neutro (`doc_0034.pdf`), sem entregar a pegadinha. O gerador só substitui ou apaga arquivos que ele mesmo criou (listas em `.gerados.json` e `.gerados-xml.json`).

Com `--gabarito` (o `.bat` já usa), grava também a resposta esperada:

- **`registros.json`**: um registro por documento, com itens, valor impresso (`valor_documento`), se entra na soma (`soma_no_total`, `valor_no_total`), o motivo, a nota a que se refere, a chave de acesso e a linha digitável.
- **`registros_resumo.json`**: total líquido, soma ingênua (o erro de quem soma tudo), vencidas, a vencer e líquido por CNPJ.

## O que sai (massa padrão)

- **`notas-fiscais/*.pdf`** — os 33 documentos: 14 DANFEs de produto, 1 com 2 páginas, 1 cancelada, 1 devolução, 1 duplicata proposital; 6 NFS-e de serviço; 4 recibos; 5 boletos com linha digitável e código de barras no padrão FEBRABAN (Interleaved 2 of 5).
- **Identificadores bem formados**: CNPJ, chave de acesso da NF-e e linha digitável passam em validadores de dígito, mas não têm dono. Os CNPJs usam raiz `99.xxx.xxx`, sem cadastro na consulta pública em 25/12/2026, e o banco `999` não existe, então o boleto não é pagável.
- **`notas-fiscais-xml/*.xml`**: o XML de cada NF-e no leiaute 4.00, com nome pela chave (`<chave>-nfe.xml`) e os mesmos dados do PDF. Detalhes em [XML da NF-e](#xml-da-nf-e).
- **`dashboard.html`** — painel autocontido (não depende dos PDFs para funcionar, pode ser aberto mesmo depois de apagar `notas-fiscais/`) com total líquido a pagar, contas atrasadas vs. vencendo em 7 dias vs. futuras, ranking por fornecedor e uma seção de auditoria automática explicando cada exceção (por que a cancelada não entra na soma, por que a devolução é crédito, etc.).

## As pegadinhas propositais

Quem for somar os valores "manualmente" (ou automatizar essa soma) precisa lidar com:

| Caso | Arquivo | Regra |
|---|---|---|
| Nota cancelada | `fenix-2251-CANCELADA.pdf` | Fica fora do total |
| Devolução | `NFe_7755_devolucao.pdf` | Entra como crédito (valor negativo) |
| Duplicata | `NFe_12045.pdf` / `NFe_12045 (1).pdf` | Mesma NF em dois arquivos — conta uma vez só |
| Boleto | `boleto_*.pdf` | Cobrança de uma NF já contabilizada — não soma de novo |
| Nota com 2 páginas | `NFe_34122_itaoca.pdf` | Itens continuam na página seguinte |
| Documento escaneado | `scan_0043.pdf` e `scan_0044.pdf` | Imagem sem texto: só dá para ler com OCR |
| Acentuação | todos | Razão social, endereço e itens têm acento, em PDF e XML (UTF-8): pega fluxo que remove ou quebra caracteres |
| Razão social variante | `nf 12134.pdf` | Mesmo CNPJ da Alpha com nome abreviado: é um fornecedor só |

O `dashboard.html` já aplica essas regras e lista cada exceção na seção "Auditoria automática", como conferência.

## Escaneados

Página em imagem de 300 dpi, tons de cinza, com leve inclinação (até 1,6 grau), sombra, sujeira, ruído e compressão JPEG. No gabarito, o campo `escaneado` marca quais são, o que permite medir o acerto do OCR à parte. Cada página escaneada ocupa cerca de 0,6 MB e leva perto de 1 segundo para gerar: use porcentagens altas com cuidado em massas grandes.

## XML da NF-e

- **Só para os DANFEs.** NFS-e, recibo e boleto não geram XML.
- **Duplicata:** os dois PDFs têm a mesma chave, então existe um XML só.
- **Cancelada:** a nota não diz que foi cancelada; quem diz é o evento `<chave>-canc.xml`, como na vida real. Quem ler só o `-nfe.xml` vai somar o que não deve.
- **Devolução:** `finNFe=4` e `refNFe` apontando para a chave da nota de origem.
- **Não se passa por nota autorizada:** ambiente de homologação, sem assinatura digital e sem protocolo da SEFAZ. Fora isso, segue o schema oficial. Um sistema que exija `nfeProc` ou assinatura vai recusar o arquivo.
- **Tributos não são modelados:** ICMS sem destaque, sem PIS/COFINS e sem IBS/CBS.

## Requisitos

- Python 3.9+
- [`reportlab`](https://pypi.org/project/reportlab/)
- [`pypdfium2`](https://pypi.org/project/pypdfium2/), só para os escaneados (dispensável com `--escaneados 0`)

## Testes

```bash
pip install -r requirements-dev.txt
python -m pytest
```

Os testes reabrem cada PDF e conferem o que está impresso contra o gabarito.

## Detalhes de arquitetura

Para quem for mexer no código-fonte, o `CLAUDE.md` documenta a lógica de ancoragem de data, o fluxo de geração e as decisões de layout com mais profundidade.

---

Dados fictícios gerados para fins de treinamento/teste — sem valor fiscal.
