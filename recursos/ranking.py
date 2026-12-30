"""/ranking: quem do clã tem mais anos de prisão, pelo que cada um pôs na ficha.

Quem tá em primeiro ganha o olho, com a foto dele dentro. O botão embaixo atualiza os anos de quem clicar,
na ficha e no próprio ranking.
"""
import asyncio
import io
import logging

import discord
from discord import app_commands, ui
from discord.ext import commands

from recursos.apresentacao import ANOS, CANAL, UMA_POR_VEZ, e_membro, fichas, foto_de, ler_anos, mudar_anos
from recursos.carteirinha import (AMARELO, CREME, DIREITA, FUNDO, MARGEM, OSSO, Image, ImageDraw, escrever,
                                  escrever_nick, limpar, olho)
from recursos.comum import achar, com_ponto, valor

NA_IMAGEM = 10
CORES = {2: (46, 184, 103), 3: (124, 151, 255)}  # verde e azul da bandeira. O primeiro já é o amarelo do olho
COLUNA = 640  # onde começa a lista, à direita do olho

log = logging.getLogger("onryu")


async def classificar(servidor):
    """[(posição, nick, anos, membro)], de quem tem mais pra quem tem menos. Empate divide a posição."""
    canal, linhas = achar(servidor.text_channels, CANAL), []
    for quem, mensagem in (await fichas(canal)).items() if canal else ():
        ficha, membro = mensagem.embeds[0], servidor.get_member(quem)
        anos = ler_anos(valor(ficha, ANOS) or "")
        if membro and e_membro(membro) and anos is not None:
            linhas.append((ficha.title, anos, membro))
    linhas.sort(key=lambda linha: (-linha[1], linha[0].lower()))
    todos = [anos for _, anos, _ in linhas]
    return [(todos.index(anos) + 1, nick, anos, membro) for nick, anos, membro in linhas]


def desenhar_ranking(foto, linhas):
    """linhas: até 10 (posição, nick, anos), já em texto. foto: a de quem tá em primeiro, ou None."""
    fundo = olho(foto)
    ImageDraw.Draw(fundo).rectangle((860, 190, 1199, 320), fill=FUNDO)  # tira o logo, que cairia em cima da lista
    arte = Image.new("RGB", (1200, 720), FUNDO)
    arte.paste(fundo.crop((0, 0, 1200, 532)).resize((900, 399), Image.Resampling.LANCZOS), (0, 0))

    _, nick, anos = linhas[0]
    escrever(arte, MARGEM, 462, "Em primeiro", 540, 27, OSSO, menor=0)
    escrever_nick(arte, nick, 588, 540)
    escrever(arte, MARGEM, 664, f"{anos} ano" + "s" * (anos != "1"), 540, 41, AMARELO)

    escrever(arte, COLUNA, 92, "Ficha suja", 506, 60, CREME)
    escrever(arte, DIREITA, 140, ANOS, 300, 20, OSSO, menor=0, lado="r")
    for i, (posicao, nick, anos) in enumerate(linhas[1:]):
        base = 192 + 57 * i
        escrever(arte, COLUNA, base, str(posicao), 60, 32, CORES.get(posicao, OSSO), menor=0)
        escrever(arte, COLUNA + 78, base, nick, 285, 32, CREME, menor=20)
        escrever(arte, DIREITA, base, anos, 130, 32, AMARELO, menor=0, lado="r")

    saida = io.BytesIO()
    arte.save(saida, "PNG")
    return saida.getvalue()


async def montar_ranking(servidor):
    """O texto e os arquivos da mensagem, e a classificação inteira."""
    lista = await classificar(servidor)
    if not lista:
        return "Ninguém pôs os anos de prisão na ficha ainda. Clica no botão e começa.", [], lista
    arquivos, resto = [], lista[NA_IMAGEM:]
    try:
        foto = await foto_de(lista[0][3])
        linhas = [(posicao, limpar(nick) or limpar(membro.name) or "?", com_ponto(anos))
                  for posicao, nick, anos, membro in lista[:NA_IMAGEM]]
        async with UMA_POR_VEZ:
            imagem = await asyncio.to_thread(desenhar_ranking, foto, linhas)
        arquivos = [discord.File(io.BytesIO(imagem), "ranking.png", description="Ranking de anos de prisão do clã")]
    except Exception:
        log.exception("Não consegui desenhar o ranking")
        resto = lista  # sem imagem, vai todo mundo em texto
    texto = ", ".join(f"{posicao}. {discord.utils.escape_markdown(nick)} ({com_ponto(anos)})"
                      for posicao, nick, anos, _ in resto)
    return f"-# {texto}"[:2000] if texto else None, arquivos, lista


# ---------------------------------------------------------------- atualizar os próprios anos
class MeusAnos(ui.Modal, title="Meus anos de prisão"):
    anos = ui.Label(text=ANOS, component=ui.TextInput(max_length=15, placeholder="Ex.: 41"),
                    description="Quantos você tem hoje no jogo. Só o número.")

    async def on_submit(self, interacao):
        anos = ler_anos(self.anos.component.value)
        if anos is None:
            await interacao.response.send_message("Põe só o número, tipo 41.", ephemeral=True)
            return
        await interacao.response.defer()
        membro, canal = interacao.user, achar(interacao.guild.text_channels, CANAL)
        ficha = (await fichas(canal)).get(membro.id) if canal else None
        if ficha is None:
            onde = canal.mention if canal else f"#{CANAL}"
            await interacao.followup.send(f"Você ainda não tem ficha. Preenche no {onde}, que os anos vão junto.",
                                          ephemeral=True)
            return
        await mudar_anos(membro, ficha, anos)
        texto, arquivos, lista = await montar_ranking(interacao.guild)
        await interacao.edit_original_response(content=texto, attachments=arquivos)
        posicao = next((posicao for posicao, _, _, quem in lista if quem.id == membro.id), None)
        fim = f"Você tá em {posicao}º no ranking." if posicao else "Você entra no ranking quando virar Lutador."
        await interacao.followup.send(f"Anotado: {com_ponto(anos)}. {fim}", ephemeral=True)


class BotaoDosAnos(ui.Button):
    def __init__(self):
        super().__init__(label="Atualizar meus anos", style=discord.ButtonStyle.primary, custom_id="onryu:anos")

    async def callback(self, interacao):
        await interacao.response.send_modal(MeusAnos())


def botao():
    return ui.View(timeout=None).add_item(BotaoDosAnos())


async def mostrar(interacao, so_pra_quem_pediu=True):
    """O /ranking manda no canal, pra todo mundo ver. O botão do menu mostra só pra quem clicou."""
    await interacao.response.defer(ephemeral=so_pra_quem_pediu, thinking=True)
    texto, arquivos, _ = await montar_ranking(interacao.guild)
    await interacao.followup.send(texto or "", files=arquivos, view=botao(), ephemeral=so_pra_quem_pediu)


class Ranking(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        self.bot.add_view(botao())  # os botões de rankings antigos continuam valendo depois de reiniciar

    @app_commands.command(description="Quem do clã tem mais anos de prisão")
    async def ranking(self, interacao: discord.Interaction):
        await mostrar(interacao, so_pra_quem_pediu=False)


async def setup(bot):
    await bot.add_cog(Ranking(bot))


if __name__ == "__main__":  # python -m recursos.ranking faz um de exemplo
    exemplo = [(1, "Teu nick", "1.204"), (2, "Fulano", "987"), (3, "Beltrano", "812"), (4, "Sicrano", "41")]
    with open("ranking-exemplo.png", "wb") as arquivo:
        arquivo.write(desenhar_ranking(None, exemplo))
    print("Pronto: ranking-exemplo.png")
