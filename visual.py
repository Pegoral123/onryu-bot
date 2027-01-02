"""A cara do servidor: monta a página de abertura de cada canal.

Página é uma mensagem do bot com a faixa do canal, o texto que está em textos/ e, se tiver, os botões.
Nas regras vai um selo por regra. Mudou um texto ou uma imagem? Abre o onryu.bat, que ele atualiza a página.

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
BOTAO_DA_FICHA, BOTAO_DO_ACEITE = "onryu:ficha", "onryu:aceito"
SEM_EMOJI = {"onryu_sim": "✅", "onryu_nao": "❌"}  # se o emoji do clã não existir no servidor
FORMATO = 1  # aumenta quando o jeito de montar muda, pra todas as páginas serem refeitas

# Os botões de cada página, uma linha por assunto: (texto, cor, emoji do clã, custom_id).
# Aqui é só o desenho. Quem responde é o recursos/, pelo custom_id.
COR = discord.ButtonStyle
CRIAR_CALL = ("Criar call", COR.primary, "onryu_fala", "onryu:menu:call")
EDITAR_CALL = ("Editar call", COR.secondary, "onryu_fala", "onryu:menu:editar")
MEUS_AVISOS = ("Meus avisos", COR.secondary, "onryu_alerta", "onryu:menu:avisos")
ABRIR_MENU = ("Abrir o menu", COR.secondary, "onryu_casa", "onryu:menu:abrir")
LI_E_ACEITO = ("Li e aceito", COR.success, "onryu_sim", BOTAO_DO_ACEITE)
BOTOES = {
    "ficha": {"": [("Preencher ficha", COR.success, "onryu_pessoa", BOTAO_DA_FICHA)]},
    "menu": {
        "Jogar": [("Bora", COR.success, "onryu_trio", "onryu:menu:bora"),
                  ("SOS", COR.danger, "onryu_escudo", "onryu:menu:sos"),
                  CRIAR_CALL, EDITAR_CALL],
        "Clã": [("Registrar venda", COR.secondary, "onryu_grana", "onryu:venda"),
                ("IDs", COR.secondary, "onryu_play", "onryu:menu:ids"),
                ("Ranking", COR.secondary, "onryu_coroa", "onryu:menu:ranking")],
        "Você": [("Minha ficha", COR.secondary, "onryu_pessoa", BOTAO_DA_FICHA), MEUS_AVISOS],
    },
    "lideranca": {"": [("Marcar reunião", COR.primary, "onryu_agenda", "onryu:menu:reuniao"),
                       ("Marcar wipe", COR.primary, "onryu_casa", "onryu:menu:wipe"),
                       ("Mexer no saldo", COR.secondary, "onryu_grana", "onryu:ajuste")]},
}


def arquivos_da_pagina(canal):
    return [IMAGENS / "faixas" / canal["faixa"],
            *(IMAGENS / "selos" / f"{selo}.png" for selo in canal.get("selos", []))]


def versao(canal):
    """Muda quando o texto, uma imagem, um botão ou o formato muda. Diz se a página precisa ser refeita."""
    conta = hashlib.sha256(str(FORMATO).encode())
    conta.update((PASTA / "textos" / canal["texto"]).read_bytes())
    for arquivo in arquivos_da_pagina(canal):
        conta.update(arquivo.read_bytes())
    if canal.get("botoes"):
        conta.update(repr(BOTOES[canal["botoes"]]).encode())
    return conta.hexdigest()[:16]


def desenhar_botao(botao, emojis):
    texto, cor, emoji, custom_id = botao
    return ui.Button(label=texto, style=cor, emoji=emojis.get(emoji), custom_id=custom_id)


def botoes_de(pagina, emojis):
    """As peças com os botões de uma página: o assunto, se tiver, e a linha dele."""
    for assunto, linha in BOTOES[pagina].items():
        if assunto:
            yield ui.TextDisplay(f"**{assunto}**")
        yield ui.ActionRow(*(desenhar_botao(botao, emojis) for botao in linha))


def montar_pagina(canal, texto, emojis, link_da_ficha):
    """emojis: os do servidor, por nome."""
    texto = re.sub(r":(onryu\w*):", lambda m: str(emojis.get(m[1]) or SEM_EMOJI.get(m[1], "")), texto)
    faixa = ui.MediaGallery(discord.MediaGalleryItem(
        f"attachment://{canal['faixa']}", description=f"Olho do Onryu Brasil, canal {canal['nome']}"))
    pagina = ui.LayoutView(timeout=None)
    pagina.stop()  # senão, mandada com o bot ligado, ela pega o clique e não responde nada

    if not canal.get("selos"):
        caixa = ui.Container(faixa, ui.TextDisplay(texto), accent_colour=AMARELO)
        if canal.get("botoes"):
            for peca in botoes_de(canal["botoes"], emojis):
                caixa.add_item(peca)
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


def so_os_botoes(pagina, emojis):
    """Os botões de uma página numa mensagem à parte, sem a faixa."""
    mensagem = ui.LayoutView(timeout=None)
    mensagem.stop()  # pelo mesmo motivo de cima
    return mensagem.add_item(ui.Container(*botoes_de(pagina, emojis), accent_colour=AMARELO))


def atalhos(emojis, *botoes):
    """Botões soltos embaixo de uma mensagem comum."""
    linha = ui.View(timeout=None)
    for botao in botoes:
        linha.add_item(desenhar_botao(botao, emojis))
    linha.stop()  # pelo mesmo motivo de cima
    return linha


def boas_vindas(membro, botao):
    """A caixa que chama quem acabou de entrar."""
    return ui.LayoutView(timeout=None).add_item(ui.Container(
        ui.Section(ui.TextDisplay(f"### Chegou gente!\n{membro.mention}, preenche a ficha pra galera te conhecer."),
                   accessory=ui.Thumbnail(membro.display_avatar.url)),
        ui.ActionRow(botao), accent_colour=AMARELO))
