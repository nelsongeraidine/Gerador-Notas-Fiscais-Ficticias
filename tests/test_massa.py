"""Reabre cada PDF gerado e confere o que esta impresso contra o gabarito."""
import json
import os
import re
import sys
from datetime import date, datetime, timedelta

import pdfplumber
import pytest
import zxingcpp

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import gerar_notas_fiscais as g


def num(s):
    return float(s.replace(".", "").replace(",", "."))


def dia(s):
    return datetime.strptime(s, "%d/%m/%Y").date()


PASTA = {}


@pytest.fixture(scope="session")
def massa(tmp_path_factory):
    """{arquivo: (registro, [texto por pagina], [palavras por pagina])}"""
    pasta = PASTA["pdfs"] = tmp_path_factory.mktemp("pdfs")
    g.gerar_tudo(str(pasta))
    assert sorted(os.listdir(pasta)) == sorted(r["arquivo"] for r in g.registros)
    lidos = {}
    for r in g.registros:
        with pdfplumber.open(pasta / r["arquivo"]) as pdf:
            lidos[r["arquivo"]] = (r, [p.extract_text() for p in pdf.pages],
                                   [p.extract_words() for p in pdf.pages])
    return lidos


# ---------------------------------------------------------------- PDF x gabarito
def test_quantidade_por_tipo(massa):
    tipos = [r["tipo"] for r, _, _ in massa.values()]
    assert {t: tipos.count(t) for t in set(tipos)} == {
        "NF-e produto": 15, "NFS-e servico": 6, "Recibo": 4, "BOLETO": 5,
        "CANCELADA": 1, "DEVOLUCAO": 1, "DUPLICADO": 1}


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
    assert len(notas) == 17
    for r, paginas, _ in notas:
        lidos = [(cod, int(q), num(u), num(t), n)
                 for n, p in enumerate(paginas, 1) for cod, q, u, t in LINHA_ITEM.findall(p)]
        esperado = [(i["cod"], i["qtd"], i["unit"], i["total"], i["pagina"]) for i in r["itens"]]
        assert lidos == esperado, r["arquivo"]
        assert round(sum(x[3] for x in lidos), 2) == r["valor_documento"], r["arquivo"]


def test_nota_de_duas_paginas_tem_itens_nas_duas(massa):
    nota = massa["NFe_34122_itaoca.pdf"][0]
    assert {i["pagina"] for i in nota["itens"]} == {1, 2}


def test_cabecalho_alinhado_com_a_coluna(massa):
    """O titulo de cada coluna numerica termina no mesmo x dos valores abaixo dele."""
    for r, _, paginas in massa.values():
        if not r["itens"] or r["tipo"] == "CANCELADA":
            continue
        for n, palavras in enumerate(paginas, 1):
            topo = next(w["top"] for w in palavras if w["text"] == "DESCRICAO")
            cab = {w["text"]: w["x1"] for w in palavras if abs(w["top"] - topo) < 2}
            item = next(i for i in r["itens"] if i["pagina"] == n)
            y = next(w["top"] for w in palavras if w["text"] == item["cod"])
            linha = [w for w in palavras if abs(w["top"] - y) < 2][-3:]
            for titulo, w in zip(("QTD", "UNIT", "TOTAL"), linha):
                assert abs(cab[titulo] - w["x1"]) < 1.5, (r["arquivo"], n, titulo)


# ---------------------------------------------------------------- pegadinhas
def test_devolucao_coerente_com_a_nota_de_origem(massa):
    dev, paginas, _ = massa["NFe_7755_devolucao.pdf"]
    orig = massa["NFe_7741_eletropecas.pdf"][0]
    por_cod = {i["cod"]: i for i in orig["itens"]}
    assert dev["refere_se_a"] == orig["nf"] and dev["cnpj"] == orig["cnpj"]
    for i in dev["itens"]:
        assert i["qtd"] <= por_cod[i["cod"]]["qtd"] and i["unit"] == por_cod[i["cod"]]["unit"]
    assert "0 - ENTRADA" in paginas[0] and "1 - SAIDA" not in paginas[0]
    assert dev["valor_no_total"] == -dev["valor_documento"] < 0


def test_cancelada_duplicada_e_boletos_ficam_fora(massa):
    nota, paginas = next((r, p) for r, p, _ in massa.values() if r["tipo"] == "CANCELADA")
    assert nota["valor_documento"] > 0 and "NOTA FISCAL CANCELADA" in paginas[0]
    assert massa["NFe_12045.pdf"][1] == massa["NFe_12045 (1).pdf"][1]
    fora = [r for r, _, _ in massa.values() if not r["soma_no_total"]]
    assert len(fora) == 7 and all(r["valor_no_total"] == 0 for r in fora)
    for r in fora:
        if r["tipo"] == "BOLETO":
            nota = next(x for x in g.registros if x["nf"] == r["refere_se_a"] and x["soma_no_total"])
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
    assert len(notas) == 18
    for r, paginas, _ in notas:
        k = re.search(r"(?:\d{4} ){10}\d{4}", paginas[0]).group().replace(" ", "")
        serie = re.search(r"SERIE (\d+)", paginas[0]).group(1)
        assert k == r["chave_acesso"] and g.dv_chave(k[:43]) == k[43], r["arquivo"]
        assert k[:2] == uf[re.search(r"/([A-Z]{2})\b", paginas[0]).group(1)], r["arquivo"]
        assert k[2:6] == dia(r["emissao"]).strftime("%y%m"), r["arquivo"]
        assert k[6:20] == g.so_digitos(r["cnpj"]) and k[20:22] == "55", r["arquivo"]
        assert (int(k[22:25]), int(k[25:34]), k[34]) == (int(serie), int(r["nf"]), "1"), r["arquivo"]
    # so a duplicata proposital repete chave
    assert len({r["chave_acesso"] for r, _, _ in notas}) == 17


def test_boleto_linha_digitavel_e_barras(massa):
    boletos = [v for v in massa.values() if v[0]["tipo"] == "BOLETO"]
    assert len(boletos) == 5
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


# ---------------------------------------------------------------- datas
def test_ancora_e_semana_comecam_na_segunda():
    assert g.ANCORA.weekday() == 0
    assert g.SEGUNDA_DESTA_SEMANA.weekday() == 0


def test_nenhuma_nota_emitida_depois_da_semana_de_referencia(massa):
    for r, _, _ in massa.values():
        if r["emissao"]:
            assert dia(r["emissao"]) <= g.DATA_GRAVACAO, r["arquivo"]
            assert not r["vencimento"] or dia(r["emissao"]) <= dia(r["vencimento"]), r["arquivo"]


@pytest.mark.parametrize("dias,esperado", [(-1, "atrasado"), (0, "semana"), (7, "semana"), (8, "futuro")])
def test_status_nos_limites(dias, esperado):
    assert g._status(dias) == esperado


def test_referencia_e_hoje_ou_a_data_fixada():
    fixada = g.DATA_GRAVACAO != g.SEGUNDA_DESTA_SEMANA
    assert g.DATA_REFERENCIA == (g.DATA_GRAVACAO if fixada else g.HOJE)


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
    assert res["documentos_no_total"] == len(por_nota) == 26
    assert res["soma_ingenua"] == round(sum(r["valor_documento"] for r in regs), 2)
    credito = sum(r["valor"] for r in regs if r["tipo"] == "DEVOLUCAO")
    faixas = sum(res[k]["valor"] for k in ("vencidas", "vencem_em_7_dias", "a_vencer"))
    assert round(faixas + credito, 2) == res["total_liquido"]
    assert round(sum(x["valor"] for x in res["por_fornecedor"]), 2) == res["total_liquido"]


def test_fornecedor_agrupado_por_cnpj(massa):
    cnpjs = [x["cnpj"] for x in g.liquido_por_fornecedor()]
    assert len(cnpjs) == len(set(cnpjs)) == 11


def test_dashboard(massa, tmp_path):
    with open(g.gerar_dashboard(str(tmp_path / "d.html")), encoding="utf-8") as fp:
        html = fp.read()
    assert f"R$ {g.brl(g.calcular_resumo()['total_liquido'])}" in html
    assert html.count('class="forn-linha"') == 11
    # o body usa as variaveis de cor, entao elas precisam estar em :root
    assert re.search(r":root \{\s+color-scheme: light", html)
    assert re.search(r':root:not\(\[data-theme="light"\]\) \{\s+color-scheme: dark', html)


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


def test_publicar_troca_pdfs_e_preserva_outros_arquivos(pastas):
    origem, destino = pastas
    (destino / "obsoleto.pdf").write_text("x")
    (destino / "anotacoes.txt").write_text("minhas")
    g.publicar(str(origem), str(destino))
    assert sorted(os.listdir(destino)) == ["a.pdf", "anotacoes.txt", "b.pdf"]
    assert (destino / "a.pdf").read_text() == "novo"


@pytest.mark.skipif(os.name != "nt", reason="trava de arquivo aberto so existe no Windows")
def test_publicar_com_pdf_aberto_nao_altera_nada(pastas):
    origem, destino = pastas
    with open(destino / "b.pdf", "rb"):
        with pytest.raises(SystemExit, match="b.pdf"):
            g.publicar(str(origem), str(destino))
    assert [(destino / n).read_text() for n in ("a.pdf", "b.pdf")] == ["velho", "velho"]
