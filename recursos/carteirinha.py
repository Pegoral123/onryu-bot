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
MARGEM, DIREITA = 54, 1145  # DIREITA é onde o logo acaba
NITIDEZ = 3  # desenha o nick maior e reduz, pra letra não serrilhar

SEM_DESENHO = bytes(FONTE.getmask("\U0010FFFF"))


def limpar(texto):
    """Tira só o que a fonte não sabe desenhar, como emoji. No Discord o apelido fica inteiro."""
    texto = unicodedata.normalize("NFKC", texto)  # letra enfeitada vira letra comum
    return " ".join("".join(c for c in texto if bytes(FONTE.getmask(c)) != SEM_DESENHO).split())


def tamanho_que_cabe(texto, largura, maior):
    return min(maior, int(100 * largura / max(FONTE.getlength(texto), 1)))


def escrever(arte, x, base, texto, largura, maior, cor, menor=28, lado="l"):
    """lado: "l" começa em x, "r" termina em x."""
    while len(texto) > 1 and tamanho_que_cabe(texto, largura, maior) < menor:
        texto = texto.rstrip("…")[:-1].rstrip() + "…"
    fonte = FONTE.font_variant(size=tamanho_que_cabe(texto, largura, maior))
    ImageDraw.Draw(arte).text((x, base), texto, cor, font=fonte, anchor=lado + "s")


def escrever_nick(arte, nick, base, largura=None, esquerda=MARGEM, maior=152):
    """Do creme pro areia, letra por letra, com o corte na diagonal do letreiro do clã.

    Cada letra tem a própria camada: com o nick inteiro numa só, o desenho passava de 30 MB,
    e hospedagem grátis dá 100 MB pro bot todo.
    """
    tamanho = tamanho_que_cabe(nick, largura or arte.width - 2 * MARGEM, maior)
    fonte = FONTE.font_variant(size=tamanho * NITIDEZ)
    # Espaço vazio à esquerda da primeira letra: some, pra ela alinhar com o texto de baixo.
    tinta = fonte.getmask(nick[0]).getbbox() or (0,)
    vazio = fonte.getbbox(nick[0], anchor="ls")[0] + tinta[0]
    fins = [fonte.getlength(nick[:i + 1]) - vazio for i in range(len(nick))]
    # Passa entre duas letras, perto do fim, pra não atrapalhar a leitura.
    corte = min(fins[:-1], key=lambda x: abs(x - fins[-1] * 0.8)) if len(nick) > 3 else None
    chao, sobra = round(tamanho * 1.2), tamanho // 4

    for i, letra in enumerate(nick):
        avanco = fonte.getlength(letra)
        x = math.floor((fins[i] - avanco) / NITIDEZ) - sobra  # onde a camada desta letra começa na arte
        camada = Image.new("RGBA", ((math.ceil(avanco / NITIDEZ) + 2 * sobra) * NITIDEZ,
                                    round(chao * 1.4) * NITIDEZ), CREME + (0,))
        caneta = ImageDraw.Draw(camada)
        tom = i / max(len(nick) - 1, 1)
        cor = tuple(round(a + (b - a) * tom) for a, b in zip(CREME, AREIA))
        caneta.text((fins[i] - avanco - x * NITIDEZ, chao * NITIDEZ), letra, cor, font=fonte, anchor="ls")

        if corte is not None:
            fresta, meio = fonte.size * 0.05, chao * NITIDEZ - fonte.size * 0.37

            def faixa(inicio, fim):
                return [(corte - x * NITIDEZ + lado + (meio - y) * 0.57, y) for lado, y in
                        ((inicio, 0), (fim, 0), (fim, camada.height), (inicio, camada.height))]

            sombra = Image.new("L", camada.size)
            ImageDraw.Draw(sombra).polygon(faixa(fresta / 2, fresta * 3), 255)
            camada.paste(ImageEnhance.Brightness(camada).enhance(0.62), mask=sombra)
            caneta.polygon(faixa(-fresta / 2, fresta / 2), CREME + (0,))

        camada = camada.resize((camada.width // NITIDEZ, camada.height // NITIDEZ), Image.Resampling.LANCZOS)
        arte.paste(camada, (esquerda + x, base - chao), camada)


def olho(foto):
    """A arte com a foto dentro do olho. Sem foto, vai o olho original."""
    if not foto:
        return Image.open(IMAGENS / "carteirinha-sem-foto.png").convert("RGB")
    moldura = Image.open(IMAGENS / "carteirinha.png")
    arte = Image.new("RGB", moldura.size, AZUL)
    pessoa = ImageOps.fit(Image.open(io.BytesIO(foto)).convert("RGBA"), (FOTO_LADO, FOTO_LADO),
                          Image.Resampling.LANCZOS)
    arte.paste(pessoa, (FOTO_X, FOTO_Y), pessoa)
    arte.paste(moldura, mask=moldura)
    return arte


def desenhar(foto, nick, manda_bem, coluna):
    """foto: bytes da imagem, ou None. coluna: pares (rótulo, texto), de cima pra baixo, até 3.

    Devolve os bytes do PNG.
    """
    arte = olho(foto)
    escrever_nick(arte, nick, 652)
    escrever(arte, MARGEM, 716, "Manda bem em", 590, 27, OSSO, menor=0)
    escrever(arte, MARGEM, 764, manda_bem, arte.width - 2 * MARGEM, 41, AMARELO)
    for i, (rotulo, texto) in enumerate(coluna):  # embaixo do logo, alinhada pela direita dele
        base = 372 + 70 * i
        escrever(arte, DIREITA, base - 35, rotulo, 400, 21, OSSO, menor=0, lado="r")
        escrever(arte, DIREITA, base, texto, 400, 34, AMARELO, menor=20, lado="r")

    saida = io.BytesIO()
    arte.save(saida, "PNG")
    return saida.getvalue()


if __name__ == "__main__":
    destino = PASTA / "carteirinha-exemplo.png"
    destino.write_bytes(desenhar(None, "Teu nick aqui", "trocar tiro e fugir de carro", [
        ("ID no jogo", "10482736"), ("Anos de prisão", "41"), ("Horário", "de noite, depois das 20h")]))
    print(f"Pronto: {destino}")
