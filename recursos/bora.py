"""/bora: junta um trio. Fechou 3, sai o ID de cada um e nasce a call.

O convite vai pro #geral, chama quem marcou Bora em "Meus avisos" e some sozinho em 1 hora.
Não usa banco de dados: quem tá dentro é quem aparece na mensagem.
"""
import asyncio
import contextlib
from datetime import timedelta

import discord
from discord import app_commands, ui
from discord.ext import commands

import visual
from recursos.apresentacao import e_membro
from recursos.avisos import chamando
from recursos.calls import ESPERA
from recursos.comum import achar, anotar, limpo, quem_ta, separar_apelido, tem_botao
from recursos.ids import achar_ids, em_caixa

CANAL = "geral"
VAGAS = 3  # é o que cabe num grupo do jogo
VALE = timedelta(hours=1)
DENTRO = "Já tão dentro"
UM_CLIQUE_POR_VEZ = asyncio.Lock()  # dois cliques juntos leriam a mesma lista


def convite(servidor, gente, recado):
    faltam = VAGAS - len(gente)
    nick = separar_apelido(servidor.get_member(gente[0]))[0]
    aviso = discord.Embed(title=f"{nick} quer jogar, {'faltam' if faltam > 1 else 'falta'} {faltam}",
                          description=recado, colour=visual.VERDE)
    anotar(aviso, DENTRO, gente)
    return aviso.set_footer(text="Some em 1 hora. Quer ser chamado nos próximos? /menu > Meus avisos")


def venceu(mensagem):
    return discord.utils.utcnow() - mensagem.created_at > VALE


async def apagar(mensagem):
    with contextlib.suppress(discord.NotFound):  # venceu ou alguém apagou no mesmo instante
        await mensagem.delete()


async def convidar(interacao, recado=None):
    servidor, membro = interacao.guild, interacao.user
    canal = achar(servidor.text_channels, CANAL)
    if canal is None or not e_membro(membro):
        await interacao.response.send_message("O Bora é só pra quem já é do clã.", ephemeral=True)
        return
    await interacao.response.defer(ephemeral=True, thinking=True)
    async for mensagem in canal.history(limit=50):
        if mensagem.author.id != servidor.me.id or not tem_botao(mensagem, Convite.ENTRAR):
            continue
        if venceu(mensagem):  # sobrou de antes do bot reiniciar
            await apagar(mensagem)
        elif membro.id in quem_ta(mensagem.embeds[0], DENTRO):
            await interacao.followup.send(f"Você já tá num que tem vaga: {mensagem.jump_url}", ephemeral=True)
            return
    await canal.send(embed=convite(servidor, [membro.id], recado), view=Convite(), **chamando(servidor, "Bora"),
                     delete_after=VALE.total_seconds())
    await interacao.followup.send(f"Chamei no {canal.mention}. Fechou {VAGAS}, eu mando os IDs e abro a call.",
                                  ephemeral=True)


async def fechar(interacao, gente):
    """O trio fechou: chama os três com o ID de cada um e a call pronta."""
    servidor = interacao.guild
    dono = servidor.get_member(gente[0])
    call = await interacao.client.get_cog("Calls").abrir(dono, f"Trio de {separar_apelido(dono)[0]}", VAGAS)
    onde = (f"A call é a {call.mention}, e ela espera vocês por {ESPERA} minutos." if call else
            "A call não abriu, então usa uma das de trio.")
    lista = await achar_ids(servidor, [servidor.get_member(pessoa) for pessoa in gente])
    await interacao.channel.send(
        f"Trio fechado: {' '.join(f'<@{pessoa}>' for pessoa in gente)}. {onde}\n"
        + "".join(em_caixa(nick, numero) if numero else f"**{limpo(nick)}** ainda não pôs o ID na ficha.\n"
                  for nick, numero, _ in lista))


class Convite(ui.View):
    ENTRAR = "onryu:bora:entrar"

    def __init__(self):
        super().__init__(timeout=None)

    async def interaction_check(self, interacao):
        if e_membro(interacao.user):
            return True
        await interacao.response.send_message("O Bora é só pra quem já é do clã.", ephemeral=True)
        return False

    async def mudar(self, interacao, entrou):
        await interacao.response.defer()
        eu, servidor = interacao.user.id, interacao.guild
        async with UM_CLIQUE_POR_VEZ:
            try:
                mensagem = await interacao.message.fetch()
            except discord.NotFound:
                await interacao.followup.send("Esse já fechou. Abre outro com `/bora`.", ephemeral=True)
                return
            antes = quem_ta(mensagem.embeds[0], DENTRO)
            gente = [p for p in antes if p != eu and servidor.get_member(p)]  # quem saiu do servidor não conta
            if entrou:
                gente.append(eu)
            if venceu(mensagem):
                await apagar(mensagem)
                await interacao.followup.send("Esse já passou da hora. Abre outro com `/bora`.", ephemeral=True)
            elif (eu in antes) == entrou:
                resposta = "Você já tá dentro." if entrou else "Você nem tava nesse."
                await interacao.followup.send(resposta, ephemeral=True)
            elif len(gente) == VAGAS:
                await apagar(mensagem)
                await fechar(interacao, gente)
            elif gente:
                await mensagem.edit(embed=convite(servidor, gente, mensagem.embeds[0].description))
            else:
                await apagar(mensagem)

    @ui.button(label="Bora", style=discord.ButtonStyle.success, custom_id=ENTRAR)
    async def entrar(self, interacao, botao):
        await self.mudar(interacao, True)

    @ui.button(label="Não vou mais", style=discord.ButtonStyle.secondary, custom_id="onryu:bora:sair")
    async def sair(self, interacao, botao):
        await self.mudar(interacao, False)


class Bora(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        self.bot.add_view(Convite())  # os convites de antes de reiniciar continuam valendo

    @app_commands.command(description="Chama gente pra fechar um trio. Fechou, eu mando os IDs e abro a call")
    @app_commands.describe(recado="Pra quê, ou que horas. Só se quiser")
    async def bora(self, interacao: discord.Interaction, recado: app_commands.Range[str, 1, 200] | None = None):
        await convidar(interacao, recado)


async def setup(bot):
    await bot.add_cog(Bora(bot))
