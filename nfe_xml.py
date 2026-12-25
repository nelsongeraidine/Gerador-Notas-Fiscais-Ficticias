# -*- coding: utf-8 -*-
"""
XML da NF-e (leiaute 4.00) e do evento de cancelamento, a partir dos registros do gerador.

Os arquivos seguem o schema oficial, menos num ponto proposital: NAO tem assinatura digital nem
protocolo de autorizacao, e o ambiente e o de homologacao (tpAmb=2). Assim nao se passam por nota
autorizada. Tributos nao sao modelados: ICMS sem destaque, sem PIS/COFINS e sem IBS/CBS.
"""
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta

NS = "http://www.portalfiscal.inf.br/nfe"
ET.register_namespace("", NS)

AVISO = "Documento fictício gerado para fins de treinamento - sem valor fiscal."

NCM = {
    "CB-4410": "85444900", "CN-8802": "85366990", "FT-1190": "39191020", "DJ-3320": "85362000",
    "TR-7715": "85043119", "LM-2204": "94051190", "PL-0093": "73269090", "RS-5561": "85331000",
    "EM-3341": "48191000", "EM-7782": "39211900", "FR-2210": "00", "PC-9931": "85044021",
    "SN-1123": "85365090", "TM-4402": "85369090",
}


def cfop(devolucao, uf_emitente, uf_destinatario):
    """Venda de mercadoria (x102) ou entrada por devolucao de venda (x202), dentro ou fora do estado."""
    interna = uf_emitente == uf_destinatario
    if devolucao:
        return "1202" if interna else "2202"
    return "5102" if interna else "6102"


def _no(pai, nome, conteudo=None, **atributos):
    """Cria <nome> em `pai`. Conteudo: texto, dict (filhos, na ordem do schema) ou None (vazio)."""
    e = ET.SubElement(pai, f"{{{NS}}}{nome}", atributos)
    if isinstance(conteudo, dict):
        for k, v in conteudo.items():
            _no(e, k, v)
    elif conteudo is not None:
        e.text = str(conteudo)
    return e


def _data(s):
    return datetime.strptime(s, "%d/%m/%Y").date()


def _hora(dia):
    return f"{dia:%Y-%m-%d}T10:00:00-03:00"


def _dinheiro(v):
    return f"{v:.2f}"


def _digitos(s):
    return "".join(ch for ch in s if ch.isdigit())


def _endereco(e):
    return {"xLgr": e["lgr"], "nro": e["nro"], "xBairro": e["bairro"], "cMun": e["cmun"],
            "xMun": e["mun"], "UF": e["uf"], "CEP": e["cep"], "cPais": "1058", "xPais": "BRASIL"}


def nfe(r, emit, dest, chave_origem=""):
    """Elemento <NFe> do registro `r`. emit e dest: nome, cnpj, ie, crt e endereco estruturado."""
    k, dev = r["chave_acesso"], r["tipo"] == "DEVOLUCAO"
    total = r["valor_documento"]
    raiz = ET.Element(f"{{{NS}}}NFe")
    inf = _no(raiz, "infNFe", versao="4.00", Id=f"NFe{k}")

    ide = _no(inf, "ide", {
        "cUF": k[:2], "cNF": k[35:43],
        "natOp": "DEVOLUÇÃO DE VENDA DE MERCADORIA" if dev else "VENDA DE MERCADORIA",
        "mod": "55", "serie": int(k[22:25]), "nNF": int(k[25:34]), "dhEmi": _hora(_data(r["emissao"])),
        "tpNF": "0" if dev else "1", "idDest": "1" if emit["uf"] == dest["uf"] else "2",
        "cMunFG": emit["cmun"], "tpImp": "1", "tpEmis": k[34], "cDV": k[43], "tpAmb": "2",
        "finNFe": "4" if dev else "1", "indFinal": "1", "indPres": "9", "procEmi": "0",
        "verProc": "GeradorFicticio 1.0"})
    if chave_origem:
        _no(ide, "NFref", {"refNFe": chave_origem})

    _no(inf, "emit", {"CNPJ": _digitos(emit["cnpj"]), "xNome": emit["nome"], "enderEmit": _endereco(emit),
                      "IE": _digitos(emit["ie"]), "CRT": emit["crt"]})
    _no(inf, "dest", {"CNPJ": _digitos(dest["cnpj"]), "xNome": dest["nome"], "enderDest": _endereco(dest),
                      "indIEDest": "9"})

    for n, it in enumerate(r["itens"], 1):
        det = _no(inf, "det", nItem=str(n))
        qtd, unit = f"{it['qtd']:.4f}", _dinheiro(it["unit"])
        _no(det, "prod", {
            "cProd": it["cod"], "cEAN": "SEM GTIN", "xProd": it["desc"], "NCM": NCM[it["cod"]],
            "CFOP": cfop(dev, emit["uf"], dest["uf"]), "uCom": "UN", "qCom": qtd, "vUnCom": unit,
            "vProd": _dinheiro(it["total"]), "cEANTrib": "SEM GTIN", "uTrib": "UN", "qTrib": qtd,
            "vUnTrib": unit, "indTot": "1"})
        icms = {"ICMSSN102": {"orig": "0", "CSOSN": "102"}} if emit["crt"] == "1" else \
               {"ICMS40": {"orig": "0", "CST": "41"}}
        _no(det, "imposto", {"ICMS": icms})

    zerados = dict.fromkeys(("vBC", "vICMS", "vICMSDeson", "vFCP", "vBCST", "vST", "vFCPST", "vFCPSTRet"), "0.00")
    _no(inf, "total", {"ICMSTot": {
        **zerados, "vProd": _dinheiro(total),
        **dict.fromkeys(("vFrete", "vSeg", "vDesc", "vII", "vIPI", "vIPIDevol", "vPIS", "vCOFINS", "vOutro"), "0.00"),
        "vNF": _dinheiro(total)}})
    _no(inf, "transp", {"modFrete": "9"})

    if dev:
        _no(inf, "pag", {"detPag": {"tPag": "90", "vPag": "0.00"}})   # sem pagamento
    else:
        _no(inf, "cobr", {
            "fat": {"nFat": r["nf"], "vOrig": _dinheiro(total), "vDesc": "0.00", "vLiq": _dinheiro(total)},
            "dup": {"nDup": "001", "dVenc": _data(r["vencimento_impresso"]).isoformat(), "vDup": _dinheiro(total)}})
        _no(inf, "pag", {"detPag": {"indPag": "1", "tPag": "14", "vPag": _dinheiro(total)}})   # duplicata
    # o cancelamento nao aparece aqui: na NF-e de verdade ele so existe no XML do evento
    extra = "" if r["tipo"] == "CANCELADA" else r["info_complementar"]
    _no(inf, "infAdic", {"infCpl": f"{extra} {AVISO}".strip()})
    return raiz


def evento_cancelamento(r):
    """Elemento <evento> (110111) da nota cancelada."""
    k = r["chave_acesso"]
    raiz = ET.Element(f"{{{NS}}}evento", versao="1.00")
    inf = _no(raiz, "infEvento", {
        "cOrgao": k[:2], "tpAmb": "2", "CNPJ": k[6:20], "chNFe": k,
        "dhEvento": _hora(_data(r["cancelada_em"])), "tpEvento": "110111", "nSeqEvento": "1",
        "verEvento": "1.00"}, Id=f"ID110111{k}01")
    det = _no(inf, "detEvento", versao="1.00")
    _no(det, "descEvento", "Cancelamento")
    _no(det, "nProt", "0" * 15)   # nao houve autorizacao
    _no(det, "xJust", "Cancelamento fictício para massa de teste")
    return raiz


def gravar(raiz, caminho):
    ET.ElementTree(raiz).write(caminho, encoding="utf-8", xml_declaration=True)
