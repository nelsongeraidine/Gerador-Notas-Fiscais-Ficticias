"""Reabre cada PDF gerado e confere o que esta impresso contra o gabarito."""
import functools
import importlib.util
import json
import os
import re
import shutil
import sys
import unicodedata
from datetime import date, datetime, timedelta

import pdfplumber
import pytest
import zxingcpp
from lxml import etree
from PIL import ImageChops, ImageStat

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import escaner
import gerar_notas_fiscais as g


def num(s):
    return float(s.replace(".", "").replace(",", "."))


def dia(s):
    return datetime.strptime(s, "%d/%m/%Y").date()


CENARIOS = {
    "padrao": {},
    "minima": dict(quantidade=g.QTD_MINIMA),
    "grande": dict(data=date(2027, 3, 10), seed=7, quantidade=150),
}
PASTA, _lidos = {}, {}


def configurar(nome):
    g.SEED = CENARIOS[nome].get("seed")
    g.definir_data(CENARIOS[nome].get("data", date.today()))


def carregar(nome, tmp_path_factory):
    """Gera e le o cenario uma vez so; depois repoe o estado global do gerador.
    Devolve {arquivo: (registro, [texto por pagina], [palavras por pagina])}."""
    configurar(nome)
    if nome not in _lidos:
        pasta = tmp_path_factory.mktemp(nome)
        g.gerar_tudo(str(pasta), CENARIOS[nome].get("quantidade", 33))
        xmls = tmp_path_factory.mktemp(nome + "-xml")
        g.gerar_xmls(str(xmls))
        assert sorted(os.listdir(pasta)) == sorted(r["arquivo"] for r in g.registros)
        lidos = {}
        for r in g.registros:
            with pdfplumber.open(pasta / r["arquivo"]) as pdf:
                lidos[r["arquivo"]] = (r, [p.extract_text() for p in pdf.pages],
                                       [p.extract_words() for p in pdf.pages])
        _lidos[nome] = lidos
        PASTA[nome] = pasta, xmls
    g.registros[:] = [r for r, _, _ in _lidos[nome].values()]
    PASTA["pdfs"], PASTA["xml"] = PASTA[nome]
    return _lidos[nome]


@pytest.fixture(autouse=True)
def estado_limpo():
    yield
    configurar("padrao")


@pytest.fixture(params=list(CENARIOS))
def massa(request, tmp_path_factory):
    return carregar(request.param, tmp_path_factory)


@pytest.fixture
def base(tmp_path_factory):
    return carregar("padrao", tmp_path_factory)


def origem_de(r):
    """Nota a pagar a que um boleto, duplicata ou devolucao se refere."""
    return next(x for x in g.registros if x["nf"] == r["refere_se_a"] and x["tipo"] == "NF-e produto")


# ---------------------------------------------------------------- PDF x gabarito
def test_massa_padrao_tem_33_documentos(base):
    tipos = [r["tipo"] for r, _, _ in base.values()]
    assert {t: tipos.count(t) for t in set(tipos)} == {
        "NF-e produto": 15, "NFS-e servico": 6, "Recibo": 4, "BOLETO": 5,
        "CANCELADA": 1, "DEVOLUCAO": 1, "DUPLICADO": 1}


def test_quantidade_pedida_com_todas_as_pegadinhas(massa):
    assert len(massa) in (33, g.QTD_MINIMA, 150)
    assert {r["tipo"] for r, _, _ in massa.values()} == set(g.MOTIVO)
    assert any(r["paginas"] == 2 for r, _, _ in massa.values())
    cnpjs = {r["fornecedor"]: r["cnpj"] for r, _, _ in massa.values()}
    assert len(cnpjs) > len(set(cnpjs.values())), "falta a razao social variante"
    numeros = [(r["cnpj"], r["nf"]) for r, _, _ in massa.values() if r["tipo"] not in ("BOLETO", "DUPLICADO")]
    assert len(numeros) == len(set(numeros))


def test_campos_impressos_conferem(massa):
    for arq, (r, paginas, _) in massa.items():
        texto = "\n".join(paginas)
        assert len(paginas) == r["paginas"], arq
        for campo in ("fornecedor", "cnpj", "nf", "vencimento"):
            assert r[campo] in texto, (arq, campo)
        if r["tipo"] != "Recibo":   # recibo traz a emissao por extenso
            assert r["emissao"] in texto, arq
        assert g.brl(r["valor_documento"]) in texto, arq
        assert all("sem valor fiscal" in p for p in paginas), arq


LINHA_ITEM = re.compile(r"^([A-Z]{2}-\d{4}) .+ (\d+) ([\d.]+,\d\d) ([\d.]+,\d\d)$", re.M)


def test_itens_impressos_uma_vez_e_somam_o_total(massa):
    # a cancelada fica de fora: a marca d'agua se mistura ao texto das linhas
    notas = [v for v in massa.values() if v[0]["itens"] and v[0]["tipo"] != "CANCELADA"]
    assert len(notas) >= 6
    for r, paginas, _ in notas:
        lidos = [(cod, int(q), num(u), num(t), n)
                 for n, p in enumerate(paginas, 1) for cod, q, u, t in LINHA_ITEM.findall(p)]
        esperado = [(i["cod"], i["qtd"], i["unit"], i["total"], i["pagina"]) for i in r["itens"]]
        assert lidos == esperado, r["arquivo"]
        assert round(sum(x[3] for x in lidos), 2) == r["valor_documento"], r["arquivo"]


def test_nota_de_duas_paginas_tem_itens_nas_duas(base):
    nota = base["NFe_34122_itaoca.pdf"][0]
    assert {i["pagina"] for i in nota["itens"]} == {1, 2}


def test_cabecalho_alinhado_com_a_coluna(massa):
    """O titulo de cada coluna numerica termina no mesmo x dos valores abaixo dele."""
    for r, _, paginas in massa.values():
        if not r["itens"] or r["tipo"] == "CANCELADA":
            continue
        for n, palavras in enumerate(paginas, 1):
            topo = next(w["top"] for w in palavras if w["text"] == "DESCRIÇÃO")
            cab = {w["text"]: w["x1"] for w in palavras if abs(w["top"] - topo) < 2}
            item = next(i for i in r["itens"] if i["pagina"] == n)
            y = next(w["top"] for w in palavras if w["text"] == item["cod"])
            linha = [w for w in palavras if abs(w["top"] - y) < 2][-3:]
            for titulo, w in zip(("QTD", "UNIT", "TOTAL"), linha):
                assert abs(cab[titulo] - w["x1"]) < 1.5, (r["arquivo"], n, titulo)


# ---------------------------------------------------------------- acentuacao
SEM_ACENTO = re.compile(r"\b(referente a nota|\w*(cao|coes|sao|encia|ario|arios|avel|ivel)|servicos?|nao|ja|so|marco|comercio|industria|logistica"
                        r"|eletronicos|eletricos|eletropecas|contabe?is?|codigo|serie|saida|pagina|numero|apos|mes|ficticio"
                        r"|credito|liquido|proximos|itajai|anapolis|iraja|fenix|plastico|tecnico|midia)\b", re.I)
MOJIBAKE = re.compile("[\ufffd\u0300-\u036f]|\u00c3[\u0080-\u00bf]|\u00c2[\u0080-\u00bf]")


def conferir_acentos(texto, onde):
    assert not SEM_ACENTO.findall(texto), onde
    assert not MOJIBAKE.search(texto) and texto == unicodedata.normalize("NFC", texto), onde


def test_textos_acentuados_nos_pdfs_e_no_gabarito(massa):
    for arq, (r, paginas, _) in massa.items():
        texto = "\n".join(paginas)
        assert re.search("[À-ÿ]", texto), arq
        # os nomes de arquivo citados em obs nao tem acento, de proposito
        gabarito = " ".join([r["fornecedor"], r["motivo"], re.sub(r"\S+\.pdf", "", r["obs"]), r["info_complementar"],
                             *r["descricao"], *(i["desc"] for i in r["itens"])])
        conferir_acentos(texto + " " + gabarito, arq)
        impresso = " ".join(texto.split())
        for d in r["descricao"]:
            assert d in impresso, (arq, d)
        if r["tipo"] != "CANCELADA":   # marca d'agua atrapalha a leitura das linhas
            assert all(i["desc"] in texto for i in r["itens"]), arq


def test_xml_acentuado_em_utf8(massa):
    for nome in os.listdir(PASTA["xml"]):
        with open(os.path.join(PASTA["xml"], nome), "rb") as fp:
            dados = fp.read()
        assert dados.lower().startswith(b"<?xml version='1.0' encoding='utf-8'?>")
        conferir_acentos(" ".join(etree.fromstring(dados).itertext()), nome)
        assert re.search("[À-ÿ]", dados.decode("utf-8")), nome


def test_codigos_do_gabarito_continuam_sem_acento(massa):
    for r, _, _ in massa.values():
        assert (r["tipo"] + r["arquivo"] + "".join(r)).isascii()


# ---------------------------------------------------------------- pegadinhas
def test_devolucao_coerente_com_a_nota_de_origem(massa):
    for dev, paginas, _ in massa.values():
        if dev["tipo"] != "DEVOLUCAO":
            continue
        orig = origem_de(dev)
        por_cod = {i["cod"]: i for i in orig["itens"]}
        assert dev["cnpj"] == orig["cnpj"] and dia(dev["emissao"]) >= dia(orig["emissao"])
        for i in dev["itens"]:
            assert i["qtd"] <= por_cod[i["cod"]]["qtd"] and i["unit"] == por_cod[i["cod"]]["unit"]
        assert "0 - ENTRADA" in paginas[0] and "1 - SAÍDA" not in paginas[0]
        assert dev["valor_no_total"] == -dev["valor_documento"] < 0


def test_cancelada_duplicada_e_boletos_ficam_fora(massa):
    for r, paginas, _ in massa.values():
        assert r["soma_no_total"] == (r["tipo"] not in ("CANCELADA", "DUPLICADO", "BOLETO"))
        if not r["soma_no_total"]:
            assert r["valor_no_total"] == 0 < r["valor_documento"]
        if r["tipo"] == "CANCELADA":
            assert "NOTA FISCAL CANCELADA" in paginas[0]
        if r["tipo"] == "DUPLICADO":
            assert paginas == massa[origem_de(r)["arquivo"]][1]
        if r["tipo"] == "BOLETO":
            nota = origem_de(r)
            assert (r["valor_documento"], r["vencimento"]) == (nota["valor_documento"], nota["vencimento"])


def test_centavos_nao_trunca():
    assert g.centavos(34983.95) == 3498395
    assert all(g.centavos(n / 100) == n for n in range(0, 10_000_000, 37))


# ---------------------------------------------------------------- identificadores fiscais
def test_digitos_contra_exemplos_externos():
    """Exemplos publicos, para nao validar o calculo com ele mesmo."""
    # chave do Manual de Orientacao do Contribuinte (soma 644, resto 6, DV 5)
    assert g.dv_chave("5206043300991100250655012000000780026730161") == "5"
    # CNPJ do Banco do Brasil
    assert g.dv_chave("000000000001") == "9" and g.dv_chave("0000000000019") == "1"
    # boleto de exemplo do Banco do Brasil
    barras = "00193373700000001000500940144816060680935031"
    assert g.dv_barras(barras[:4] + barras[5:]) == "3"
    assert g.linha_digitavel(barras) == "00190.50095 40144.816069 06809.350314 3 37370000000100"


@pytest.mark.parametrize("venc,fator", [(date(2000, 7, 3), 1000), (date(2025, 2, 21), 9999),
                                        (date(2025, 2, 22), 1000), (date(2025, 2, 23), 1001)])
def test_fator_de_vencimento(venc, fator):
    assert g.fator_vencimento(venc) == fator


def test_cnpjs_validos_e_na_faixa_sem_cadastro():
    for cnpj in [x["cnpj"] for x in g.F.values()] + [g.DEST[1]]:
        n = g.so_digitos(cnpj)
        assert len(n) == 14 and n.startswith("99"), cnpj
        assert g.dv_chave(n[:12]) == n[12] and g.dv_chave(n[:13]) == n[13], cnpj


def test_chave_de_acesso_coerente_com_a_nota(massa):
    uf = {"SP": "35", "RJ": "33", "GO": "52", "RS": "43", "MG": "31", "SC": "42"}
    notas = [v for v in massa.values() if v[0]["itens"]]
    for r, paginas, _ in notas:
        k = re.search(r"(?:\d{4} ){10}\d{4}", paginas[0]).group().replace(" ", "")
        serie = re.search(r"SÉRIE (\d+)", paginas[0]).group(1)
        assert k == r["chave_acesso"] and g.dv_chave(k[:43]) == k[43], r["arquivo"]
        assert k[:2] == uf[re.search(r"/([A-Z]{2})\b", paginas[0]).group(1)], r["arquivo"]
        assert k[2:6] == dia(r["emissao"]).strftime("%y%m"), r["arquivo"]
        assert k[6:20] == g.so_digitos(r["cnpj"]) and k[20:22] == "55", r["arquivo"]
        assert (int(k[22:25]), int(k[25:34]), k[34]) == (int(serie), int(r["nf"]), "1"), r["arquivo"]
    # so as duplicatas propositais repetem chave
    copias = sum(r["tipo"] == "DUPLICADO" for r, _, _ in notas)
    assert len({r["chave_acesso"] for r, _, _ in notas}) == len(notas) - copias


def test_boleto_linha_digitavel_e_barras(massa):
    boletos = [v for v in massa.values() if v[0]["tipo"] == "BOLETO"]
    assert boletos
    for r, paginas, _ in boletos:
        linha = re.search(r"\d{5}\.\d{5} \d{5}\.\d{6} \d{5}\.\d{6} \d \d{14}", paginas[0]).group()
        n = g.so_digitos(linha)
        assert linha == r["linha_digitavel"] and len(n) == 47
        for campo in (n[:10], n[10:21], n[21:32]):
            assert g.dv_mod10(campo[:-1]) == campo[-1], r["arquivo"]
        # remonta o codigo de barras a partir da linha impressa
        barras = n[:4] + n[32] + n[33:] + n[4:9] + n[10:20] + n[21:31]
        assert g.dv_barras(barras[:4] + barras[5:]) == barras[4], r["arquivo"]
        assert barras[:3] == "999", "banco precisa ser inexistente"
        assert date(2025, 2, 22) + timedelta(days=int(barras[5:9]) - 1000) == dia(r["vencimento"])
        assert int(barras[9:19]) / 100 == r["valor_documento"], r["arquivo"]
        # e le o codigo desenhado no PDF, como um leitor faria
        with pdfplumber.open(PASTA["pdfs"] / r["arquivo"]) as pdf:
            imagem = pdf.pages[0].to_image(resolution=300).original.convert("L")
        lidos = [x.text for x in zxingcpp.read_barcodes(imagem)]
        assert lidos == [barras] == [r["codigo_barras"]], r["arquivo"]


# ---------------------------------------------------------------- XML da NF-e
NFE = {"n": "http://www.portalfiscal.inf.br/nfe"}
SCHEMAS = os.path.join(os.path.dirname(importlib.util.find_spec("nfelib").origin))


@functools.lru_cache
def schema(*partes):
    return etree.XMLSchema(etree.parse(os.path.join(SCHEMAS, *partes)))


def erros_de_schema(xml, *partes):
    """Erros no schema oficial, tirando a falta de assinatura, que e proposital."""
    s = schema(*partes)
    s.validate(xml)
    erros = [e.message for e in s.error_log]
    falta = [e for e in erros if "Missing child element(s)" in e and "Signature" in e]
    assert len(falta) == 1, "o XML nao pode vir assinado"
    return [e for e in erros if e not in falta]


def ler_xml(massa, r):
    return etree.parse(os.path.join(PASTA["xml"], r["xml"]))


def test_um_xml_por_nota_e_por_cancelamento(massa):
    regs = [r for r, _, _ in massa.values()]
    esperados = {r["xml"] for r in regs if r["itens"]} | {r["xml_cancelamento"] for r in regs if r["tipo"] == "CANCELADA"}
    assert set(os.listdir(PASTA["xml"])) == esperados
    assert all(not r["xml"] for r in regs if not r["itens"])


def test_xml_segue_o_schema_oficial(massa):
    for r, _, _ in massa.values():
        if r["itens"]:
            xml = ler_xml(massa, r)
            assert erros_de_schema(xml, "nfe", "schemas", "v4_0", "nfe_v4.00.xsd") == [], r["arquivo"]
        if r["xml_cancelamento"]:
            xml = etree.parse(os.path.join(PASTA["xml"], r["xml_cancelamento"]))
            assert erros_de_schema(xml, "nfe_evento_cancel", "schemas", "v1_0", "eventoCancNFe_v1.00.xsd") == []


def test_xml_bate_com_o_pdf(massa):
    for r, paginas, _ in massa.values():
        if not r["itens"]:
            continue
        x, texto = ler_xml(massa, r), "\n".join(paginas)

        def v(caminho):
            return x.findtext("n:infNFe/" + "/".join("n:" + c for c in caminho.split("/")), namespaces=NFE)

        k = re.search(r"(?:\d{4} ){10}\d{4}", texto).group().replace(" ", "")
        ide = "".join((v("ide/cUF"), v("ide/dhEmi")[2:4], v("ide/dhEmi")[5:7], v("emit/CNPJ"), v("ide/mod"),
                       v("ide/serie").zfill(3), v("ide/nNF").zfill(9), v("ide/tpEmis"), v("ide/cNF"), v("ide/cDV")))
        assert x.find("n:infNFe", NFE).get("Id") == "NFe" + k and ide == k, r["arquivo"]
        assert v("emit/xNome") in texto and v("dest/xNome") in texto
        assert v("emit/enderEmit/UF") in re.findall(r"/([A-Z]{2})\b", paginas[0])[:1]
        assert g.so_digitos(g.DEST[1]) == v("dest/CNPJ")
        assert date.fromisoformat(v("ide/dhEmi")[:10]).strftime("DATA DE EMISSÃO: %d/%m/%Y") in texto
        impressos = [(c, int(q), num(u), num(t)) for c, q, u, t in LINHA_ITEM.findall(texto)]
        itens = [(p.findtext("n:cProd", namespaces=NFE), *(float(p.findtext("n:" + c, namespaces=NFE))
                  for c in ("qCom", "vUnCom", "vProd"))) for p in x.iterfind(".//n:prod", NFE)]
        if r["tipo"] != "CANCELADA":   # marca d'agua atrapalha a leitura das linhas
            assert itens == impressos, r["arquivo"]
        assert round(sum(i[3] for i in itens), 2) == float(v("total/ICMSTot/vNF"))
        assert f"R$ {g.brl(float(v('total/ICMSTot/vNF')))}" in texto
        if r["tipo"] == "DEVOLUCAO":
            assert v("cobr/dup/dVenc") is None and v("pag/detPag/vPag") == "0.00"
        else:
            assert date.fromisoformat(v("cobr/dup/dVenc")).strftime("VENCIMENTO: %d/%m/%Y") in texto
            assert v("cobr/dup/vDup") == v("total/ICMSTot/vNF") == v("pag/detPag/vPag")


def test_xml_nao_se_passa_por_nota_autorizada(massa):
    for nome in os.listdir(PASTA["xml"]):
        x = etree.parse(os.path.join(PASTA["xml"], nome))
        assert x.findtext(".//n:tpAmb", namespaces=NFE) == "2"
        assert not [e for e in x.iter() if etree.QName(e).localname in ("Signature", "protNFe", "infProt")]
        if nome.endswith("-nfe.xml"):
            assert "sem valor fiscal" in x.findtext(".//n:infCpl", namespaces=NFE)


def test_xml_da_devolucao_e_do_cancelamento(massa):
    for r, paginas, _ in massa.values():
        if r["tipo"] == "DEVOLUCAO":
            x = ler_xml(massa, r)
            assert x.findtext(".//n:refNFe", namespaces=NFE) == origem_de(r)["chave_acesso"]
            assert (x.findtext(".//n:tpNF", namespaces=NFE), x.findtext(".//n:finNFe", namespaces=NFE)) == ("0", "4")
            interna = x.findtext(".//n:enderEmit/n:UF", namespaces=NFE) == "RJ"
            cfops = {e.text for e in x.iterfind(".//n:CFOP", NFE)}
            assert cfops == {"1202" if interna else "2202"} and f"CFOP {min(cfops)}" in paginas[0]
        elif r["tipo"] == "CANCELADA":
            # como na vida real: a nota nao diz que foi cancelada, so o evento diz
            assert "CANCELAD" not in etree.tostring(ler_xml(massa, r)).decode().upper()
            ev = etree.parse(os.path.join(PASTA["xml"], r["xml_cancelamento"]))
            assert ev.findtext(".//n:chNFe", namespaces=NFE) == r["chave_acesso"]
            quando = date.fromisoformat(ev.findtext(".//n:dhEvento", namespaces=NFE)[:10])
            assert f"CANCELADA EM {quando:%d/%m/%Y}" in paginas[0]


# ---------------------------------------------------------------- datas
@pytest.mark.parametrize("dia_simulado", [date(2026, 12, 27), date(2026, 12, 28), date(2027, 1, 1), date(2028, 2, 29)])
def test_documentos_ancorados_na_segunda_da_semana(dia_simulado):
    g.definir_data(dia_simulado)
    assert g.ANCORA.weekday() == g.DATA_GRAVACAO.weekday() == 0
    assert timedelta(0) <= dia_simulado - g.DATA_GRAVACAO < timedelta(7)
    assert g.DATA_REFERENCIA == dia_simulado


def test_nenhuma_nota_emitida_depois_da_semana_de_referencia(massa):
    for r, _, _ in massa.values():
        if r["emissao"]:
            assert dia(r["emissao"]) <= g.DATA_GRAVACAO, r["arquivo"]
            assert not r["vencimento"] or dia(r["emissao"]) <= dia(r["vencimento"]), r["arquivo"]


@pytest.mark.parametrize("dias,esperado", [(-1, "atrasado"), (0, "semana"), (7, "semana"), (8, "futuro")])
def test_status_nos_limites(dias, esperado):
    assert g._status(dias) == esperado


def test_vencidas_sao_contadas_pelo_dia_de_referencia(massa, monkeypatch):
    for n in range(7):
        ref = g.DATA_GRAVACAO + timedelta(days=n)
        monkeypatch.setattr(g, "DATA_REFERENCIA", ref)
        vencidas = [r for r, _, _ in massa.values()
                    if r["tipo"] in g.PAGAVEIS and dia(r["vencimento"]) < ref]
        assert g.calcular_resumo()["vencidas"]["quantidade"] == len(vencidas)


# ---------------------------------------------------------------- gabarito e dashboard
def test_gabarito_gravado(massa, tmp_path):
    g.gravar_gabarito(str(tmp_path))
    regs = json.loads((tmp_path / "registros.json").read_text(encoding="utf-8"))
    res = json.loads((tmp_path / "registros_resumo.json").read_text(encoding="utf-8"))
    assert regs == g.registros and all(r["motivo"] for r in regs)
    # total refeito pelas regras do README, sem usar os campos calculados do gabarito
    por_nota = {(r["cnpj"], r["nf"]): r["valor_documento"] * (-1 if r["tipo"] == "DEVOLUCAO" else 1)
                for r in regs if r["tipo"] not in ("CANCELADA", "BOLETO")}
    assert res["total_liquido"] == round(sum(por_nota.values()), 2)
    assert res["documentos_no_total"] == len(por_nota)
    assert res["soma_ingenua"] == round(sum(r["valor_documento"] for r in regs), 2)
    credito = sum(r["valor"] for r in regs if r["tipo"] == "DEVOLUCAO")
    faixas = sum(res[k]["valor"] for k in ("vencidas", "vencem_em_7_dias", "a_vencer"))
    assert round(faixas + credito, 2) == res["total_liquido"]
    assert round(sum(x["valor"] for x in res["por_fornecedor"]), 2) == res["total_liquido"]


def test_fornecedor_agrupado_por_cnpj(massa):
    cnpjs = [x["cnpj"] for x in g.liquido_por_fornecedor()]
    assert len(cnpjs) == len(set(cnpjs))
    assert set(cnpjs) == {r["cnpj"] for r, _, _ in massa.values() if r["soma_no_total"]}


def test_dashboard(massa, tmp_path):
    with open(g.gerar_dashboard(str(tmp_path / "d.html")), encoding="utf-8") as fp:
        html = fp.read()
    assert f"R$ {g.brl(g.calcular_resumo()['total_liquido'])}" in html
    assert html.count('class="forn-linha"') == len(g.liquido_por_fornecedor())
    conferir_acentos(re.sub(r"<style>.*?</style>|<[^>]+>|\S+\.pdf", " ", html, flags=re.S), "dashboard")
    # o body usa as variaveis de cor, entao elas precisam estar em :root
    assert re.search(r":root \{\s+color-scheme: light", html)
    assert re.search(r':root:not\(\[data-theme="light"\]\) \{\s+color-scheme: dark', html)


# ---------------------------------------------------------------- escaneados
@pytest.fixture
def copia(base, tmp_path):
    """Copia da massa padrao para escanear sem estragar a original."""
    destino = tmp_path / "scan"
    shutil.copytree(PASTA["pdfs"], destino)
    yield destino
    for r in g.registros:
        r["escaneado"] = False


def test_padrao_escaneia_so_os_scan(copia):
    g.escanear_pdfs(str(copia))
    assert {r["arquivo"] for r in g.registros if r["escaneado"]} == {"scan_0043.pdf", "scan_0044.pdf"}
    assert g.calcular_resumo()["escaneados"] == 2
    for r in g.registros:
        with pdfplumber.open(copia / r["arquivo"]) as pdf:
            for p in pdf.pages:
                assert bool(p.chars) != r["escaneado"], r["arquivo"]
                assert len(p.images) == r["escaneado"], r["arquivo"]


def test_escaneado_mantem_paginas_tamanho_e_conteudo(copia):
    for nome in ("NFe_34122_itaoca.pdf", "recibo_gama_extra.pdf"):
        escaner.escanear(str(copia / nome), nome)
        with pdfplumber.open(copia / nome) as novo, pdfplumber.open(PASTA["pdfs"] / nome) as velho:
            assert len(novo.pages) == len(velho.pages)
            for a, b in zip(novo.pages, velho.pages):
                assert (round(a.width), round(a.height)) == (round(b.width), round(b.height))
                assert a.images[0]["srcsize"] == (2481, 3508)   # A4 a 300 dpi
                # borrando os dois, as paginas continuam parecidas, mas nunca iguais
                x, y = (p.to_image(resolution=20).original.convert("L") for p in (a, b))
                assert 1 < ImageStat.Stat(ImageChops.difference(x, y)).mean[0] < 30
                # papel envelhecido e com ruido: quase nenhum ponto branco puro, ao contrario do original
                branco = [p.to_image(resolution=72).original.convert("L").histogram()[255] / (595 * 842) for p in (a, b)]
                assert branco[0] < 0.01 and branco[1] > 0.5


def test_boleto_escaneado_ainda_tem_codigo_de_barras_legivel(copia):
    for r in [r for r in g.registros if r["tipo"] == "BOLETO"]:
        escaner.escanear(str(copia / r["arquivo"]), r["arquivo"])
        with pdfplumber.open(copia / r["arquivo"]) as pdf:
            imagem = pdf.pages[0].to_image(resolution=300).original.convert("L")
        assert [x.text for x in zxingcpp.read_barcodes(imagem)] == [r["codigo_barras"]], r["arquivo"]


@pytest.mark.parametrize("pct,esperado", [(0, 0), (1, 1), (10, 3), (50, 16), (100, 33)])
def test_porcentagem_de_escaneados(base, monkeypatch, pct, esperado):
    feitos = []
    monkeypatch.setattr(g.escaner, "escanear", lambda caminho, semente: feitos.append(os.path.basename(caminho)))
    try:
        g.escanear_pdfs("x", pct)
        assert len(set(feitos)) == len(feitos) == esperado == sum(r["escaneado"] for r in g.registros)
        assert sum(f.startswith("scan_") for f in feitos) == min(2, esperado)
    finally:
        for r in g.registros:
            r["escaneado"] = False


def test_mesma_semente_repete_a_imagem(copia):
    def imagem(nome, semente):
        shutil.copy(PASTA["pdfs"] / "scan_0043.pdf", copia / nome)
        escaner.escanear(str(copia / nome), semente)
        with pdfplumber.open(copia / nome) as pdf:
            return pdf.pages[0].images[0]["stream"].rawdata
    a, b, c = imagem("a.pdf", "1"), imagem("b.pdf", "1"), imagem("c.pdf", "2")
    assert a == b != c


# ---------------------------------------------------------------- publicacao
@pytest.fixture
def pastas(tmp_path):
    origem, destino = tmp_path / "o", tmp_path / "d"
    origem.mkdir()
    destino.mkdir()
    for n in ("a.pdf", "b.pdf"):
        (origem / n).write_text("novo")
        (destino / n).write_text("velho")
    return origem, destino


def nomes_meus(tmp_path, *nomes):
    m = tmp_path / "m.json"
    m.write_text(json.dumps(nomes))
    return str(m)


def test_publicar_troca_so_os_pdfs_do_gerador(pastas, tmp_path):
    origem, destino = pastas
    (destino / "obsoleto.pdf").write_text("x")
    (destino / "nota real.pdf").write_text("do usuario")
    (destino / "anotacoes.txt").write_text("minhas")
    m = nomes_meus(tmp_path, "a.pdf", "b.pdf", "obsoleto.pdf")
    assert g.publicar((str(origem), str(destino), m)) == ["nota real.pdf"]
    assert sorted(os.listdir(destino)) == ["a.pdf", "anotacoes.txt", "b.pdf", "nota real.pdf"]
    assert (destino / "a.pdf").read_text() == "novo"
    assert json.loads(open(m).read()) == ["a.pdf", "b.pdf"]


def test_publicar_nao_sobrescreve_pdf_alheio(pastas, tmp_path):
    origem, destino = pastas
    with pytest.raises(SystemExit, match="b.pdf"):
        g.publicar((str(origem), str(destino), nomes_meus(tmp_path, "a.pdf")))
    assert [(destino / n).read_text() for n in ("a.pdf", "b.pdf")] == ["velho", "velho"]


@pytest.mark.skipif(os.name != "nt", reason="trava de arquivo aberto so existe no Windows")
def test_publicar_com_pdf_aberto_nao_altera_nada(pastas, tmp_path):
    origem, destino = pastas
    with open(destino / "b.pdf", "rb"):
        with pytest.raises(SystemExit, match="b.pdf"):
            g.publicar((str(origem), str(destino), nomes_meus(tmp_path, "a.pdf", "b.pdf")))
    assert [(destino / n).read_text() for n in ("a.pdf", "b.pdf")] == ["velho", "velho"]


@pytest.mark.skipif(os.name != "nt", reason="trava de arquivo aberto so existe no Windows")
def test_problema_na_segunda_pasta_nao_altera_a_primeira(pastas, tmp_path):
    origem, destino = pastas
    outra = tmp_path / "xml"
    outra.mkdir()
    (outra / "a.pdf").write_text("velho")
    m = nomes_meus(tmp_path, "a.pdf", "b.pdf")
    with open(outra / "a.pdf", "rb"), pytest.raises(SystemExit):
        g.publicar((str(origem), str(destino), m), (str(origem), str(outra), m))
    assert [(destino / n).read_text() for n in ("a.pdf", "b.pdf")] == ["velho", "velho"]


# ---------------------------------------------------------------- linha de comando
def rodar(pasta, *args):
    g.main(["--saida", str(pasta), "--gabarito", *args])
    return (json.loads((pasta / "registros.json").read_text(encoding="utf-8")),
            json.loads((pasta / "registros_resumo.json").read_text(encoding="utf-8")))


def test_cli_grava_tudo_na_pasta_de_saida(tmp_path):
    saida = tmp_path / "nova pasta"
    regs, res = rodar(saida, "--data", "2027-03-10", "--seed", "7", "--quantidade", "40")
    assert sorted(os.listdir(saida)) == [".gerados-xml.json", ".gerados.json", "dashboard.html", "notas-fiscais",
                                         "notas-fiscais-xml",
                                         "registros.json", "registros_resumo.json"]
    assert len(regs) == len(os.listdir(saida / "notas-fiscais")) == 40
    assert (res["data_referencia"], res["semana_de"], res["seed"]) == ("10/03/2027", "08/03/2027", 7)
    # rodar de novo com menos documentos remove os que sobraram
    regs, _ = rodar(saida, "--quantidade", "12")
    assert len(regs) == len(os.listdir(saida / "notas-fiscais")) == 12
    assert len(os.listdir(saida / "notas-fiscais-xml")) == len({r["xml"] for r in regs} - {""}) + 1   # + cancelamento


def test_seed_reproduz_e_varia(tmp_path):
    comum = ("--data", "10/03/2027", "--quantidade", "40")
    a, b, c, padrao = [rodar(tmp_path / n, *comum, *extra)[0] for n, extra in (
        ("a", ("--seed", "7")), ("b", ("--seed", "7")), ("c", ("--seed", "8")), ("p", ()))]
    assert a == b
    for x, y in ((a, c), (a, padrao)):
        iguais = [m["arquivo"] for m, n in zip(x, y) if m["valor_documento"] == n["valor_documento"]]
        assert not iguais


def test_aumentar_a_quantidade_preserva_os_anteriores(tmp_path):
    a, b = [rodar(tmp_path / n, "--data", "10/03/2027", "--quantidade", n)[0] for n in ("40", "60")]
    assert b[:40] == a


@pytest.mark.parametrize("args", [
    ["--data", "31/02/2027"], ["--data", "amanha"], ["--data", "01/01/1990"], ["--seed", "x"],
    ["--quantidade", "9"], ["--quantidade", "5001"], ["--quantidade", "-1"], ["--quantidade", "x"],
    ["--escaneados", "101"], ["--escaneados", "-5"],
    ["--saida", __file__], ["--saida", ""], ["--qualquer"]])
def test_argumentos_invalidos_sao_recusados(args, capsys):
    with pytest.raises(SystemExit) as e:
        g.ler_argumentos(args)
    assert e.value.code == 2 and "error" in capsys.readouterr().err
