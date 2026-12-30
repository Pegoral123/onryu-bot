"""SOS: tão atacando a base de alguém. O bot chama quem tá online e abre uma call pra defender.

O aviso sai no #ação com @here, que só toca pra quem tá online. Quem marcou SOS em "Meus avisos" é chamado até
offline.
Não usa banco de dados: quem pediu e quem tá indo fica na mensagem.
"""
import asyncio
import re
from datetime import timedelta

import discord
from discord import app_commands, ui
from discord.ext import commands

import visual
from recursos.apresentacao import e_membro
from recursos.avisos import chamando
from recursos.comum import achar, agora, anotar, e_lideranca, limpo, quem_ta, separar_apelido
from recursos.ids import achar_ids

CANAL = "ação"
INDO = "Tão indo"
DE_NOVO = timedelta(minutes=5)  # clique repetido, no desespero, não chama todo mundo outra vez
VERMELHO = 0xE5484D
UM_CLIQUE_POR_VEZ = asyncio.Lock()

ultimos = {}  # id de quem pediu -> (quando, link)


async def chamar_defesa(interacao, onde):
    servidor, membro = interacao.guild, interacao.user
    canal = achar(servidor.text_channels, CANAL)
    if canal is None or not e_membro(membro):
        await interacao.response.send_message("O SOS é só pra quem já é do clã.", ephemeral=True)
        return
    quando, link = ultimos.get(membro.id, (None, None))
    if quando and agora() - quando < DE_NOVO:
        await interacao.response.send_message(f"Já chamei a galera agora há pouco: {link}", ephemeral=True)
        return
    await interacao.response.defer(ephemeral=True, thinking=True)

    nick = separar_apelido(membro)[0]
    calls = interacao.client.get_cog("Calls")
    call = await calls.abrir(membro, f"SOS {nick}")
    pedido = discord.Embed(title=f"SOS de {nick}", colour=VERMELHO, timestamp=agora(),
                           description=f"{membro.mention} tá precisando de defesa. {limpo(onde) if onde else ''}")
    pedido.add_field(name="Call", value=call.mention if call else "Não abriu, usa a Guerra")
    _, numero, _ = (await achar_ids(servidor, [membro]))[0]
    if numero:
        pedido.add_field(name="ID no jogo", value=f"```\n{numero}\n```")
    anotar(pedido, INDO, [])
    mensagem = await canal.send(embed=pedido, view=Pedido(), **chamando(servidor, "SOS", online=True))
    ultimos[membro.id] = agora(), mensagem.jump_url
    if call and membro.voice:
        await calls.levar(membro, call)
    await interacao.followup.send(f"Chamei a galera no {canal.mention}. "
                                  + (f"A call é a {call.mention}." if call else "A call não abriu, usa a Guerra."),
                                  ephemeral=True)


class Pedir(ui.Modal, title="SOS"):
    onde = ui.Label(text="O que tá rolando", description="Dá pra mandar vazio, se não der tempo.",
                    component=ui.TextInput(required=False, max_length=200, placeholder="Ex.: 4 caras na base do porto"))

    async def on_submit(self, interacao):
        await chamar_defesa(interacao, self.onde.component.value)


async def pedir(interacao):
    """O botão do menu. Abre um formulário pra um clique sem querer não chamar o clã inteiro."""
    await interacao.response.send_modal(Pedir())


class Pedido(ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    async def interaction_check(self, interacao):
        if e_membro(interacao.user):
            return True
        await interacao.response.send_message("Só quem já é do clã.", ephemeral=True)
        return False

    @ui.button(label="Tô indo", style=discord.ButtonStyle.success, custom_id="onryu:sos:indo")
    async def indo(self, interacao, botao):
        await interacao.response.defer()
        async with UM_CLIQUE_POR_VEZ:
            mensagem = await interacao.message.fetch()
            pedido, eu = mensagem.embeds[0], interacao.user.id
            gente = quem_ta(pedido, INDO)
            anotar(pedido, INDO, [p for p in gente if p != eu] if eu in gente else [*gente, eu])
            if mensagem.components:  # alguém pode ter resolvido enquanto isso
                await mensagem.edit(embed=pedido)

    @ui.button(label="Já resolveu", style=discord.ButtonStyle.secondary, custom_id="onryu:sos:resolveu")
    async def resolveu(self, interacao, botao):
        dono = re.search(r"<@!?([0-9]+)>", interacao.message.embeds[0].description)
        if int(dono[1]) != interacao.user.id and not e_lideranca(interacao.user):
            await interacao.response.send_message("Só quem pediu ou a liderança encerra.", ephemeral=True)
            return
        await interacao.response.defer()
        async with UM_CLIQUE_POR_VEZ:
            mensagem = await interacao.message.fetch()
            pedido = mensagem.embeds[0]
            pedido.title, pedido.colour = f"{pedido.title.removesuffix(': resolvido')}: resolvido", visual.VERDE
            await mensagem.edit(embed=pedido, view=None)
        ultimos.pop(int(dono[1]), None)


class Sos(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        self.bot.add_view(Pedido())  # os pedidos de antes de reiniciar continuam valendo

    @app_commands.command(description="Tão atacando tua base? Chama quem tá online e abre uma call")
    @app_commands.describe(onde="O que tá rolando. Só se der tempo")
    async def sos(self, interacao: discord.Interaction, onde: app_commands.Range[str, 1, 200] | None = None):
        await chamar_defesa(interacao, onde)


async def setup(bot):
    await bot.add_cog(Sos(bot))
