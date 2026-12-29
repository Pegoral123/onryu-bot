"""A cara do servidor: monta a página de abertura de cada canal.

Página é uma mensagem do bot com a faixa do canal, o texto que está em textos/ e, nas regras,
um selo por regra. Mudou um texto ou uma imagem? Abre o onryu.bat, que ele atualiza a página.

Aqui só se monta a mensagem. Quem decide quando mandar ou atualizar é o montar.py.
"""
import hashlib
import re
from pathlib import Path

import discord
from discord import ui

PASTA = Path(__file__).parent
IMAGENS = PASTA / "imagens"
AMARELO, VERDE, AZUL = 0xFFC20E, 0x2EB867, 0x5B78F0  # as cores da bandeira, clareadas pro tema escuro
BOTAO_DA_FICHA = "onryu:ficha"
SEM_EMOJI = {"onryu_sim": "✅", "onryu_nao": "❌"}  # se o emoji do clã não existir no servidor
FORMATO = 1  # aumenta quando o jeito de montar muda, pra todas as páginas serem refeitas


def arquivos_da_pagina(canal):
    return [IMAGENS / "faixas" / canal["faixa"],
            *(IMAGENS / "selos" / f"{selo}.png" for selo in canal.get("selos", []))]


def versao(canal):
    """Muda quando o texto, uma imagem ou o formato muda. Diz se a página precisa ser refeita."""
    conta = hashlib.sha256(str(FORMATO).encode())
    conta.update((PASTA / "textos" / canal["texto"]).read_bytes())
    for arquivo in arquivos_da_pagina(canal):
        conta.update(arquivo.read_bytes())
    return conta.hexdigest()[:16]


def botao_da_ficha(emojis):
    return ui.Button(label="Preencher ficha", style=discord.ButtonStyle.success,
                     custom_id=BOTAO_DA_FICHA, emoji=emojis.get("onryu_pessoa"))


def montar_pagina(canal, texto, emojis, link_da_ficha):
    """emojis: os do servidor, por nome.

    O botão da página é só o desenho: quem responde é o BotaoDaFicha, do recursos/apresentacao.py.
    """
    texto = re.sub(r":(onryu\w*):", lambda m: str(emojis.get(m[1]) or SEM_EMOJI.get(m[1], "")), texto)
    faixa = ui.MediaGallery(discord.MediaGalleryItem(
        f"attachment://{canal['faixa']}", description=f"Olho do Onryu Brasil, canal {canal['nome']}"))
    pagina = ui.LayoutView(timeout=None)
    pagina.stop()  # senão, mandada com o bot ligado, ela pega o clique e não responde nada

    if not canal.get("selos"):
        caixa = ui.Container(faixa, ui.TextDisplay(texto), accent_colour=AMARELO)
        if canal.get("ficha"):
            caixa.add_item(ui.ActionRow(botao_da_ficha(emojis)))
        return pagina.add_item(caixa)

    # Regras: a abertura solta e depois uma caixa por regra, com o selo dela.
    abertura, *regras = texto.split("\n### ")
    pagina.add_item(faixa).add_item(ui.TextDisplay(abertura))
    for i, regra in enumerate(regras):
        corpo = ui.TextDisplay("### " + regra.strip())
        if i < len(canal["selos"]):
            corpo = ui.Section(corpo, accessory=ui.Thumbnail(f"attachment://{canal['selos'][i]}.png"))
        pagina.add_item(ui.Container(corpo, accent_colour=(AMARELO, VERDE, AZUL)[i % 3]))
    return pagina.add_item(ui.ActionRow(ui.Button(label="Já li, quero fazer minha ficha", url=link_da_ficha)))


def boas_vindas(membro, botao):
    """A caixa que chama quem acabou de entrar."""
    return ui.LayoutView(timeout=None).add_item(ui.Container(
        ui.Section(ui.TextDisplay(f"### Chegou gente!\n{membro.mention}, preenche a ficha pra galera te conhecer."),
                   accessory=ui.Thumbnail(membro.display_avatar.url)),
        ui.ActionRow(botao), accent_colour=AMARELO))
