"""Desenha a carteirinha do clã: a foto da pessoa dentro do olho da Onryu.

imagens/carteirinha.png tem um buraco no olho: a foto entra por baixo dela.
Quem não tem foto sai com o olho original (carteirinha-sem-foto.png).

Pra ver uma de exemplo sem ligar o bot: python -m recursos.carteirinha
"""
import io
import math
import unicodedata
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFont, ImageOps

PASTA = Path(__file__).parent.parent
IMAGENS = PASTA / "imagens"
FONTE = ImageFont.truetype(PASTA / "fontes" / "DelaGothicOne-Regular.ttf", 100,
                           layout_engine=ImageFont.Layout.BASIC)

FUNDO, AZUL = (5, 7, 6), (10, 20, 67)
CREME, AREIA = (239, 228, 202), (186, 175, 149)
AMARELO, OSSO = (255, 194, 14), (160, 151, 128)

FOTO_X, FOTO_Y, FOTO_LADO = 226, 96, 295  # onde fica o buraco do olho
MARGEM = 54
NITIDEZ = 3  # desenha o nick maior e reduz, pra letra não serrilhar

SEM_DESENHO = bytes(FONTE.getmask("\U0010FFFF"))


def limpar(texto):
    """Tira só o que a fonte não sabe desenhar, como emoji. No Discord o apelido fica inteiro."""
    texto = unicodedata.normalize("NFKC", texto)  # letra enfeitada vira letra comum
    return " ".join("".join(c for c in texto if bytes(FONTE.getmask(c)) != SEM_DESENHO).split())


def tamanho_que_cabe(texto, largura, maior):
    return min(maior, int(100 * largura / max(FONTE.getlength(texto), 1)))


def escrever(arte, x, base, texto, largura, maior, cor, menor=28):
    while len(texto) > 1 and tamanho_que_cabe(texto, largura, maior) < menor:
        texto = texto.rstrip("…")[:-1].rstrip() + "…"
    fonte = FONTE.font_variant(size=tamanho_que_cabe(texto, largura, maior))
    ImageDraw.Draw(arte).text((x, base), texto, cor, font=fonte, anchor="ls")


def escrever_nick(arte, nick, base):
    """Do creme pro areia, letra por letra, com o corte na diagonal do letreiro do clã."""
    tamanho = tamanho_que_cabe(nick, arte.width - 2 * MARGEM, 152)
    fonte = FONTE.font_variant(size=tamanho * NITIDEZ)
    # Espaço vazio à esquerda da primeira letra: some, pra ela alinhar com o texto de baixo.
    tinta = fonte.getmask(nick[0]).getbbox() or (0,)
    esquerda = fonte.getbbox(nick[0], anchor="ls")[0] + tinta[0]
    largura = math.ceil(fonte.getlength(nick)) - min(esquerda, 0)
    chao = round(tamanho * 1.2 * NITIDEZ)
    camada = Image.new("RGBA", (largura, round(chao * 1.4)), CREME + (0,))
    caneta = ImageDraw.Draw(camada)
    fins = [fonte.getlength(nick[:i + 1]) for i in range(len(nick))]
    for i, letra in enumerate(nick):
        tom = i / max(len(nick) - 1, 1)
        cor = tuple(round(a + (b - a) * tom) for a, b in zip(CREME, AREIA))
        caneta.text((fins[i] - fonte.getlength(letra) - esquerda, chao), letra, cor, font=fonte, anchor="ls")

    if len(nick) > 3:
        # Passa entre duas letras, perto do fim, pra não atrapalhar a leitura.
        centro = min(fins[:-1], key=lambda x: abs(x - largura * 0.8)) - esquerda
        fresta, meio = fonte.size * 0.05, chao - fonte.size * 0.37

        def faixa(inicio, fim):
            return [(centro + x + (meio - y) * 0.57, y) for x, y in
                    ((inicio, 0), (fim, 0), (fim, camada.height), (inicio, camada.height))]

        sombra = Image.new("L", camada.size)
        ImageDraw.Draw(sombra).polygon(faixa(fresta / 2, fresta * 3), 255)
        camada.paste(ImageEnhance.Brightness(camada).enhance(0.62), mask=sombra)
        caneta.polygon(faixa(-fresta / 2, fresta / 2), CREME + (0,))

    camada = camada.resize((camada.width // NITIDEZ, camada.height // NITIDEZ), Image.Resampling.LANCZOS)
    arte.paste(camada, (MARGEM, base - chao // NITIDEZ), camada)


def desenhar(foto, nick, manda_bem, quem_chamou):
    """foto: bytes da imagem, ou None. Devolve os bytes do PNG."""
    if foto:
        moldura = Image.open(IMAGENS / "carteirinha.png")
        arte = Image.new("RGB", moldura.size, AZUL)
        pessoa = ImageOps.fit(Image.open(io.BytesIO(foto)).convert("RGBA"), (FOTO_LADO, FOTO_LADO),
                              Image.Resampling.LANCZOS)
        arte.paste(pessoa, (FOTO_X, FOTO_Y), pessoa)
        arte.paste(moldura, mask=moldura)
    else:
        arte = Image.open(IMAGENS / "carteirinha-sem-foto.png").convert("RGB")

    escrever_nick(arte, nick, 652)
    for x, largura, rotulo, texto in ((MARGEM, 590, "Manda bem em", manda_bem),
                                      (700, 446, "Quem chamou", quem_chamou)):
        escrever(arte, x, 716, rotulo, largura, 27, OSSO, menor=0)
        escrever(arte, x, 764, texto, largura, 41, AMARELO)

    saida = io.BytesIO()
    arte.save(saida, "PNG")
    return saida.getvalue()


if __name__ == "__main__":
    destino = PASTA / "carteirinha-exemplo.png"
    destino.write_bytes(desenhar(None, "Teu nick aqui", "Banco e Tiro", "Quem te chamou"))
    print(f"Pronto: {destino}")
