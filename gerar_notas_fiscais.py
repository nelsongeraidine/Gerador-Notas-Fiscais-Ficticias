# -*- coding: utf-8 -*-
"""
GERAR NOTAS FISCAIS FICTICIAS — versao profissional
Aula "Como automatizar tarefas com o Claude"

Mesma logica de dados e mesmas pegadinhas do preparar_exercicio.py original,
com layout de PDF redesenhado: paleta de cor, logotipo simulado, tabelas com
zebra striping, codigo de barras I2of5 (padrao FEBRABAN) no boleto e selo de
"documento ficticio" em rodape.

Uso:
    python gerar_notas_fiscais.py [--data D] [--seed N] [--quantidade N] [--escaneados PCT]
                                  [--saida PASTA] [--gabarito]
ou, no Windows, duplo clique em "Gerar Notas Fiscais.bat".
"""
import argparse, os, re, random, json, shutil, tempfile, time, html as html_lib
from datetime import date, timedelta, datetime

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.pdfgen import canvas
from reportlab.graphics.barcode import common as barcode

import escaner
import nfe_xml

# ---------------------------------------------------------------- ANCORAGEM DE DATA
ANCORA = date(2026, 6, 29)   # precisa ser segunda-feira, senao os dias da semana deslizam


def definir_data(hoje):
    """Ancora os documentos na semana de `hoje`, que tambem e o dia usado para dizer o que venceu."""
    global DATA_REFERENCIA, DATA_GRAVACAO, SHIFT
    DATA_REFERENCIA = hoje
    DATA_GRAVACAO = hoje - timedelta(days=hoje.weekday())
    SHIFT = (DATA_GRAVACAO - ANCORA).days


definir_data(date.today())   # --data troca

SEED = None   # --seed troca; None = massa padrao


def _semente(nome):
    return nome if SEED is None else f"{SEED}:{nome}"


BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, "notas-fiscais")
PASTA_XML = "notas-fiscais-xml"
W, H = A4

DEST = ("HASHTAG ELETRO COMÉRCIO DE ELETRÔNICOS LTDA", "99.472.905/0001-21",
        "Av. Rio Branco, 156 - Sala 1204 - Centro - Rio de Janeiro/RJ - CEP 20040-901")

MES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho",
       "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]

# ---------------------------------------------------------------- PALETA
NAVY = colors.HexColor("#1B2A4A")
ACCENT = colors.HexColor("#2F6FED")
GRAY_TXT = colors.HexColor("#4A5568")
GRAY_LINE = colors.HexColor("#CBD5E0")
ROW_ALT = colors.HexColor("#F3F6FB")
RED_STAMP = colors.HexColor("#C0392B")


def brl(v):
    s = f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return s


def centavos(v):
    """Valor em centavos. int(v * 100) perderia 1 centavo em casos como 34983.95."""
    return round(v * 100)


def d(s):
    dd, mm_, yy = map(int, s.split("/"))
    return date(yy, mm_, dd) + timedelta(days=SHIFT)


def f(s):
    return d(s).strftime("%d/%m/%Y") if s else ""


def ext(s):
    x = d(s)
    return f"{x.day} de {MES[x.month - 1]} de {x.year}"


def comp(s):
    x = d(s)
    m = x.month - 1 or 12
    y = x.year if x.month > 1 else x.year - 1
    return f"{MES[m - 1]}/{y}"


# ---------------------------------------------------------------- IDENTIFICADORES FISCAIS
# Bem formados (passam em validador), mas sem dono: os CNPJs usam raiz 99.xxx.xxx, sem cadastro na
# consulta publica em 25/12/2026, e o banco 999 nao existe. NAO troque por raiz ou banco real:
# completar o digito de um CNPJ inventado costuma cair em empresa ou pessoa de verdade.
BANCO = "999"
UF_IBGE = {"SP": "35", "RJ": "33", "GO": "52", "RS": "43", "MG": "31", "SC": "42"}


def so_digitos(s):
    return "".join(ch for ch in s if ch.isdigit())


def _soma_mod11(digitos):
    """Resto por 11 da soma com pesos 2 a 9, da direita para a esquerda."""
    return sum(int(x) * (2 + i % 8) for i, x in enumerate(reversed(digitos))) % 11


def dv_chave(base43):
    """DV da chave de acesso (MOC 7.0, item 2.2.6.2). A mesma regra vale para cada DV do CNPJ."""
    r = _soma_mod11(base43)
    return str(0 if r < 2 else 11 - r)


def dv_barras(base43):
    """DV geral do codigo de barras do boleto: 0, 10 e 11 viram 1."""
    r = 11 - _soma_mod11(base43)
    return str(1 if r in (0, 10, 11) else r)


def dv_mod10(campo):
    """DV de cada um dos 3 primeiros campos da linha digitavel."""
    soma = 0
    for i, x in enumerate(reversed(campo)):
        p = int(x) * (2 - i % 2)
        soma += p // 10 + p % 10
    return str(-soma % 10)


def fator_vencimento(venc):
    """Dias desde 07/10/1997; depois de 9999 (21/02/2025) recomeca em 1000."""
    dias = (venc - date(1997, 10, 7)).days
    return dias if dias < 1000 else (dias - 1000) % 9000 + 1000


def chave(forn, nf, serie, emissao, seed):
    """Chave de acesso da NF-e (44 digitos, sem espacos). emissao = data ja deslocada."""
    uf = UF_IBGE[re.search(r"/([A-Z]{2})\b", forn["end"]).group(1)]
    cnf = random.Random(_semente(seed)).randint(10_000_000, 99_999_999)
    base = (f"{uf}{emissao:%y%m}{so_digitos(forn['cnpj'])}55{int(serie):03d}{int(nf):09d}"
            f"1{cnf}")   # 1 = emissao normal
    return base + dv_chave(base)


def codigo_barras(venc, total, docnum):
    """44 digitos: banco, moeda, DV, fator, valor e campo livre (agencia, conta, documento, carteira)."""
    livre = "0001" + "00012345" + so_digitos(docnum).zfill(10) + "001"
    inicio, fim = f"{BANCO}9", f"{fator_vencimento(venc):04d}{centavos(total):010d}{livre}"
    return inicio + dv_barras(inicio + fim) + fim


def linha_digitavel(barras):
    livre = barras[19:]
    a, b, c = barras[:4] + livre[:5], livre[5:15], livre[15:]
    a, b, c = (x + dv_mod10(x) for x in (a, b, c))
    return f"{a[:5]}.{a[5:]} {b[:5]}.{b[5:]} {c[:5]}.{c[5:]} {barras[4]} {barras[5:19]}"


def iniciais(nome):
    palavras = [p for p in nome.replace("-", " ").split() if p.isalpha()]
    return (palavras[0][0] + palavras[1][0]).upper() if len(palavras) > 1 else nome[:2].upper()


def logotipo(c, x, y, nome, tamanho=14 * mm):
    """Selo quadrado com as iniciais do fornecedor, no lugar de um logo real."""
    c.saveState()
    c.setFillColor(NAVY)
    c.roundRect(x, y, tamanho, tamanho, 2 * mm, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", tamanho * 0.42)
    c.drawCentredString(x + tamanho / 2, y + tamanho * 0.32, iniciais(nome))
    c.restoreState()


def rodape_disclaimer(c, pagina=1):
    c.saveState()
    c.setFont("Helvetica-Oblique", 6.5)
    c.setFillColor(GRAY_TXT)
    c.drawCentredString(W / 2, 10 * mm,
                         "Documento fictício gerado para fins de treinamento — sem valor fiscal")
    c.drawRightString(W - 15 * mm, 10 * mm, f"pág. {pagina}")
    c.restoreState()


def faixa_topo(c, y, altura=6 * mm):
    c.saveState()
    c.setFillColor(NAVY)
    c.rect(0, y, W, altura, stroke=0, fill=1)
    c.restoreState()


# ---------------------------------------------------------------- LAYOUT 1: DANFE
ITENS_PAGINA2 = 2   # quantos itens vao para a pagina 2 quando pagina2=True


def tabela_itens(c, y, itens):
    """Desenha cabecalho e linhas dos itens; devolve o y logo abaixo da ultima linha."""
    x_cod, x_desc = 20 * mm, 38 * mm                         # alinhadas a esquerda
    x_qtd, x_unit, x_total = 125 * mm, 158 * mm, W - 20 * mm  # alinhadas a direita
    c.setFillColor(NAVY)
    c.rect(15 * mm, y - 1 * mm, W - 30 * mm, 5.5 * mm, stroke=0, fill=1)
    c.setFont("Helvetica-Bold", 6.5)
    c.setFillColor(colors.white)
    c.drawString(x_cod, y + 0.8 * mm, "CÓDIGO")
    c.drawString(x_desc, y + 0.8 * mm, "DESCRIÇÃO")
    c.drawRightString(x_qtd, y + 0.8 * mm, "QTD")
    c.drawRightString(x_unit, y + 0.8 * mm, "UNIT")
    c.drawRightString(x_total, y + 0.8 * mm, "TOTAL")
    y -= 6.5 * mm

    c.setFont("Helvetica", 7)
    for i, it in enumerate(itens):
        if i % 2 == 1:
            c.setFillColor(ROW_ALT)
            c.rect(15 * mm, y - 1.3 * mm, W - 30 * mm, 5 * mm, stroke=0, fill=1)
        c.setFillColor(colors.black)
        c.drawString(x_cod, y, it["cod"])
        c.drawString(x_desc, y, it["desc"][:52])
        c.drawRightString(x_qtd, y, str(it["qtd"]))
        c.drawRightString(x_unit, y, brl(it["unit"]))
        c.drawRightString(x_total, y, brl(it["qtd"] * it["unit"]))
        y -= 5 * mm
    return y


def danfe(path, forn, nf, serie, emissao, itens, total, chave, obs=None,
          pagina2=False, cancelada=False, operacao="1 - SAÍDA"):
    c = canvas.Canvas(path, pagesize=A4)
    faixa_topo(c, H - 8 * mm)
    c.setStrokeColor(GRAY_LINE)
    c.setLineWidth(1)
    c.rect(15 * mm, 15 * mm, W - 30 * mm, H - 28 * mm)

    y = H - 20 * mm
    logotipo(c, 20 * mm, y - 10 * mm, forn["nome"])
    c.setFont("Helvetica-Bold", 14)
    c.setFillColor(NAVY)
    c.drawString(37 * mm, y - 2 * mm, "DANFE")
    c.setFont("Helvetica", 7)
    c.setFillColor(GRAY_TXT)
    c.drawString(37 * mm, y - 7 * mm, "Documento Auxiliar da Nota Fiscal Eletrônica")

    c.setFillColor(NAVY)
    c.setFont("Helvetica-Bold", 10)
    c.drawRightString(W - 20 * mm, y - 1 * mm, f"N. {nf}  -  SÉRIE {serie}")
    c.setFont("Helvetica", 7)
    c.setFillColor(GRAY_TXT)
    c.drawRightString(W - 20 * mm, y - 6 * mm, operacao)

    y -= 15 * mm
    c.setStrokeColor(GRAY_LINE)
    c.setLineWidth(0.6)
    c.line(15 * mm, y, W - 15 * mm, y)

    c.setFont("Helvetica", 6.5)
    c.setFillColor(GRAY_TXT)
    c.drawString(20 * mm, y - 4 * mm, "CHAVE DE ACESSO")
    c.setFont("Courier-Bold", 8)
    c.setFillColor(colors.black)
    c.drawString(20 * mm, y - 8.5 * mm, " ".join(chave[i:i + 4] for i in range(0, 44, 4)))
    y -= 13 * mm
    c.setStrokeColor(GRAY_LINE)
    c.line(15 * mm, y, W - 15 * mm, y)

    def bloco(titulo, y0):
        c.setFont("Helvetica-Bold", 7)
        c.setFillColor(ACCENT)
        c.drawString(20 * mm, y0 - 5 * mm, titulo)

    bloco("EMITENTE", y)
    c.setFont("Helvetica-Bold", 8.5)
    c.setFillColor(colors.black)
    c.drawString(20 * mm, y - 10 * mm, forn["nome"])
    c.setFont("Helvetica", 7)
    c.setFillColor(GRAY_TXT)
    c.drawString(20 * mm, y - 14 * mm, forn["end"])
    c.drawString(20 * mm, y - 18 * mm, f"CNPJ: {forn['cnpj']}    IE: {forn['ie']}")
    c.setFillColor(colors.black)
    c.setFont("Helvetica", 7.5)
    c.drawRightString(W - 20 * mm, y - 10 * mm, f"DATA DE EMISSÃO: {emissao}")
    y -= 24 * mm
    c.setStrokeColor(GRAY_LINE)
    c.line(15 * mm, y, W - 15 * mm, y)

    bloco("DESTINATÁRIO / REMETENTE", y)
    c.setFont("Helvetica-Bold", 8.5)
    c.setFillColor(colors.black)
    c.drawString(20 * mm, y - 10 * mm, DEST[0])
    c.setFont("Helvetica", 7)
    c.setFillColor(GRAY_TXT)
    c.drawString(20 * mm, y - 14 * mm, DEST[2])
    c.drawString(20 * mm, y - 18 * mm, f"CNPJ: {DEST[1]}")
    y -= 24 * mm
    c.setStrokeColor(GRAY_LINE)
    c.line(15 * mm, y, W - 15 * mm, y)

    bloco("DADOS DOS PRODUTOS / SERVIÇOS", y)
    y -= 12 * mm
    itens_p1, itens_p2 = (itens[:-ITENS_PAGINA2], itens[-ITENS_PAGINA2:]) if pagina2 else (itens, [])
    y = tabela_itens(c, y, itens_p1)
    if itens_p2:
        c.setFont("Helvetica-Oblique", 7)
        c.setFillColor(GRAY_TXT)
        c.drawString(38 * mm, y, "Continua na página 2")
        y -= 5 * mm

    y -= 3 * mm
    c.setStrokeColor(GRAY_LINE)
    c.line(15 * mm, y, W - 15 * mm, y)

    c.setFillColor(NAVY)
    c.rect(15 * mm, y - 12 * mm, W - 30 * mm, 8.5 * mm, stroke=0, fill=1)
    c.setFont("Helvetica-Bold", 11)
    c.setFillColor(colors.white)
    c.drawRightString(W - 20 * mm, y - 8.5 * mm, f"VALOR TOTAL DA NOTA    R$ {brl(total)}")
    c.setFont("Helvetica", 7.5)
    c.drawString(20 * mm, y - 8.5 * mm, f"VENCIMENTO: {forn.get('venc', '')}")

    if obs:
        c.setFont("Helvetica", 7)
        c.setFillColor(GRAY_TXT)
        c.drawString(20 * mm, y - 18 * mm, "INFORMAÇÕES COMPLEMENTARES:")
        c.drawString(20 * mm, y - 22 * mm, obs)

    if cancelada:
        c.saveState()
        c.setFont("Helvetica-Bold", 60)
        c.setFillColor(RED_STAMP)
        c.setFillAlpha(0.28)
        c.translate(W / 2, H / 2)
        c.rotate(35)
        c.drawCentredString(0, 0, "CANCELADA")
        c.restoreState()

    rodape_disclaimer(c, 1)

    if pagina2:
        c.showPage()
        faixa_topo(c, H - 8 * mm)
        c.setFont("Helvetica-Bold", 11)
        c.setFillColor(NAVY)
        c.drawString(20 * mm, H - 22 * mm, "DANFE - CONTINUAÇÃO")
        c.setFont("Helvetica", 8)
        c.setFillColor(GRAY_TXT)
        c.drawString(20 * mm, H - 29 * mm, f"Nota Fiscal n. {nf} - {forn['nome']}")
        c.setFillColor(colors.black)
        c.drawString(20 * mm, H - 37 * mm, "Continuação dos itens:")
        yy = tabela_itens(c, H - 45 * mm, itens_p2)
        c.setFont("Helvetica-Bold", 9)
        c.setFillColor(NAVY)
        c.drawRightString(W - 20 * mm, yy - 8 * mm, f"TOTAL GERAL: R$ {brl(total)}")
        rodape_disclaimer(c, 2)

    c.save()


# ---------------------------------------------------------------- LAYOUT 2: Simples Nacional (NFS-e)
def simples(path, forn, nf, emissao, desc, total, venc):
    c = canvas.Canvas(path, pagesize=A4)
    faixa_topo(c, H - 8 * mm)
    c.setStrokeColor(GRAY_LINE)
    c.setLineWidth(1)
    c.rect(15 * mm, 22 * mm, W - 30 * mm, H - 33 * mm)

    y = H - 24 * mm
    logotipo(c, W / 2 - 7 * mm, y - 4 * mm, forn["nome"])
    c.setFont("Helvetica-Bold", 13)
    c.setFillColor(NAVY)
    c.drawCentredString(W / 2, y - 14 * mm, forn["nome"])
    c.setFont("Helvetica", 8)
    c.setFillColor(GRAY_TXT)
    c.drawCentredString(W / 2, y - 19 * mm, forn["end"])
    c.drawCentredString(W / 2, y - 23 * mm, f"CNPJ {forn['cnpj']}  -  Optante pelo Simples Nacional")

    y -= 32 * mm
    c.setStrokeColor(GRAY_LINE)
    c.line(15 * mm, y, W - 15 * mm, y)
    y -= 9 * mm

    c.setFillColor(ACCENT)
    c.setFont("Helvetica-Bold", 11)
    c.drawString(20 * mm, y, f"NOTA FISCAL DE SERVIÇO Nº {nf}")
    c.setFillColor(GRAY_TXT)
    c.setFont("Helvetica", 9)
    c.drawRightString(W - 20 * mm, y, f"Data: {emissao}")
    y -= 12 * mm

    c.setFont("Helvetica-Bold", 9)
    c.setFillColor(colors.black)
    c.drawString(20 * mm, y, "Tomador:")
    c.setFont("Helvetica", 9)
    c.setFillColor(GRAY_TXT)
    c.drawString(45 * mm, y, DEST[0])
    y -= 5 * mm
    c.drawString(45 * mm, y, f"CNPJ {DEST[1]}")
    y -= 14 * mm

    c.setFillColor(NAVY)
    c.rect(15 * mm, y - 1 * mm, W - 30 * mm, 6 * mm, stroke=0, fill=1)
    c.setFont("Helvetica-Bold", 8.5)
    c.setFillColor(colors.white)
    c.drawString(20 * mm, y + 0.7 * mm, "DISCRIMINAÇÃO DOS SERVIÇOS")
    y -= 10 * mm
    c.setFont("Helvetica", 9)
    c.setFillColor(colors.black)
    for i, l in enumerate(desc):
        if i % 2 == 1:
            c.setFillColor(ROW_ALT)
            c.rect(15 * mm, y - 1.3 * mm, W - 30 * mm, 6 * mm, stroke=0, fill=1)
        c.setFillColor(colors.black)
        c.drawString(20 * mm, y, l)
        y -= 6 * mm

    y -= 6 * mm
    c.setStrokeColor(GRAY_LINE)
    c.line(15 * mm, y, W - 15 * mm, y)

    c.setFillColor(NAVY)
    c.rect(15 * mm, y - 12 * mm, W - 30 * mm, 8.5 * mm, stroke=0, fill=1)
    c.setFont("Helvetica-Bold", 12)
    c.setFillColor(colors.white)
    c.drawRightString(W - 20 * mm, y - 8.5 * mm, f"VALOR TOTAL: R$ {brl(total)}")
    c.setFont("Helvetica", 8.5)
    c.drawString(20 * mm, y - 8.5 * mm, f"Vencimento: {venc}")

    c.setFont("Helvetica", 7)
    c.setFillColor(GRAY_TXT)
    c.drawCentredString(W / 2, 17 * mm, "Documento emitido por ME ou EPP optante pelo Simples Nacional.")

    rodape_disclaimer(c, 1)
    c.save()


# ---------------------------------------------------------------- LAYOUT 3: Recibo
def recibo(path, forn, nf, emissao_ext, total, servico, venc):
    c = canvas.Canvas(path, pagesize=A4)
    faixa_topo(c, H - 8 * mm)

    y = H - 45 * mm
    c.setFont("Times-Bold", 17)
    c.setFillColor(NAVY)
    c.drawCentredString(W / 2, y, "RECIBO DE PRESTAÇÃO DE SERVIÇOS")
    c.setFont("Times-Roman", 10)
    c.setFillColor(GRAY_TXT)
    c.drawCentredString(W / 2, y - 7 * mm, f"Documento nº {nf}")
    y -= 22 * mm

    c.setFillColor(colors.HexColor("#EAF1FF"))
    c.roundRect(18 * mm, y - 12 * mm, 80 * mm, 16 * mm, 2 * mm, stroke=0, fill=1)
    c.setFont("Times-Bold", 20)
    c.setFillColor(NAVY)
    c.drawString(22 * mm, y - 5 * mm, f"R$ {brl(total)}")
    y -= 22 * mm

    c.setFont("Times-Roman", 11)
    c.setFillColor(colors.black)
    txt = (f"Recebi(emos) de {DEST[0]}, inscrita no CNPJ sob o nº {DEST[1]}, "
           f"a importância acima referente a {servico}.")
    words, line = txt.split(), ""
    for w in words:
        if c.stringWidth(line + w + " ", "Times-Roman", 11) > W - 40 * mm:
            c.drawString(20 * mm, y, line)
            y -= 6 * mm
            line = ""
        line += w + " "
    c.drawString(20 * mm, y, line)
    y -= 14 * mm

    c.setFont("Times-Roman", 11)
    c.drawString(20 * mm, y, f"Pagamento previsto para {venc}.")
    y -= 20 * mm
    c.drawString(20 * mm, y, f"Rio de Janeiro, {emissao_ext}.")
    y -= 25 * mm

    c.setStrokeColor(GRAY_LINE)
    c.line(20 * mm, y, 100 * mm, y)
    c.setFont("Times-Roman", 9)
    c.setFillColor(GRAY_TXT)
    c.drawString(20 * mm, y - 5 * mm, forn["nome"])
    c.drawString(20 * mm, y - 10 * mm, f"CNPJ: {forn['cnpj']}")

    rodape_disclaimer(c, 1)
    c.save()


# ---------------------------------------------------------------- LAYOUT 4: Boleto (com codigo de barras real)
def boleto(path, forn, nf, venc, total, docnum, barras):
    c = canvas.Canvas(path, pagesize=A4)
    faixa_topo(c, H - 8 * mm)

    y = H - 20 * mm
    logotipo(c, 15 * mm, y - 9 * mm, forn["nome"], tamanho=11 * mm)
    c.setFont("Helvetica-Bold", 11)
    c.setFillColor(NAVY)
    c.drawString(29 * mm, y - 3 * mm, f"BANCO FICTÍCIO {BANCO}")
    c.setFont("Helvetica", 6.5)
    c.setFillColor(GRAY_TXT)
    c.drawString(29 * mm, y - 8 * mm, "Ficha de Compensação")

    c.setFont("Helvetica-Bold", 9)
    c.setFillColor(colors.black)
    c.drawRightString(W - 15 * mm, y - 5 * mm, linha_digitavel(barras))

    y -= 12 * mm
    c.setStrokeColor(NAVY)
    c.setLineWidth(1.2)
    c.line(15 * mm, y, W - 15 * mm, y)
    y -= 8 * mm

    def campo(label, valor, x, yy, fonte=9, destaque=False):
        c.setFont("Helvetica", 6.5)
        c.setFillColor(GRAY_TXT)
        c.drawString(x, yy, label)
        c.setFont("Helvetica-Bold" if destaque else "Helvetica", fonte)
        c.setFillColor(NAVY if destaque else colors.black)
        c.drawString(x, yy - 4.5 * mm, valor)

    campo("Beneficiário", f"{forn['nome']}  -  CNPJ {forn['cnpj']}", 15 * mm, y)
    c.setFont("Helvetica", 6.5)
    c.setFillColor(GRAY_TXT)
    c.drawRightString(W - 15 * mm, y, "Vencimento")
    c.setFont("Helvetica-Bold", 10)
    c.setFillColor(RED_STAMP)
    c.drawRightString(W - 15 * mm, y - 4.5 * mm, venc)

    y -= 10 * mm
    c.setStrokeColor(GRAY_LINE)
    c.line(15 * mm, y, W - 15 * mm, y)
    y -= 8 * mm

    campo("Pagador", DEST[0], 15 * mm, y, destaque=True)
    c.setFont("Helvetica", 8)
    c.setFillColor(GRAY_TXT)
    c.drawString(15 * mm, y - 9 * mm, f"CNPJ {DEST[1]}")

    y -= 15 * mm
    c.setStrokeColor(GRAY_LINE)
    c.line(15 * mm, y, W - 15 * mm, y)
    y -= 8 * mm

    campo("Número do documento", docnum, 15 * mm, y)
    c.setFont("Helvetica", 6.5)
    c.setFillColor(GRAY_TXT)
    c.drawRightString(W - 15 * mm, y, "(=) Valor do documento")
    c.setFont("Helvetica-Bold", 12)
    c.setFillColor(NAVY)
    c.drawRightString(W - 15 * mm, y - 4.5 * mm, brl(total))

    y -= 12 * mm
    c.setStrokeColor(GRAY_LINE)
    c.line(15 * mm, y, W - 15 * mm, y)
    y -= 8 * mm

    c.setFont("Helvetica", 6.5)
    c.setFillColor(GRAY_TXT)
    c.drawString(15 * mm, y, "Instruções")
    c.setFont("Helvetica", 8)
    c.setFillColor(colors.black)
    c.drawString(15 * mm, y - 5 * mm, f"Referente à Nota Fiscal {nf}.")
    c.drawString(15 * mm, y - 9.5 * mm, "Após o vencimento, cobrar multa de 2% e juros de 1% ao mês.")

    c.setStrokeColor(GRAY_LINE)
    c.line(15 * mm, 33 * mm, W - 15 * mm, 33 * mm)
    c.setFont("Helvetica", 7)
    c.setFillColor(GRAY_TXT)
    c.drawString(15 * mm, 28 * mm, "Autenticação mecânica")

    # 44 digitos em I2of5 com ratio 3 ocupam 405 modulos; a norma pede 103 mm x 13 mm
    bc = barcode.I2of5(barras, barWidth=103 * mm / 405, ratio=3, barHeight=13 * mm,
                       checksum=0, bearers=0, quiet=0)
    bc.drawOn(c, 15 * mm, 14 * mm)

    rodape_disclaimer(c, 1)
    c.save()


# ---------------------------------------------------------------- DADOS (fornecedores, itens, roteiro)
F = {
 "alpha":   {"nome": "ALPHA DISTRIBUIDORA DE COMPONENTES LTDA", "cnpj": "99.331.208/0001-50",
             "ie": "86.412.339", "end": "Rod. Presidente Dutra, km 163 - Guarulhos/SP - CEP 07034-000"},
 "alpha2":  {"nome": "ALPHA DISTRIB. COMPONENTES LTDA - ME", "cnpj": "99.331.208/0001-50",
             "ie": "86.412.339", "end": "Rod. Pres. Dutra, km 163 - Guarulhos/SP"},
 "beta":    {"nome": "BETA LOGÍSTICA E TRANSPORTES S.A.", "cnpj": "99.905.114/0001-48",
             "ie": "77.201.884", "end": "Av. Brasil, 22400 - Irajá - Rio de Janeiro/RJ - CEP 21530-001"},
 "cerrado": {"nome": "CERRADO EMBALAGENS INDÚSTRIA LTDA", "cnpj": "99.660.473/0001-82",
             "ie": "55.309.117", "end": "Distrito Industrial, Quadra 7 - Anápolis/GO - CEP 75132-020"},
 "delta":   {"nome": "DELTA SOLUÇÕES EM TI LTDA", "cnpj": "99.208.665/0001-52",
             "ie": "ISENTO", "end": "Rua da Assembleia, 10 - Sala 3301 - Rio de Janeiro/RJ"},
 "eletro":  {"nome": "ELETROPEÇAS SUL COMÉRCIO LTDA", "cnpj": "99.774.520/0001-19",
             "ie": "243/0091772", "end": "Av. Ipiranga, 6681 - Porto Alegre/RS - CEP 90619-900"},
 "fenix":   {"nome": "FÊNIX MATERIAIS ELÉTRICOS EIRELI", "cnpj": "99.117.903/0001-14",
             "ie": "33.918.220", "end": "Rua Silva Jardim, 405 - Belo Horizonte/MG"},
 "gama":    {"nome": "GAMA SERVIÇOS CONTÁBEIS LTDA", "cnpj": "99.442.089/0001-03",
             "ie": "ISENTO", "end": "Rua Voluntários da Pátria, 190 - Botafogo - Rio de Janeiro/RJ"},
 "horizon": {"nome": "HORIZONTE MARKETING DIGITAL ME", "cnpj": "99.550.712/0001-41",
             "ie": "ISENTO", "end": "Rua Visconde de Pirajá, 550 - Ipanema - Rio de Janeiro/RJ"},
 "ita":     {"nome": "ITAOCA IMPORTAÇÃO E EXPORTAÇÃO LTDA", "cnpj": "99.983.226/0001-17",
             "ie": "41.775.083", "end": "Av. Portuária, 1200 - Itajaí/SC - CEP 88301-600"},
 "jaguar":  {"nome": "JAGUAR FERRAMENTAS INDUSTRIAIS LTDA", "cnpj": "99.006.441/0001-68",
             "ie": "90.334.507", "end": "Rua Joinville, 88 - Blumenau/SC"},
 "kappa":   {"nome": "KAPPA LIMPEZA E CONSERVAÇÃO LTDA", "cnpj": "99.877.360/0001-33",
             "ie": "ISENTO", "end": "Rua São Clemente, 300 - Botafogo - Rio de Janeiro/RJ"},
}

# Enderecos estruturados para o XML. CRT: 1 = Simples Nacional, 3 = regime normal (S.A. nao pode ser Simples).
_GUARULHOS = {"lgr": "Rod. Presidente Dutra, km 163", "nro": "S/N", "bairro": "NÃO INFORMADO", "cmun": "3518800",
              "mun": "Guarulhos", "uf": "SP", "cep": "07034000", "crt": "1"}
ENDERECO = {
    "alpha": _GUARULHOS, "alpha2": _GUARULHOS,
    "beta": {"lgr": "Av. Brasil", "nro": "22400", "bairro": "Irajá", "cmun": "3304557",
             "mun": "Rio de Janeiro", "uf": "RJ", "cep": "21530001", "crt": "3"},
    "cerrado": {"lgr": "Distrito Industrial, Quadra 7", "nro": "S/N", "bairro": "Distrito Industrial",
                "cmun": "5201108", "mun": "Anápolis", "uf": "GO", "cep": "75132020", "crt": "1"},
    "eletro": {"lgr": "Av. Ipiranga", "nro": "6681", "bairro": "NÃO INFORMADO", "cmun": "4314902",
               "mun": "Porto Alegre", "uf": "RS", "cep": "90619900", "crt": "1"},
    "fenix": {"lgr": "Rua Silva Jardim", "nro": "405", "bairro": "NÃO INFORMADO", "cmun": "3106200",
              "mun": "Belo Horizonte", "uf": "MG", "cep": "30000000", "crt": "1"},
    "ita": {"lgr": "Av. Portuária", "nro": "1200", "bairro": "NÃO INFORMADO", "cmun": "4208203",
            "mun": "Itajaí", "uf": "SC", "cep": "88301600", "crt": "1"},
    "jaguar": {"lgr": "Rua Joinville", "nro": "88", "bairro": "NÃO INFORMADO", "cmun": "4202404",
               "mun": "Blumenau", "uf": "SC", "cep": "89000000", "crt": "1"},
}
DEST_XML = {"nome": DEST[0], "cnpj": DEST[1], "lgr": "Av. Rio Branco", "nro": "156", "bairro": "Centro",
            "cmun": "3304557", "mun": "Rio de Janeiro", "uf": "RJ", "cep": "20040901"}

PROD = [("CB-4410", "Cabo flexível 2,5mm 750V rolo 100m"), ("CN-8802", "Conector RJ45 cat6 blindado cx 100un"),
        ("FT-1190", "Fita isolante 19mm x 20m"), ("DJ-3320", "Disjuntor bipolar 40A curva C"),
        ("TR-7715", "Transformador 500VA bivolt"), ("LM-2204", "Luminária LED 36W 4000K"),
        ("PL-0093", "Placa de montagem 300x400mm"), ("RS-5561", "Resistor precisão 1% kit 500un"),
        ("EM-3341", "Caixa papelão ondulado 40x30x25"), ("EM-7782", "Plástico bolha bobina 1,2m x 100m"),
        ("FR-2210", "Frete rodoviário carga fracionada"), ("PC-9931", "Fonte chaveada 12V 10A"),
        ("SN-1123", "Sensor de presença infravermelho"), ("TM-4402", "Terminal tubular ilhós kit 1000un")]

registros = []


PAGAVEIS = ("NF-e produto", "NFS-e servico", "Recibo")
CREDITO = ("DEVOLUCAO",)
EXCLUIDOS = ("CANCELADA", "DUPLICADO", "BOLETO")

MOTIVO = {
    "NF-e produto": "Nota a pagar",
    "NFS-e servico": "Nota de serviço a pagar",
    "Recibo": "Recibo a pagar",
    "DEVOLUCAO": "Crédito: abate do total",
    "CANCELADA": "Nota cancelada: não há o que pagar",
    "DUPLICADO": "Cópia de nota já contada",
    "BOLETO": "Cobrança de nota já contada",
}


def add(arquivo, forn, cnpj, nf, emissao, venc, valor, tipo, obs="", valor_documento=None,
        itens_doc=(), paginas=1, descricao=(), refere_se_a="", chave_acesso="", barras="",
        venc_impresso="", info="", cancelada_em=""):
    """valor = valor contabil (0 na cancelada, negativo na devolucao);
    valor_documento = valor impresso no PDF, sempre positivo."""
    soma = tipo in PAGAVEIS + CREDITO
    corte = len(itens_doc) - ITENS_PAGINA2 if paginas == 2 else len(itens_doc)
    registros.append(dict(
        arquivo=arquivo, fornecedor=forn, cnpj=cnpj, nf=nf,
        emissao=emissao, vencimento=venc, valor=valor, tipo=tipo, obs=obs,
        valor_documento=abs(valor) if valor_documento is None else valor_documento,
        soma_no_total=soma, valor_no_total=valor if soma else 0.0, motivo=MOTIVO[tipo],
        chave_acesso=chave_acesso, codigo_barras=barras,
        linha_digitavel=linha_digitavel(barras) if barras else "",
        escaneado=False, xml=f"{chave_acesso}-nfe.xml" if chave_acesso else "",
        xml_cancelamento=f"{chave_acesso}-canc.xml" if cancelada_em else "",
        vencimento_impresso=venc_impresso or venc, cancelada_em=cancelada_em, info_complementar=info or "",
        refere_se_a=refere_se_a, paginas=paginas, descricao=list(descricao),
        itens=[dict(it, total=round(it["qtd"] * it["unit"], 2), pagina=1 if i < corte else 2)
               for i, it in enumerate(itens_doc)]))


def itens(n, seed):
    r = random.Random(_semente(seed))
    out = []
    for cod, desc in r.sample(PROD, n):
        out.append({"cod": cod, "desc": desc, "qtd": r.randint(1, 40), "unit": round(r.uniform(12, 890), 2)})
    return out


def tot(its):
    return round(sum(i["qtd"] * i["unit"] for i in its), 2)


# ---------------------------------------------------------------- ROTEIRO
# Ordem em que os documentos entram quando --quantidade e menor que 33. Os 10 primeiros cobrem
# todas as pegadinhas e layouts; boleto, duplicata e devolucao vem sempre depois da nota de origem.
ORDEM_BASE = [
    "NFe_12045.pdf", "NFe_12045 (1).pdf", "boleto_alpha_12045.pdf", "nf 12134.pdf",
    "NFe_7741_eletropecas.pdf", "NFe_7755_devolucao.pdf", "fenix-2251-CANCELADA.pdf",
    "NFe_34122_itaoca.pdf", "kappa_nf_889.pdf", "recibo_kappa_junho.pdf",
    "cerrado_45120.pdf", "boleto_cerrado_45120.pdf", "delta_nfse_1104.pdf", "scan_0044.pdf",
    "boleto_jaguar_5580.pdf", "recibo_gama_extra.pdf", "NFe_00887_beta.pdf", "boleto_beta_887.pdf",
    "fenix-2210.pdf", "horizonte_nfse_558.pdf", "boleto_eletropecas_7741.pdf", "recibo_delta_projeto.pdf",
    "NFe_12088.pdf", "nfse_gama_contabil_0620.pdf", "NFe_00902_beta.pdf", "cerrado_45318.pdf",
    "recibo_horizonte_consultoria.pdf", "NFe_7802_eletropecas.pdf", "delta_nfse_1131.pdf",
    "fenix-2266.pdf", "scan_0043.pdf", "horizonte_nfse_566.pdf", "NFe_5619_jaguar.pdf",
]
QTD_MINIMA, QTD_MAXIMA = 10, 5000

DESCRICOES = {
    "delta_a": lambda em: [f"Manutenção mensal de infraestrutura de rede - competência {comp(em)}",
                            "Suporte técnico remoto - 20 horas contratadas",
                            "Licença de monitoramento - 12 pontos"],
    "delta_b": lambda em: [f"Manutenção mensal de infraestrutura de rede - competência {comp(em)}",
                            "Suporte técnico remoto - 20 horas contratadas"],
    "gama": lambda em: [f"Honorários contábeis - competência {comp(em)}",
                         "Escrituração fiscal e folha de pagamento (31 colaboradores)"],
    "horiz_a": lambda em: ["Gestão de tráfego pago - Meta Ads e Google Ads",
                            "Produção de 8 criativos estáticos", "Relatório de performance mensal"],
    "horiz_b": lambda em: [f"Verba de mídia repassada - campanha institucional {comp(em).split('/')[0]}"],
    "kappa": lambda em: ["Serviço de limpeza e conservação - posto fixo 8h/dia",
                          "Fornecimento de materiais de higiene"],
}


def valor_servico(valor, nome):
    """Valor fixo na massa padrao; com --seed, varia ate 30% para mais ou para menos."""
    if SEED is None:
        return valor
    return round(valor * random.Random(_semente(nome)).uniform(0.7, 1.3), 2)


def itens_devolvidos(its):
    """Metade da quantidade dos 2 primeiros itens da nota de origem."""
    return [dict(it, qtd=max(1, it["qtd"] // 2)) for it in its[:2]]


# As funcoes emitir_* desenham o PDF e registram o documento. em/vc sao datas do roteiro, sem deslocar.
def emitir_danfe(destino, arq, fk, nf, serie, em, vc, its, semente, tipo="NF-e produto",
                 obs_pdf=None, obs="", refere_se_a="", paginas=1, cancelada_em=""):
    fo = dict(F[fk]); fo["venc"] = f(vc)
    t = tot(its)
    k = chave(fo, nf, serie, d(em), semente)
    if tipo == "CANCELADA":
        obs_pdf = f"NOTA FISCAL CANCELADA EM {f(cancelada_em)} - EVENTO 110111 HOMOLOGADO."
        obs = "Deve ficar FORA do total a pagar"
    elif tipo == "DEVOLUCAO":
        codigo = nfe_xml.cfop(True, ENDERECO[fk]["uf"], DEST_XML["uf"])
        obs_pdf = f"NF de DEVOLUÇÃO de mercadoria ref. NF {refere_se_a}. CFOP {codigo}."
        obs = "Entra como crédito (valor negativo)"
    danfe(os.path.join(destino, arq), fo, nf, serie, f(em), its, t, k, obs=obs_pdf, pagina2=paginas == 2,
          cancelada=tipo == "CANCELADA", operacao="0 - ENTRADA" if tipo == "DEVOLUCAO" else "1 - SAÍDA")
    valor = {"CANCELADA": 0.0, "DEVOLUCAO": -t}.get(tipo, t)
    add(arq, fo["nome"], fo["cnpj"], nf, f(em), "" if tipo == "CANCELADA" else f(vc), valor, tipo, obs,
        valor_documento=t, itens_doc=its, paginas=paginas, chave_acesso=k, refere_se_a=refere_se_a,
        venc_impresso=f(vc), info=obs_pdf, cancelada_em=f(cancelada_em))


def emitir_nfse(destino, arq, fk, nf, em, vc, descricao, valor):
    simples(os.path.join(destino, arq), F[fk], nf, f(em), descricao, valor, f(vc))
    add(arq, F[fk]["nome"], F[fk]["cnpj"], nf, f(em), f(vc), valor, "NFS-e servico", descricao=descricao)


def emitir_recibo(destino, arq, fk, nf, em, vc, valor, servico):
    recibo(os.path.join(destino, arq), F[fk], nf, ext(em), valor, servico, f(vc))
    add(arq, F[fk]["nome"], F[fk]["cnpj"], nf, f(em), f(vc), valor, "Recibo", "Data por extenso no documento",
        descricao=[servico])


def emitir_boleto(destino, arq, fk, nf, vc, docnum):
    valor = next(r["valor"] for r in registros if r["nf"] == nf and r["tipo"] == "NF-e produto")
    barras = codigo_barras(d(vc), valor, docnum)
    boleto(os.path.join(destino, arq), F[fk], nf, f(vc), valor, docnum, barras)
    add(arq, F[fk]["nome"], F[fk]["cnpj"], nf, "", f(vc), valor, "BOLETO",
        f"Cobrança da NF {nf} - NÃO somar de novo", refere_se_a=nf, barras=barras)


def gerar_tudo(destino, quantidade=len(ORDEM_BASE)):
    """Desenha `quantidade` PDFs em `destino` e preenche `registros`."""
    registros.clear()
    gerar_base(destino, set(ORDEM_BASE[:quantidade]))
    gerar_extras(destino, quantidade - len(ORDEM_BASE))


def gerar_base(destino, usar):
    danfe_cfg = [
        ("NFe_12045.pdf", "alpha", "12045", "1", "03/06/2026", "10/07/2026", 3),
        ("NFe_12088.pdf", "alpha", "12088", "1", "11/06/2026", "11/07/2026", 4),
        ("nf 12134.pdf", "alpha2", "12134", "1", "24/06/2026", "24/07/2026", 2),
        ("NFe_00887_beta.pdf", "beta", "887", "2", "05/06/2026", "20/06/2026", 1),
        ("NFe_00902_beta.pdf", "beta", "902", "2", "19/06/2026", "04/07/2026", 1),
        ("cerrado_45120.pdf", "cerrado", "45120", "1", "02/06/2026", "02/08/2026", 3),
        ("cerrado_45318.pdf", "cerrado", "45318", "1", "23/06/2026", "23/08/2026", 2),
        ("NFe_7741_eletropecas.pdf", "eletro", "7741", "4", "09/06/2026", "09/07/2026", 5),
        ("NFe_7802_eletropecas.pdf", "eletro", "7802", "4", "26/06/2026", "26/07/2026", 3),
        ("fenix-2210.pdf", "fenix", "2210", "1", "06/06/2026", "21/06/2026", 4),
        ("fenix-2266.pdf", "fenix", "2266", "1", "17/06/2026", "02/07/2026", 2),
        ("scan_0043.pdf", "ita", "33901", "1", "12/06/2026", "12/08/2026", 4),
        ("scan_0044.pdf", "jaguar", "5580", "1", "15/06/2026", "30/06/2026", 3),
        ("NFe_5619_jaguar.pdf", "jaguar", "5619", "1", "29/06/2026", "14/07/2026", 2),
    ]
    for arq, fk, nf, serie, em, vc, n in danfe_cfg:
        if arq in usar:
            emitir_danfe(destino, arq, fk, nf, serie, em, vc, itens(n, arq), arq)

    emitir_danfe(destino, "NFe_34122_itaoca.pdf", "ita", "34122", "1", "28/06/2026", "28/07/2026",
                 itens(6, "ita2p"), "ita2p", obs_pdf="Mercadoria importada. DI 26/0455102-8.", paginas=2,
                 obs="Nota com 2 páginas - itens continuam na pág. 2")
    emitir_danfe(destino, "fenix-2251-CANCELADA.pdf", "fenix", "2251", "1", "10/06/2026", "05/07/2026",
                 itens(3, "canc"), "canc", tipo="CANCELADA", cancelada_em="11/06/2026")
    emitir_danfe(destino, "NFe_7755_devolucao.pdf", "eletro", "7755", "4", "14/06/2026", "",
                 itens_devolvidos(itens(5, "NFe_7741_eletropecas.pdf")), "dev", tipo="DEVOLUCAO",
                 refere_se_a="7741")
    emitir_danfe(destino, "NFe_12045 (1).pdf", "alpha", "12045", "1", "03/06/2026", "10/07/2026",
                 itens(3, "NFe_12045.pdf"), "NFe_12045.pdf", tipo="DUPLICADO",
                 obs="Mesma NF do arquivo NFe_12045.pdf - contar uma vez só", refere_se_a="12045")

    simples_cfg = [
        ("delta_nfse_1104.pdf", "delta", "1104", "08/06/2026", "08/07/2026", "delta_a", 4850.00),
        ("delta_nfse_1131.pdf", "delta", "1131", "29/06/2026", "29/07/2026", "delta_b", 4850.00),
        ("nfse_gama_contabil_0620.pdf", "gama", "2206", "05/06/2026", "10/07/2026", "gama", 3200.00),
        ("horizonte_nfse_558.pdf", "horizon", "558", "18/06/2026", "18/07/2026", "horiz_a", 7400.00),
        ("horizonte_nfse_566.pdf", "horizon", "566", "29/06/2026", "29/07/2026", "horiz_b", 12000.00),
        ("kappa_nf_889.pdf", "kappa", "889", "01/06/2026", "15/06/2026", "kappa", 5680.00),
    ]
    for arq, fk, nf, em, vc, dk, val in simples_cfg:
        if arq in usar:
            emitir_nfse(destino, arq, fk, nf, em, vc, DESCRICOES[dk](em), valor_servico(val, arq))

    recibo_cfg = [
        ("recibo_kappa_junho.pdf", "kappa", "R-0451", "12/06/2026", "27/06/2026", 1450.00,
         "serviços extras de limpeza pós-obra realizados no depósito da Av. Brasil"),
        ("recibo_gama_extra.pdf", "gama", "R-0088", "19/06/2026", "19/07/2026", 980.00,
         "elaboração de laudo contábil complementar para abertura de filial"),
        ("recibo_delta_projeto.pdf", "delta", "R-2210", "22/06/2026", "22/07/2026", 6300.00,
         "projeto de migração do servidor de arquivos para nuvem, fase 1 de 3"),
        ("recibo_horizonte_consultoria.pdf", "horizon", "R-0777", "25/06/2026", "10/07/2026", 2200.00,
         "consultoria avulsa de posicionamento de marca - 2 sessões"),
    ]
    for arq, fk, nf, em, vc, val, serv in recibo_cfg:
        if arq in usar:
            emitir_recibo(destino, arq, fk, nf, em, vc, valor_servico(val, arq), serv)

    boleto_cfg = [
        ("boleto_alpha_12045.pdf", "alpha", "12045", "10/07/2026", "000012045-3"),
        ("boleto_cerrado_45120.pdf", "cerrado", "45120", "02/08/2026", "000045120-9"),
        ("boleto_beta_887.pdf", "beta", "887", "20/06/2026", "000000887-1"),
        ("boleto_jaguar_5580.pdf", "jaguar", "5580", "30/06/2026", "000005580-7"),
        ("boleto_eletropecas_7741.pdf", "eletro", "7741", "09/07/2026", "000007741-4"),
    ]
    for arq, fk, nf, vc, doc in boleto_cfg:
        if arq in usar:
            emitir_boleto(destino, arq, fk, nf, vc, doc)


def gerar_extras(destino, quantos):
    """Documentos alem dos 33 do roteiro. O nome do arquivo e neutro: nao entrega a pegadinha."""
    r = random.Random(_semente("extras"))
    vendedores = ["alpha", "alpha2", "beta", "cerrado", "eletro", "fenix", "ita", "jaguar"]
    servicos = {"delta": "delta_a", "gama": "gama", "horizon": "horiz_a", "kappa": "kappa"}
    tipos, pesos = zip(("nota", 45), ("nfse", 18), ("recibo", 12), ("boleto", 15),
                       ("DUPLICADO", 4), ("DEVOLUCAO", 3), ("CANCELADA", 3))
    livres = {"boleto": [], "DUPLICADO": [], "DEVOLUCAO": []}   # notas que ainda podem originar cada um

    def dia(x):
        return x.strftime("%d/%m/%Y")

    for n in range(1, quantos + 1):
        arq, nf = f"doc_{len(ORDEM_BASE) + n:04d}.pdf", str(100000 + n)
        emissao = ANCORA - timedelta(days=r.randint(0, 60))
        em, vc = dia(emissao), dia(emissao + timedelta(days=r.choice((15, 30, 45, 60))))
        tipo = r.choices(tipos, pesos)[0]
        if tipo in livres and not livres[tipo]:
            tipo = "nota"

        if tipo in ("nota", "CANCELADA"):
            fk, qtd = r.choice(vendedores), r.randint(1, 6)
            nota = dict(arq=arq, fk=fk, nf=nf, em=em, vc=vc, its=itens(qtd, arq))
            if tipo == "nota":
                paginas = 2 if qtd > 3 and r.random() < 0.3 else 1
                emitir_danfe(destino, arq, fk, nf, "1", em, vc, nota["its"], arq, paginas=paginas,
                             obs="Nota com 2 páginas - itens continuam na pág. 2" if paginas == 2 else "")
                for fila in livres.values():
                    fila.append(dict(nota, paginas=paginas))
            else:
                quando = dia(min(emissao + timedelta(days=1), ANCORA))
                emitir_danfe(destino, arq, fk, nf, "1", em, vc, nota["its"], arq, tipo=tipo,
                             cancelada_em=quando)
        elif tipo in livres:
            o = livres[tipo].pop(r.randrange(len(livres[tipo])))
            if tipo == "boleto":
                emitir_boleto(destino, arq, o["fk"], o["nf"], o["vc"], f"{int(o['nf']):09d}-{dv_mod10(o['nf'])}")
            elif tipo == "DUPLICADO":
                emitir_danfe(destino, arq, o["fk"], o["nf"], "1", o["em"], o["vc"], o["its"], o["arq"], tipo=tipo,
                             paginas=o["paginas"], refere_se_a=o["nf"],
                             obs=f"Mesma NF do arquivo {o['arq']} - contar uma vez só")
            else:
                de = datetime.strptime(o["em"], "%d/%m/%Y").date()
                emitir_danfe(destino, arq, o["fk"], nf, "1", dia(min(de + timedelta(days=5), ANCORA)), "",
                             itens_devolvidos(o["its"]), arq, tipo=tipo, refere_se_a=o["nf"])
        else:
            fk = r.choice(sorted(servicos))
            valor = round(r.uniform(400, 15000), 2)
            descricao = DESCRICOES[servicos[fk]](em)
            if tipo == "nfse":
                emitir_nfse(destino, arq, fk, nf, em, vc, descricao, valor)
            else:
                servico = descricao[0][0].lower() + descricao[0][1:]
                emitir_recibo(destino, arq, fk, f"R-{nf}", em, vc, valor, servico)


def escanear_pdfs(destino, porcentagem=None):
    """Transforma parte dos PDFs em imagem, sem texto. None = so os scan_*.pdf do roteiro."""
    if porcentagem is None:
        escolhidos = [r for r in registros if r["arquivo"].startswith("scan_")]
    else:
        # os scan_*.pdf entram primeiro; o resto e sorteado
        fila = sorted(registros, key=lambda r: (not r["arquivo"].startswith("scan_"),
                                                random.Random(_semente("fila:" + r["arquivo"])).random()))
        quantos = max(1, round(len(registros) * porcentagem / 100)) if porcentagem else 0
        escolhidos = fila[:quantos]
    for r in escolhidos:
        escaner.escanear(os.path.join(destino, r["arquivo"]), _semente(r["arquivo"]))
        r["escaneado"] = True


def gerar_xmls(destino):
    """Grava em `destino` o XML de cada NF-e de `registros`, mais o evento de cada cancelamento.
    A duplicata nao gera arquivo: e o mesmo documento, com a mesma chave."""
    por_nome = {F[fk]["nome"]: {**F[fk], **e} for fk, e in ENDERECO.items()}
    chaves = {r["nf"]: r["chave_acesso"] for r in registros if r["tipo"] == "NF-e produto"}
    for r in registros:
        if not r["xml"] or r["tipo"] == "DUPLICADO":
            continue
        origem = chaves[r["refere_se_a"]] if r["tipo"] == "DEVOLUCAO" else ""
        nfe_xml.gravar(nfe_xml.nfe(r, por_nome[r["fornecedor"]], DEST_XML, origem), os.path.join(destino, r["xml"]))
        if r["xml_cancelamento"]:
            nfe_xml.gravar(nfe_xml.evento_cancelamento(r), os.path.join(destino, r["xml_cancelamento"]))


# ---------------------------------------------------------------- PUBLICACAO DOS ARQUIVOS
def _em_uso(caminho, tentativas=4, espera=0.3):
    """True se outro programa segura o arquivo. Insiste um pouco: o OneDrive trava por instantes."""
    for n in range(tentativas):
        try:
            os.rename(caminho, caminho)
            return False
        except OSError:
            if n < tentativas - 1:
                time.sleep(espera)
    return True


def publicar(*pastas):
    """Cada pasta e (origem, destino, manifesto): troca os arquivos gerados antes pelos novos.
    So mexe no que esta listado no manifesto, para nunca apagar arquivos do usuario. Confere todas as
    pastas antes de alterar qualquer uma. Devolve os PDFs e XMLs alheios que foram mantidos."""
    planos, alheios = [], []
    for origem, destino, manifesto in pastas:
        os.makedirs(destino, exist_ok=True)
        try:
            with open(manifesto, encoding="utf-8") as fp:
                meus = set(json.load(fp))
        except FileNotFoundError:
            # pasta padrao criada por versao anterior, que nao gravava manifesto
            meus = set(ORDEM_BASE) if os.path.abspath(destino) == OUT else set()
        novos = set(os.listdir(origem))
        existentes = {a for a in os.listdir(destino) if a.lower().endswith((".pdf", ".xml"))}
        conflito = sorted(novos & existentes - meus)
        if conflito:
            raise SystemExit("[ERRO] Estes arquivos ja existem e nao foram criados por este gerador. Use outra "
                             "pasta em --saida (nada foi alterado):\n  " + "\n  ".join(conflito[:10]))
        travados = [a for a in sorted(existentes & meus) if _em_uso(os.path.join(destino, a))]
        if travados:
            raise SystemExit("[ERRO] Feche estes arquivos e rode de novo (nada foi alterado):\n  "
                             + "\n  ".join(travados))
        planos.append((origem, destino, manifesto, meus, novos, existentes))
        alheios += sorted(existentes - meus)

    def gravar_manifesto(caminho, nomes):
        with open(caminho, "w", encoding="utf-8") as fp:
            json.dump(sorted(nomes), fp, ensure_ascii=False)

    for origem, destino, manifesto, meus, novos, existentes in planos:
        gravar_manifesto(manifesto, meus | novos)   # se parar no meio, a proxima execucao reconhece os arquivos
        for a in novos:
            shutil.copyfile(os.path.join(origem, a), os.path.join(destino, a))
        for a in existentes & meus - novos:
            os.remove(os.path.join(destino, a))
        gravar_manifesto(manifesto, novos)
    return alheios


# ---------------------------------------------------------------- CONCILIACAO (resumo, gabarito e dashboard)
def _status(dias):
    if dias < 0:
        return "atrasado"
    if dias <= 7:
        return "semana"
    return "futuro"


def notas_pendentes():
    out = []
    for r in registros:
        if r["tipo"] in PAGAVEIS and r["vencimento"]:
            venc = datetime.strptime(r["vencimento"], "%d/%m/%Y").date()
            dias = (venc - DATA_REFERENCIA).days
            out.append({**r, "venc_data": venc, "dias": dias, "status": _status(dias)})
    return sorted(out, key=lambda x: x["venc_data"])


def liquido_por_fornecedor():
    """Agrupa por CNPJ: o mesmo fornecedor aparece com razao social abreviada em algumas notas."""
    por_cnpj = {}
    for r in registros:
        if r["soma_no_total"]:
            g = por_cnpj.setdefault(r["cnpj"], {"cnpj": r["cnpj"], "fornecedor": r["fornecedor"], "valor": 0})
            g["valor"] = round(g["valor"] + r["valor_no_total"], 2)
    return sorted(por_cnpj.values(), key=lambda g: -abs(g["valor"]))


def calcular_resumo():
    pend = notas_pendentes()

    def grupo(st):
        b = [p["valor"] for p in pend if p["status"] == st]
        return {"quantidade": len(b), "valor": round(sum(b), 2)}

    return {
        "data_referencia": DATA_REFERENCIA.strftime("%d/%m/%Y"),
        "semana_de": DATA_GRAVACAO.strftime("%d/%m/%Y"),
        "seed": SEED,
        "documentos": len(registros),
        "escaneados": sum(r["escaneado"] for r in registros),
        "documentos_no_total": sum(r["soma_no_total"] for r in registros),
        "total_liquido": round(sum(r["valor_no_total"] for r in registros), 2),
        "soma_ingenua": round(sum(r["valor_documento"] for r in registros), 2),
        "vencidas": grupo("atrasado"),
        "vencem_em_7_dias": grupo("semana"),
        "a_vencer": grupo("futuro"),
        "por_fornecedor": liquido_por_fornecedor(),
    }


def gravar_gabarito(pasta=BASE):
    for nome, dados in (("registros.json", registros), ("registros_resumo.json", calcular_resumo())):
        with open(os.path.join(pasta, nome), "w", encoding="utf-8") as fp:
            json.dump(dados, fp, ensure_ascii=False, indent=1)


def resumo(pasta=OUT):
    r = calcular_resumo()
    print()
    print("=" * 68)
    print(f"  Pronto: {r['documentos']} notas fiscais criadas em")
    print(f"  {pasta}")
    print(f"  Datadas para a semana de {r['semana_de']}. Posicao em {r['data_referencia']}.")
    if r["escaneados"]:
        print(f"  {r['escaneados']} sao escaneados (imagem, sem texto): so da para ler com OCR.")
    print("=" * 68)
    print()
    for rotulo, g in (("Vencem nos proximos 7 dias ....", r["vencem_em_7_dias"]),
                      ("Ja vencidas ...................", r["vencidas"])):
        print(f"  {rotulo} {g['quantidade']} contas   R$ {brl(g['valor'])}")
    print(f"  Total liquido a pagar ......... R$ {brl(r['total_liquido'])}")
    print()


# ---------------------------------------------------------------- DASHBOARD (contas a pagar)
# os tipos em `registros` sao codigos, sem acento; aqui e so o texto exibido
TIPO_LABEL = {"DEVOLUCAO": "DEVOLUÇÃO"}
STATUS_LABEL = {"atrasado": "Atrasado", "semana": "Vence em 7 dias", "futuro": "A vencer"}


def _esc(s):
    return html_lib.escape(str(s))


def _nome_forn(nome):
    # .title() acerta "Ltda"/"Eireli"/"S.A.", mas derruba a sigla "ME" para "Me"
    # (le como pronome). Mantem essa sigla em maiusculas.
    palavras = ["ME" if w == "Me" else w for w in nome.title().split()]
    return " ".join(palavras)


def gerar_dashboard(caminho=os.path.join(BASE, "dashboard.html")):
    pendentes = notas_pendentes()
    creditos = [r for r in registros if r["tipo"] in CREDITO]
    excluidos = [r for r in registros if r["tipo"] in EXCLUIDOS]
    total_liquido = calcular_resumo()["total_liquido"]

    buckets = {k: [p for p in pendentes if p["status"] == k] for k in ("atrasado", "semana", "futuro")}
    max_bucket_valor = max((sum(p["valor"] for p in b) for b in buckets.values()), default=1) or 1

    ranking = [(g["fornecedor"], g["valor"]) for g in liquido_por_fornecedor()]
    max_forn = max((abs(v) for _, v in ranking), default=1) or 1

    # --- fragmentos HTML ---------------------------------------------------
    def bucket_linha(chave):
        b = buckets[chave]
        valor = sum(p["valor"] for p in b)
        pct = max(3, round(valor / max_bucket_valor * 100)) if valor else 0
        return f'''
        <div class="meter-linha">
          <div class="meter-cabecalho">
            <span class="dot" style="background:var(--st-{chave})"></span>
            <span class="meter-label">{STATUS_LABEL[chave]}</span>
            <span class="meter-valor">{len(b)} conta{"s" if len(b) != 1 else ""} &middot; R$ {brl(valor)}</span>
          </div>
          <div class="meter-trilho"><div class="meter-fill" style="width:{pct}%;background:var(--st-{chave})"></div></div>
        </div>'''

    def forn_linha(nome, valor):
        pct = max(3, round(abs(valor) / max_forn * 50))
        lado = "direita" if valor >= 0 else "esquerda"
        cor = "var(--series-pos)" if valor >= 0 else "var(--series-neg)"
        return f'''
        <div class="forn-linha">
          <span class="forn-nome">{_esc(_nome_forn(nome))}</span>
          <div class="forn-trilho">
            <div class="forn-fill forn-{lado}" style="width:{pct}%;background:{cor}"></div>
          </div>
          <span class="forn-valor" style="color:{cor}">R$ {brl(valor)}</span>
        </div>'''

    def tabela_linha(p):
        return f'''
        <tr>
          <td>{_esc(_nome_forn(p["fornecedor"]))}</td>
          <td class="mono">{_esc(p["nf"])}</td>
          <td class="mono">{p["venc_data"].strftime("%d/%m/%Y")}</td>
          <td><span class="badge" style="--bc:var(--st-{p["status"]})"><span class="dot"></span>{STATUS_LABEL[p["status"]]}</span></td>
          <td class="valor mono">R$ {brl(p["valor"])}</td>
        </tr>'''

    def auditoria_item(r):
        sinal = "+" if r["valor"] > 0 else ("-" if r["valor"] < 0 else "")
        return f'''
        <li class="aud-item">
          <div class="aud-topo">
            <strong>{_esc(TIPO_LABEL.get(r["tipo"], r["tipo"]))}</strong>
            <span class="aud-forn">{_esc(_nome_forn(r["fornecedor"]))} &middot; NF {_esc(r["nf"])}</span>
            <span class="aud-valor">{sinal} R$ {brl(abs(r["valor"]))}</span>
          </div>
          <div class="aud-obs">{_esc(r["obs"])}</div>
        </li>'''

    kpi_total = brl(total_liquido)
    kpi_semana_qtd = len(buckets["semana"])
    kpi_semana_val = brl(sum(p["valor"] for p in buckets["semana"]))
    kpi_atraso_qtd = len(buckets["atrasado"])
    kpi_atraso_val = brl(sum(p["valor"] for p in buckets["atrasado"]))

    linhas_bucket = "".join(bucket_linha(k) for k in ("atrasado", "semana", "futuro"))
    linhas_forn = "".join(forn_linha(n, v) for n, v in ranking)
    linhas_tabela = "".join(tabela_linha(p) for p in pendentes)
    itens_auditoria = "".join(auditoria_item(r) for r in excluidos + creditos)

    html_doc = f'''<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Contas a Pagar - Notas Fiscais Fictícias</title>
<style>
  :root {{
    color-scheme: light;
    --surface-1: #fcfcfb;
    --page: #f9f9f7;
    --ink-1: #0b0b0b;
    --ink-2: #52514e;
    --ink-3: #898781;
    --grid: #e1e0d9;
    --border: rgba(11,11,11,0.10);
    --series-pos: #2a78d6;
    --series-neg: #d03b3b;
    --st-atrasado: #d03b3b;
    --st-semana: #fab219;
    --st-futuro: #0ca30c;
  }}
  @media (prefers-color-scheme: dark) {{
    :root:not([data-theme="light"]) {{
      color-scheme: dark;
      --surface-1: #1a1a19;
      --page: #0d0d0d;
      --ink-1: #ffffff;
      --ink-2: #c3c2b7;
      --ink-3: #898781;
      --grid: #2c2c2a;
      --border: rgba(255,255,255,0.10);
      --series-pos: #3987e5;
      --series-neg: #e66767;
      --st-atrasado: #e66767;
      --st-semana: #fab219;
      --st-futuro: #0ca30c;
    }}
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    background: var(--page);
    font-family: system-ui, -apple-system, "Segoe UI", sans-serif;
    color: var(--ink-1);
  }}
  .wrap {{ max-width: 980px; margin: 0 auto; padding: 28px 16px 60px; }}
  header {{ margin-bottom: 22px; }}
  header h1 {{ font-size: 22px; margin: 0 0 4px; }}
  header p {{ margin: 0; color: var(--ink-2); font-size: 13.5px; }}
  .card {{
    background: var(--surface-1);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 18px 20px;
    margin-bottom: 16px;
  }}
  .card h2 {{ font-size: 14px; margin: 0 0 14px; color: var(--ink-2); text-transform: uppercase; letter-spacing: .04em; }}
  .kpis {{ display: flex; gap: 14px; flex-wrap: wrap; margin-bottom: 16px; }}
  .kpi {{
    flex: 1 1 200px;
    background: var(--surface-1);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 16px 18px;
  }}
  .kpi .label {{ font-size: 12.5px; color: var(--ink-2); margin-bottom: 6px; }}
  .kpi .value {{ font-size: 26px; font-weight: 600; }}
  .kpi .sub {{ font-size: 12px; color: var(--ink-2); margin-top: 4px; }}
  .kpi.alerta .value {{ color: var(--st-atrasado); }}
  .meter-linha {{ margin-bottom: 14px; }}
  .meter-linha:last-child {{ margin-bottom: 0; }}
  .meter-cabecalho {{ display: flex; align-items: center; gap: 8px; margin-bottom: 6px; font-size: 13.5px; }}
  .meter-label {{ font-weight: 600; }}
  .meter-valor {{ margin-left: auto; color: var(--ink-2); font-size: 13px; }}
  .meter-trilho, .forn-trilho {{ background: var(--grid); border-radius: 4px; height: 10px; overflow: hidden; }}
  .meter-fill {{ height: 100%; border-radius: 4px; }}
  .dot {{ width: 9px; height: 9px; border-radius: 50%; display: inline-block; flex: none; }}
  .forn-linha {{ display: grid; grid-template-columns: minmax(120px, 220px) 1fr 110px; align-items: center; gap: 10px; margin-bottom: 8px; font-size: 13px; }}
  .forn-nome {{ color: var(--ink-1); }}
  .forn-trilho {{ position: relative; height: 8px; }}
  .forn-fill {{ position: absolute; top: 0; height: 100%; border-radius: 4px; }}
  .forn-direita {{ left: 50%; }}
  .forn-esquerda {{ right: 50%; }}
  .forn-trilho::before {{ content: ""; position: absolute; left: 50%; top: -2px; bottom: -2px; width: 1px; background: var(--border); }}
  .forn-valor {{ text-align: right; font-variant-numeric: tabular-nums; }}
  .table-scroll {{ overflow-x: auto; }}
  .sr-only {{ position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px; overflow: hidden; clip: rect(0,0,0,0); white-space: nowrap; border: 0; }}
  table {{ width: 100%; min-width: 560px; border-collapse: collapse; font-size: 13.5px; }}
  th {{ text-align: left; font-size: 11.5px; text-transform: uppercase; letter-spacing: .04em; color: var(--ink-3); padding: 8px 10px; border-bottom: 1px solid var(--grid); white-space: nowrap; }}
  td {{ padding: 9px 10px; border-bottom: 1px solid var(--grid); }}
  tr:last-child td {{ border-bottom: none; }}
  .mono {{ font-variant-numeric: tabular-nums; white-space: nowrap; }}
  .valor {{ text-align: right; font-weight: 600; }}
  .badge {{
    --bc: var(--ink-3);
    display: inline-flex; align-items: center; gap: 6px;
    font-size: 12px; color: var(--ink-1); white-space: nowrap;
  }}
  .badge .dot {{ background: var(--bc); }}
  .aud-list {{ list-style: none; margin: 0; padding: 0; }}
  .aud-item {{ padding: 12px 0; border-bottom: 1px solid var(--grid); }}
  .aud-item:last-child {{ border-bottom: none; }}
  .aud-topo {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: baseline; font-size: 13.5px; }}
  .aud-forn {{ color: var(--ink-2); }}
  .aud-valor {{ margin-left: auto; font-variant-numeric: tabular-nums; font-weight: 600; }}
  .aud-obs {{ color: var(--ink-2); font-size: 12.5px; margin-top: 3px; }}
  footer {{ text-align: center; color: var(--ink-2); font-size: 12px; margin-top: 24px; }}
  @media (max-width: 560px) {{
    .forn-linha {{ grid-template-columns: 100px 1fr 90px; }}
  }}
</style>
</head>
<body>
<div class="viz-root">
  <div class="wrap">
    <header>
      <h1>Contas a pagar</h1>
      <p>Posição em {DATA_REFERENCIA.strftime("%d/%m/%Y")} &middot; semana de {DATA_GRAVACAO.strftime("%d/%m/%Y")} &middot; {len(registros)} documentos processados &middot; gerado em {datetime.now().strftime("%d/%m/%Y %H:%M")}</p>
    </header>

    <main>
    <div class="kpis">
      <div class="kpi">
        <div class="label">Total líquido a pagar</div>
        <div class="value">R$ {kpi_total}</div>
        <div class="sub">já descontando cancelamentos, devoluções e duplicatas</div>
      </div>
      <div class="kpi alerta">
        <div class="label">Já vencido</div>
        <div class="value">R$ {kpi_atraso_val}</div>
        <div class="sub">{kpi_atraso_qtd} conta{"s" if kpi_atraso_qtd != 1 else ""}</div>
      </div>
      <div class="kpi">
        <div class="label">Vence nos próximos 7 dias</div>
        <div class="value">R$ {kpi_semana_val}</div>
        <div class="sub">{kpi_semana_qtd} conta{"s" if kpi_semana_qtd != 1 else ""}</div>
      </div>
      <div class="kpi">
        <div class="label">Documentos excluídos do total</div>
        <div class="value">{len(excluidos)}</div>
        <div class="sub">cancelada, duplicata e boleto já contabilizado</div>
      </div>
    </div>

    <div class="card">
      <h2>Vencimentos por situação</h2>
      {linhas_bucket}
    </div>

    <div class="card">
      <h2>Valor líquido por fornecedor</h2>
      {linhas_forn}
    </div>

    <div class="card">
      <h2>Notas pendentes ({len(pendentes)})</h2>
      <div class="table-scroll">
      <table>
        <caption class="sr-only">Notas fiscais pendentes de pagamento, ordenadas por vencimento</caption>
        <thead><tr><th scope="col">Fornecedor</th><th scope="col">NF</th><th scope="col">Vencimento</th><th scope="col">Situação</th><th scope="col" style="text-align:right">Valor</th></tr></thead>
        <tbody>{linhas_tabela}</tbody>
      </table>
      </div>
    </div>

    <div class="card">
      <h2>Auditoria automática ({len(excluidos) + len(creditos)} itens fora da soma direta)</h2>
      <ul class="aud-list">{itens_auditoria}</ul>
    </div>
    </main>

    <footer>Dados fictícios gerados para fins de treinamento - sem valor fiscal.</footer>
  </div>
</div>
</body>
</html>'''

    with open(caminho, "w", encoding="utf-8") as fp:
        fp.write(html_doc)
    return caminho


# ---------------------------------------------------------------- LINHA DE COMANDO
def _arg_data(s):
    for formato in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            x = datetime.strptime(s, formato).date()
        except ValueError:
            continue
        if 2010 <= x.year <= 2099:
            return x
        raise argparse.ArgumentTypeError("use um ano entre 2010 e 2099")
    raise argparse.ArgumentTypeError(f"data invalida: {s!r} (use dd/mm/aaaa ou aaaa-mm-dd)")


def _arg_quantidade(s):
    if not s.isdecimal() or not QTD_MINIMA <= int(s) <= QTD_MAXIMA:
        raise argparse.ArgumentTypeError(f"use um numero inteiro de {QTD_MINIMA} a {QTD_MAXIMA}")
    return int(s)


def _arg_porcentagem(s):
    if not s.isdecimal() or int(s) > 100:
        raise argparse.ArgumentTypeError("use um numero inteiro de 0 a 100")
    return int(s)


def _arg_saida(s):
    if not s.strip() or (os.path.exists(s) and not os.path.isdir(s)):
        raise argparse.ArgumentTypeError(f"nao e uma pasta: {s!r}")
    return os.path.abspath(s)


def ler_argumentos(argv=None):
    p = argparse.ArgumentParser(description="Gera notas fiscais ficticias em PDF para teste.", allow_abbrev=False)
    p.add_argument("--data", type=_arg_data, metavar="DD/MM/AAAA",
                   help="dia a simular como hoje: define a semana dos documentos e o que esta vencido")
    p.add_argument("--seed", type=int, metavar="N",
                   help="numero que muda itens e valores; o mesmo numero repete a mesma massa")
    p.add_argument("--quantidade", type=_arg_quantidade, default=len(ORDEM_BASE), metavar="N",
                   help=f"total de documentos, de {QTD_MINIMA} a {QTD_MAXIMA} (padrao: {len(ORDEM_BASE)})")
    p.add_argument("--escaneados", type=_arg_porcentagem, metavar="PCT",
                   help="porcentagem de PDFs em imagem, sem texto, para testar OCR (padrao: so os scan_*.pdf)")
    p.add_argument("--saida", type=_arg_saida, default=BASE, metavar="PASTA",
                   help="pasta que recebe PDFs, XMLs, dashboard e gabarito (padrao: a do script)")
    p.add_argument("--gabarito", action="store_true",
                   help="grava tambem registros.json e registros_resumo.json")
    return p.parse_args(argv)


def main(argv=None):
    global SEED
    a = ler_argumentos(argv)
    definir_data(a.data or date.today())
    SEED = a.seed
    pasta_pdfs = os.path.join(a.saida, "notas-fiscais")
    # Gera em pasta temporaria: se algo falhar, os arquivos anteriores continuam intactos.
    with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as tmp_xml:
        gerar_tudo(tmp, a.quantidade)
        escanear_pdfs(tmp, a.escaneados)
        gerar_xmls(tmp_xml)
        alheios = publicar((tmp, pasta_pdfs, os.path.join(a.saida, ".gerados.json")),
                           (tmp_xml, os.path.join(a.saida, PASTA_XML), os.path.join(a.saida, ".gerados-xml.json")))
    if a.gabarito:
        gravar_gabarito(a.saida)
        print("registros.json e registros_resumo.json gravados (gabarito).")
    resumo(pasta_pdfs)
    print(f"  XMLs das NF-e em {os.path.join(a.saida, PASTA_XML)}")
    print(f"  Dashboard gerado em {gerar_dashboard(os.path.join(a.saida, 'dashboard.html'))}")
    if alheios:
        print(f"  [AVISO] {len(alheios)} arquivo(s) que nao sao deste gerador foram mantidos: "
              + ", ".join(alheios[:5]))
    print()


if __name__ == "__main__":
    main()
