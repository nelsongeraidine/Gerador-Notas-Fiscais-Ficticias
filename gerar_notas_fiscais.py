# -*- coding: utf-8 -*-
"""
GERAR NOTAS FISCAIS FICTICIAS — versao profissional
Aula "Como automatizar tarefas com o Claude"

Mesma logica de dados e mesmas pegadinhas do preparar_exercicio.py original,
com layout de PDF redesenhado: paleta de cor, logotipo simulado, tabelas com
zebra striping, codigo de barras real (Code128) no boleto e selo de
"documento ficticio" em rodape.

Uso:
    python gerar_notas_fiscais.py
ou, no Windows, duplo clique em "Gerar Notas Fiscais.bat".
"""
import os, sys, random, json, html as html_lib
from datetime import date, timedelta, datetime

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.pdfgen import canvas
from reportlab.graphics.barcode import code128

# ---------------------------------------------------------------- ANCORAGEM DE DATA
ANCORA = date(2026, 6, 27)
HOJE = date.today()
SEGUNDA_DESTA_SEMANA = HOJE - timedelta(days=HOJE.weekday())
DATA_GRAVACAO = SEGUNDA_DESTA_SEMANA   # troque por date(aaaa, m, d) para fixar
SHIFT = (DATA_GRAVACAO - ANCORA).days

random.seed(42)
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "notas-fiscais")
os.makedirs(OUT, exist_ok=True)
W, H = A4

DEST = ("HASHTAG ELETRO COMERCIO DE ELETRONICOS LTDA", "18.472.905/0001-63",
        "Av. Rio Branco, 156 - Sala 1204 - Centro - Rio de Janeiro/RJ - CEP 20040-901")

MES = ["janeiro", "fevereiro", "marco", "abril", "maio", "junho",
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
                         "Documento ficticio gerado para fins de treinamento — sem valor fiscal")
    c.drawRightString(W - 15 * mm, 10 * mm, f"pag. {pagina}")
    c.restoreState()


def faixa_topo(c, y, altura=6 * mm):
    c.saveState()
    c.setFillColor(NAVY)
    c.rect(0, y, W, altura, stroke=0, fill=1)
    c.restoreState()


# ---------------------------------------------------------------- LAYOUT 1: DANFE
def danfe(path, forn, nf, serie, emissao, itens, total, chave, obs=None,
          pagina2=False, cancelada=False):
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
    c.drawString(37 * mm, y - 7 * mm, "Documento Auxiliar da Nota Fiscal Eletronica")

    c.setFillColor(NAVY)
    c.setFont("Helvetica-Bold", 10)
    c.drawRightString(W - 20 * mm, y - 1 * mm, f"N. {nf}  -  SERIE {serie}")
    c.setFont("Helvetica", 7)
    c.setFillColor(GRAY_TXT)
    c.drawRightString(W - 20 * mm, y - 6 * mm, "1 - SAIDA")

    y -= 15 * mm
    c.setStrokeColor(GRAY_LINE)
    c.setLineWidth(0.6)
    c.line(15 * mm, y, W - 15 * mm, y)

    c.setFont("Helvetica", 6.5)
    c.setFillColor(GRAY_TXT)
    c.drawString(20 * mm, y - 4 * mm, "CHAVE DE ACESSO")
    c.setFont("Courier-Bold", 8)
    c.setFillColor(colors.black)
    c.drawString(20 * mm, y - 8.5 * mm, chave)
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
    c.drawRightString(W - 20 * mm, y - 10 * mm, f"DATA DE EMISSAO: {emissao}")
    y -= 24 * mm
    c.setStrokeColor(GRAY_LINE)
    c.line(15 * mm, y, W - 15 * mm, y)

    bloco("DESTINATARIO / REMETENTE", y)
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

    bloco("DADOS DOS PRODUTOS / SERVICOS", y)
    y -= 12 * mm
    cols = [20 * mm, 38 * mm, 110 * mm, 128 * mm, 150 * mm, 175 * mm]
    c.setFillColor(NAVY)
    c.rect(15 * mm, y - 1 * mm, W - 30 * mm, 5.5 * mm, stroke=0, fill=1)
    c.setFont("Helvetica-Bold", 6.5)
    c.setFillColor(colors.white)
    for lbl, x in zip(["CODIGO", "DESCRICAO", "QTD", "UNIT", "TOTAL"], cols):
        c.drawString(x, y + 0.8 * mm, lbl)
    y -= 6.5 * mm

    c.setFont("Helvetica", 7)
    for i, it in enumerate(itens):
        if i % 2 == 1:
            c.setFillColor(ROW_ALT)
            c.rect(15 * mm, y - 1.3 * mm, W - 30 * mm, 5 * mm, stroke=0, fill=1)
        c.setFillColor(colors.black)
        c.drawString(cols[0], y, it["cod"])
        c.drawString(cols[1], y, it["desc"][:52])
        c.drawRightString(cols[3] - 3 * mm, y, str(it["qtd"]))
        c.drawRightString(cols[4] + 8 * mm, y, brl(it["unit"]))
        c.drawRightString(W - 20 * mm, y, brl(it["qtd"] * it["unit"]))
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
        c.drawString(20 * mm, y - 18 * mm, "INFORMACOES COMPLEMENTARES:")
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
        c.drawString(20 * mm, H - 22 * mm, "DANFE - CONTINUACAO")
        c.setFont("Helvetica", 8)
        c.setFillColor(GRAY_TXT)
        c.drawString(20 * mm, H - 29 * mm, f"Nota Fiscal n. {nf} - {forn['nome']}")
        c.setFillColor(colors.black)
        c.drawString(20 * mm, H - 37 * mm, "Continuacao dos itens:")
        yy = H - 45 * mm
        c.setFont("Helvetica", 7.5)
        for it in itens[-2:]:
            c.drawString(20 * mm, yy, f"{it['cod']}  {it['desc']}  {it['qtd']} x {brl(it['unit'])}")
            yy -= 5 * mm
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
    c.drawString(20 * mm, y, f"NOTA FISCAL DE SERVICO No {nf}")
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
    c.drawString(20 * mm, y + 0.7 * mm, "DISCRIMINACAO DOS SERVICOS")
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
    c.drawCentredString(W / 2, y, "RECIBO DE PRESTACAO DE SERVICOS")
    c.setFont("Times-Roman", 10)
    c.setFillColor(GRAY_TXT)
    c.drawCentredString(W / 2, y - 7 * mm, f"Documento no {nf}")
    y -= 22 * mm

    c.setFillColor(colors.HexColor("#EAF1FF"))
    c.roundRect(18 * mm, y - 12 * mm, 80 * mm, 16 * mm, 2 * mm, stroke=0, fill=1)
    c.setFont("Times-Bold", 20)
    c.setFillColor(NAVY)
    c.drawString(22 * mm, y - 5 * mm, f"R$ {brl(total)}")
    y -= 22 * mm

    c.setFont("Times-Roman", 11)
    c.setFillColor(colors.black)
    txt = (f"Recebi(emos) de {DEST[0]}, inscrita no CNPJ sob o no {DEST[1]}, "
           f"a importancia acima referente a {servico}.")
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
def boleto(path, forn, nf, venc, total, docnum):
    c = canvas.Canvas(path, pagesize=A4)
    faixa_topo(c, H - 8 * mm)

    y = H - 20 * mm
    logotipo(c, 15 * mm, y - 9 * mm, forn["nome"], tamanho=11 * mm)
    c.setFont("Helvetica-Bold", 11)
    c.setFillColor(NAVY)
    c.drawString(29 * mm, y - 3 * mm, "BANCO COOPERATIVO 756")
    c.setFont("Helvetica", 6.5)
    c.setFillColor(GRAY_TXT)
    c.drawString(29 * mm, y - 8 * mm, "Ficha de Compensacao")

    linha_digitavel = ("75691.11104 00001.234567 89012.345678 1 98760000"
                        f"{int(total * 100):08d}")
    c.setFont("Helvetica-Bold", 9)
    c.setFillColor(colors.black)
    c.drawRightString(W - 15 * mm, y - 5 * mm, linha_digitavel)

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

    campo("Beneficiario", f"{forn['nome']}  -  CNPJ {forn['cnpj']}", 15 * mm, y)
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

    campo("Numero do documento", docnum, 15 * mm, y)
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
    c.drawString(15 * mm, y, "Instrucoes")
    c.setFont("Helvetica", 8)
    c.setFillColor(colors.black)
    c.drawString(15 * mm, y - 5 * mm, f"Referente a Nota Fiscal {nf}.")
    c.drawString(15 * mm, y - 9.5 * mm, "Apos o vencimento, cobrar multa de 2% e juros de 1% ao mes.")

    c.setStrokeColor(GRAY_LINE)
    c.line(15 * mm, 33 * mm, W - 15 * mm, 33 * mm)
    c.setFont("Helvetica", 7)
    c.setFillColor(GRAY_TXT)
    c.drawString(15 * mm, 28 * mm, "Autenticacao mecanica")

    barcode_valor = f"{int(total * 100):010d}{docnum.replace('-', '').zfill(9)}"[:34]
    bc = code128.Code128(barcode_valor, barHeight=13 * mm, barWidth=0.42)
    bc.drawOn(c, 15 * mm, 14 * mm)

    rodape_disclaimer(c, 1)
    c.save()


# ---------------------------------------------------------------- DADOS (fornecedores, itens, roteiro)
F = {
 "alpha":   {"nome": "ALPHA DISTRIBUIDORA DE COMPONENTES LTDA", "cnpj": "04.331.208/0001-45",
             "ie": "86.412.339", "end": "Rod. Presidente Dutra, km 163 - Guarulhos/SP - CEP 07034-000"},
 "alpha2":  {"nome": "ALPHA DISTRIB. COMPONENTES LTDA - ME", "cnpj": "04.331.208/0001-45",
             "ie": "86.412.339", "end": "Rod. Pres. Dutra, km 163 - Guarulhos/SP"},
 "beta":    {"nome": "BETA LOGISTICA E TRANSPORTES S.A.", "cnpj": "27.905.114/0001-02",
             "ie": "77.201.884", "end": "Av. Brasil, 22400 - Iraja - Rio de Janeiro/RJ - CEP 21530-001"},
 "cerrado": {"nome": "CERRADO EMBALAGENS INDUSTRIA LTDA", "cnpj": "12.660.473/0001-88",
             "ie": "55.309.117", "end": "Distrito Industrial, Quadra 7 - Anapolis/GO - CEP 75132-020"},
 "delta":   {"nome": "DELTA SOLUCOES EM TI LTDA", "cnpj": "31.208.665/0001-19",
             "ie": "ISENTO", "end": "Rua da Assembleia, 10 - Sala 3301 - Rio de Janeiro/RJ"},
 "eletro":  {"nome": "ELETROPECAS SUL COMERCIO LTDA", "cnpj": "09.774.520/0001-31",
             "ie": "243/0091772", "end": "Av. Ipiranga, 6681 - Porto Alegre/RS - CEP 90619-900"},
 "fenix":   {"nome": "FENIX MATERIAIS ELETRICOS EIRELI", "cnpj": "22.117.903/0001-70",
             "ie": "33.918.220", "end": "Rua Silva Jardim, 405 - Belo Horizonte/MG"},
 "gama":    {"nome": "GAMA SERVICOS CONTABEIS LTDA", "cnpj": "17.442.089/0001-06",
             "ie": "ISENTO", "end": "Rua Voluntarios da Patria, 190 - Botafogo - Rio de Janeiro/RJ"},
 "horizon": {"nome": "HORIZONTE MARKETING DIGITAL ME", "cnpj": "38.550.712/0001-94",
             "ie": "ISENTO", "end": "Rua Visconde de Piraja, 550 - Ipanema - Rio de Janeiro/RJ"},
 "ita":     {"nome": "ITAOCA IMPORTACAO E EXPORTACAO LTDA", "cnpj": "05.983.226/0001-57",
             "ie": "41.775.083", "end": "Av. Portuaria, 1200 - Itajai/SC - CEP 88301-600"},
 "jaguar":  {"nome": "JAGUAR FERRAMENTAS INDUSTRIAIS LTDA", "cnpj": "29.006.441/0001-28",
             "ie": "90.334.507", "end": "Rua Joinville, 88 - Blumenau/SC"},
 "kappa":   {"nome": "KAPPA LIMPEZA E CONSERVACAO LTDA", "cnpj": "14.877.360/0001-49",
             "ie": "ISENTO", "end": "Rua Sao Clemente, 300 - Botafogo - Rio de Janeiro/RJ"},
}

PROD = [("CB-4410", "Cabo flexivel 2,5mm 750V rolo 100m"), ("CN-8802", "Conector RJ45 cat6 blindado cx 100un"),
        ("FT-1190", "Fita isolante 19mm x 20m"), ("DJ-3320", "Disjuntor bipolar 40A curva C"),
        ("TR-7715", "Transformador 500VA bivolt"), ("LM-2204", "Luminaria LED 36W 4000K"),
        ("PL-0093", "Placa de montagem 300x400mm"), ("RS-5561", "Resistor precisao 1% kit 500un"),
        ("EM-3341", "Caixa papelao ondulado 40x30x25"), ("EM-7782", "Plastico bolha bobina 1,2m x 100m"),
        ("FR-2210", "Frete rodoviario carga fracionada"), ("PC-9931", "Fonte chaveada 12V 10A"),
        ("SN-1123", "Sensor de presenca infravermelho"), ("TM-4402", "Terminal tubular ilhos kit 1000un")]

registros = []


def add(arquivo, forn, cnpj, nf, emissao, venc, valor, tipo, obs=""):
    registros.append(dict(arquivo=arquivo, fornecedor=forn, cnpj=cnpj, nf=nf,
                           emissao=emissao, vencimento=venc, valor=valor, tipo=tipo, obs=obs))


def itens(n, seed):
    r = random.Random(seed)
    out = []
    for cod, desc in r.sample(PROD, n):
        out.append({"cod": cod, "desc": desc, "qtd": r.randint(1, 40), "unit": round(r.uniform(12, 890), 2)})
    return out


def tot(its):
    return round(sum(i["qtd"] * i["unit"] for i in its), 2)


def chave(seed):
    r = random.Random(seed)
    return " ".join("".join(str(r.randint(0, 9)) for _ in range(4)) for _ in range(11))


def gerar_tudo():
    for a in os.listdir(OUT):
        os.remove(os.path.join(OUT, a))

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
        fo = dict(F[fk]); fo["venc"] = f(vc)
        its = itens(n, arq); t = tot(its)
        danfe(os.path.join(OUT, arq), fo, nf, serie, f(em), its, t, chave(arq))
        add(arq, F[fk]["nome"], F[fk]["cnpj"], nf, f(em), f(vc), t, "NF-e produto")

    fo = dict(F["ita"]); fo["venc"] = f("28/07/2026")
    its = itens(6, "ita2p"); t = tot(its)
    danfe(os.path.join(OUT, "NFe_34122_itaoca.pdf"), fo, "34122", "1", f("28/06/2026"), its, t, chave("ita2p"),
          obs="Mercadoria importada. DI 26/0455102-8.", pagina2=True)
    add("NFe_34122_itaoca.pdf", F["ita"]["nome"], F["ita"]["cnpj"], "34122", f("28/06/2026"), f("28/07/2026"), t,
        "NF-e produto", "Nota com 2 paginas - itens continuam na pag. 2")

    fo = dict(F["fenix"]); fo["venc"] = f("05/07/2026")
    its = itens(3, "canc"); t = tot(its)
    danfe(os.path.join(OUT, "fenix-2251-CANCELADA.pdf"), fo, "2251", "1", f("10/06/2026"), its, t, chave("canc"),
          obs=f"NOTA FISCAL CANCELADA EM {f('11/06/2026')} - EVENTO 110111 HOMOLOGADO.", cancelada=True)
    add("fenix-2251-CANCELADA.pdf", F["fenix"]["nome"], F["fenix"]["cnpj"], "2251", f("10/06/2026"), "", 0.0,
        "CANCELADA", "Deve ficar FORA do total a pagar")

    fo = dict(F["eletro"]); fo["venc"] = ""
    its = itens(2, "dev"); t = tot(its)
    danfe(os.path.join(OUT, "NFe_7755_devolucao.pdf"), fo, "7755", "4", f("14/06/2026"), its, t, chave("dev"),
          obs="NF de DEVOLUCAO de mercadoria ref. NF 7741. CFOP 1202.")
    add("NFe_7755_devolucao.pdf", F["eletro"]["nome"], F["eletro"]["cnpj"], "7755", f("14/06/2026"), "", -t,
        "DEVOLUCAO", "Entra como credito (valor negativo)")

    fo = dict(F["alpha"]); fo["venc"] = f("10/07/2026")
    its = itens(3, "NFe_12045.pdf"); t = tot(its)
    danfe(os.path.join(OUT, "NFe_12045 (1).pdf"), fo, "12045", "1", f("03/06/2026"), its, t, chave("NFe_12045.pdf"))
    add("NFe_12045 (1).pdf", F["alpha"]["nome"], F["alpha"]["cnpj"], "12045", f("03/06/2026"), f("10/07/2026"), t,
        "DUPLICADO", "Mesma NF do arquivo NFe_12045.pdf - contar uma vez so")

    simples_cfg = [
        ("delta_nfse_1104.pdf", "delta", "1104", "08/06/2026", "08/07/2026", "delta_a", 4850.00),
        ("delta_nfse_1131.pdf", "delta", "1131", "30/06/2026", "30/07/2026", "delta_b", 4850.00),
        ("nfse_gama_contabil_0620.pdf", "gama", "2206", "05/06/2026", "10/07/2026", "gama", 3200.00),
        ("horizonte_nfse_558.pdf", "horizon", "558", "18/06/2026", "18/07/2026", "horiz_a", 7400.00),
        ("horizonte_nfse_566.pdf", "horizon", "566", "29/06/2026", "29/07/2026", "horiz_b", 12000.00),
        ("kappa_nf_889.pdf", "kappa", "889", "01/06/2026", "15/06/2026", "kappa", 5680.00),
    ]
    descs = {
        "delta_a": lambda em: [f"Manutencao mensal de infraestrutura de rede - competencia {comp(em)}",
                                "Suporte tecnico remoto - 20 horas contratadas",
                                "Licenca de monitoramento - 12 pontos"],
        "delta_b": lambda em: [f"Manutencao mensal de infraestrutura de rede - competencia {comp(em)}",
                                "Suporte tecnico remoto - 20 horas contratadas"],
        "gama": lambda em: [f"Honorarios contabeis - competencia {comp(em)}",
                             "Escrituracao fiscal e folha de pagamento (31 colaboradores)"],
        "horiz_a": lambda em: ["Gestao de trafego pago - Meta Ads e Google Ads",
                                "Producao de 8 criativos estaticos", "Relatorio de performance mensal"],
        "horiz_b": lambda em: [f"Verba de midia repassada - campanha institucional {comp(em).split('/')[0]}"],
        "kappa": lambda em: ["Servico de limpeza e conservacao - posto fixo 8h/dia",
                              "Fornecimento de materiais de higiene"],
    }
    for arq, fk, nf, em, vc, dk, val in simples_cfg:
        simples(os.path.join(OUT, arq), F[fk], nf, f(em), descs[dk](em), val, f(vc))
        add(arq, F[fk]["nome"], F[fk]["cnpj"], nf, f(em), f(vc), val, "NFS-e servico")

    recibo_cfg = [
        ("recibo_kappa_junho.pdf", "kappa", "R-0451", "12/06/2026", "27/06/2026", 1450.00,
         "servicos extras de limpeza pos-obra realizados no deposito da Av. Brasil"),
        ("recibo_gama_extra.pdf", "gama", "R-0088", "19/06/2026", "19/07/2026", 980.00,
         "elaboracao de laudo contabil complementar para abertura de filial"),
        ("recibo_delta_projeto.pdf", "delta", "R-2210", "22/06/2026", "22/07/2026", 6300.00,
         "projeto de migracao do servidor de arquivos para nuvem, fase 1 de 3"),
        ("recibo_horizonte_consultoria.pdf", "horizon", "R-0777", "25/06/2026", "10/07/2026", 2200.00,
         "consultoria avulsa de posicionamento de marca - 2 sessoes"),
    ]
    for arq, fk, nf, em, vc, val, serv in recibo_cfg:
        recibo(os.path.join(OUT, arq), F[fk], nf, ext(em), val, serv, f(vc))
        add(arq, F[fk]["nome"], F[fk]["cnpj"], nf, f(em), f(vc), val, "Recibo", "Data por extenso no documento")

    boleto_cfg = [
        ("boleto_alpha_12045.pdf", "alpha", "12045", "10/07/2026", "000012045-3"),
        ("boleto_cerrado_45120.pdf", "cerrado", "45120", "02/08/2026", "000045120-9"),
        ("boleto_beta_887.pdf", "beta", "887", "20/06/2026", "000000887-1"),
        ("boleto_jaguar_5580.pdf", "jaguar", "5580", "30/06/2026", "000005580-7"),
        ("boleto_eletropecas_7741.pdf", "eletro", "7741", "09/07/2026", "000007741-4"),
    ]
    for arq, fk, nf, vc, doc in boleto_cfg:
        ref = next(r for r in registros if r["nf"] == nf and r["tipo"] == "NF-e produto")
        boleto(os.path.join(OUT, arq), F[fk], nf, f(vc), ref["valor"], doc)
        add(arq, F[fk]["nome"], F[fk]["cnpj"], nf, "", f(vc), ref["valor"], "BOLETO",
            f"Cobranca da NF {nf} - NAO somar de novo")

    if "--gabarito" in sys.argv:
        json.dump(registros, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "registros.json"), "w"),
                   ensure_ascii=False, indent=1)
        print("registros.json gravado (gabarito).")


def resumo():
    T = DATA_GRAVACAO
    vs = [(datetime.strptime(r["vencimento"], "%d/%m/%Y").date(), r["valor"], r["fornecedor"])
          for r in registros if r["vencimento"] and r["tipo"] in ("NF-e produto", "NFS-e servico", "Recibo")]
    sem = [x for x in vs if 0 <= (x[0] - T).days <= 7]
    venc = [x for x in vs if x[0] < T]

    print()
    print("=" * 68)
    print(f"  Pronto: {len(os.listdir(OUT))} notas fiscais criadas em")
    print(f"  {OUT}")
    print(f"  Datadas para a semana de {T.strftime('%d/%m/%Y')} (segunda-feira).")
    print("=" * 68)
    print()
    print(f"  Vencem nos proximos 7 dias .... {len(sem)} contas   R$ {sum(x[1] for x in sem):,.2f}")
    print(f"  Ja vencidas .................. {len(venc)} contas   R$ {sum(x[1] for x in venc):,.2f}")
    print()


# ---------------------------------------------------------------- DASHBOARD (contas a pagar)
PAGAVEIS = ("NF-e produto", "NFS-e servico", "Recibo")
CREDITO = ("DEVOLUCAO",)
EXCLUIDOS = ("CANCELADA", "DUPLICADO", "BOLETO")

STATUS_LABEL = {"atrasado": "Atrasado", "semana": "Vence em 7 dias", "futuro": "A vencer"}


def _status(dias):
    if dias < 0:
        return "atrasado"
    if dias <= 7:
        return "semana"
    return "futuro"


def _esc(s):
    return html_lib.escape(str(s))


def _nome_forn(nome):
    # .title() acerta "Ltda"/"Eireli"/"S.A.", mas derruba a sigla "ME" para "Me"
    # (le como pronome). Mantem essa sigla em maiusculas.
    palavras = ["ME" if w == "Me" else w for w in nome.title().split()]
    return " ".join(palavras)


def gerar_dashboard():
    T = DATA_GRAVACAO

    pendentes = []
    for r in registros:
        if r["tipo"] in PAGAVEIS and r["vencimento"]:
            venc = datetime.strptime(r["vencimento"], "%d/%m/%Y").date()
            dias = (venc - T).days
            pendentes.append({**r, "venc_data": venc, "dias": dias, "status": _status(dias)})
    pendentes.sort(key=lambda x: x["venc_data"])

    creditos = [r for r in registros if r["tipo"] in CREDITO]
    excluidos = [r for r in registros if r["tipo"] in EXCLUIDOS]

    total_liquido = sum(p["valor"] for p in pendentes) + sum(c["valor"] for c in creditos)

    buckets = {k: [p for p in pendentes if p["status"] == k] for k in ("atrasado", "semana", "futuro")}
    max_bucket_valor = max((sum(p["valor"] for p in b) for b in buckets.values()), default=1) or 1

    por_forn = {}
    for p in pendentes + creditos:
        por_forn[p["fornecedor"]] = por_forn.get(p["fornecedor"], 0) + p["valor"]
    ranking = sorted(por_forn.items(), key=lambda kv: -abs(kv[1]))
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
            <strong>{_esc(r["tipo"])}</strong>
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
<title>Contas a Pagar - Notas Fiscais Ficticias</title>
<style>
  .viz-root {{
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
    :root:not([data-theme="light"]) .viz-root {{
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
      <p>Semana de referencia: {T.strftime("%d/%m/%Y")} &middot; {len(registros)} documentos processados &middot; gerado em {datetime.now().strftime("%d/%m/%Y %H:%M")}</p>
    </header>

    <main>
    <div class="kpis">
      <div class="kpi">
        <div class="label">Total liquido a pagar</div>
        <div class="value">R$ {kpi_total}</div>
        <div class="sub">ja descontando cancelamentos, devolucoes e duplicatas</div>
      </div>
      <div class="kpi alerta">
        <div class="label">Ja vencido</div>
        <div class="value">R$ {kpi_atraso_val}</div>
        <div class="sub">{kpi_atraso_qtd} conta{"s" if kpi_atraso_qtd != 1 else ""}</div>
      </div>
      <div class="kpi">
        <div class="label">Vence nos proximos 7 dias</div>
        <div class="value">R$ {kpi_semana_val}</div>
        <div class="sub">{kpi_semana_qtd} conta{"s" if kpi_semana_qtd != 1 else ""}</div>
      </div>
      <div class="kpi">
        <div class="label">Documentos excluidos do total</div>
        <div class="value">{len(excluidos)}</div>
        <div class="sub">cancelada, duplicata e boleto ja contabilizado</div>
      </div>
    </div>

    <div class="card">
      <h2>Vencimentos por situacao</h2>
      {linhas_bucket}
    </div>

    <div class="card">
      <h2>Valor liquido por fornecedor</h2>
      {linhas_forn}
    </div>

    <div class="card">
      <h2>Notas pendentes ({len(pendentes)})</h2>
      <div class="table-scroll">
      <table>
        <caption class="sr-only">Notas fiscais pendentes de pagamento, ordenadas por vencimento</caption>
        <thead><tr><th scope="col">Fornecedor</th><th scope="col">NF</th><th scope="col">Vencimento</th><th scope="col">Situacao</th><th scope="col" style="text-align:right">Valor</th></tr></thead>
        <tbody>{linhas_tabela}</tbody>
      </table>
      </div>
    </div>

    <div class="card">
      <h2>Auditoria automatica ({len(excluidos) + len(creditos)} itens fora da soma direta)</h2>
      <ul class="aud-list">{itens_auditoria}</ul>
    </div>
    </main>

    <footer>Dados ficticios gerados para fins de treinamento - sem valor fiscal.</footer>
  </div>
</div>
</body>
</html>'''

    caminho = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dashboard.html")
    with open(caminho, "w", encoding="utf-8") as fp:
        fp.write(html_doc)
    return caminho


if __name__ == "__main__":
    gerar_tudo()
    resumo()
    caminho_dash = gerar_dashboard()
    print(f"  Dashboard gerado em {caminho_dash}")
    print()
