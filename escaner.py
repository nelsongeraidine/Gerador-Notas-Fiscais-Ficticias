# -*- coding: utf-8 -*-
"""
Simula um documento impresso e escaneado: troca cada pagina do PDF por uma imagem em tons de cinza,
sem texto selecionavel, levemente torta, com sombra, sujeira, ruido e compressao JPEG.
"""
import io
import random

from PIL import Image, ImageChops, ImageDraw, ImageFilter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

DPI = 300
PAPEL = 250   # tom do papel, de 0 (preto) a 255 (branco)


def _envelhecer(img, r):
    """Aplica os defeitos de scanner. `r` e um random.Random: a mesma semente repete o resultado."""
    larg, alt = img.size
    # impressao desbotada sobre papel que nao e branco puro
    img = img.point(lambda v: 35 + v * (PAPEL - 35) // 255)

    sujeira = ImageDraw.Draw(img)
    for _ in range(r.randint(25, 70)):
        x, y, raio = r.randrange(larg), r.randrange(alt), r.choice((0, 0, 1, 1, 2))
        sujeira.ellipse((x, y, x + raio, y + raio), fill=r.randint(90, 190))

    angulo = r.choice((-1, 1)) * r.uniform(0.4, 1.6)
    img = img.rotate(angulo, resample=Image.Resampling.BICUBIC, fillcolor=PAPEL)
    img = img.filter(ImageFilter.GaussianBlur(r.uniform(0.4, 0.7)))

    # sombra suave numa das laterais, como a da tampa mal fechada
    sombra = Image.linear_gradient("L").rotate(r.choice((90, 270))).resize(img.size)
    img = ImageChops.multiply(img, sombra.point(lambda v: 237 + v * 18 // 255))

    ruido = Image.frombytes("L", img.size, r.randbytes(larg * alt))
    return Image.blend(img, ruido, 0.06)


def escanear(caminho, semente):
    """Substitui o PDF em `caminho` pela versao escaneada, com o mesmo numero de paginas."""
    try:
        import pypdfium2
    except ImportError:
        raise SystemExit("[ERRO] Os PDFs escaneados precisam do pypdfium2: python -m pip install pypdfium2\n"
                         "  (ou rode com --escaneados 0 para gerar todos com texto)")
    r = random.Random(f"scan:{semente}")
    pdf = pypdfium2.PdfDocument(caminho)
    try:
        paginas = [(p.get_size(), p.render(scale=DPI / 72, grayscale=True).to_pil().convert("L")) for p in pdf]
    finally:
        pdf.close()

    c = canvas.Canvas(caminho)
    for (larg, alt), img in paginas:
        jpeg = io.BytesIO()
        _envelhecer(img, r).save(jpeg, "JPEG", quality=r.randint(50, 70), dpi=(DPI, DPI))
        jpeg.seek(0)
        c.setPageSize((larg, alt))
        c.drawImage(ImageReader(jpeg), 0, 0, larg, alt)
        c.showPage()
    c.save()
