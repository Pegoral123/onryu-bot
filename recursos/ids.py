"""/ids: o ID no jogo de quem tá na call com você, pronto pra copiar e chamar pro grupo.

O ID vem do apelido, onde a ficha põe. Quem não tem ele lá, como o dono do servidor, é procurado nas fichas.
"""
import re

import discord
from discord import app_commands
from discord.ext import commands

from recursos.apresentacao import CANAL, ID, valor
from recursos.comum import achar, separar_apelido

POR_MENSAGEM = 15  # cabe folgado nas 2000 letras do Discord


async def ids_das_fichas(canal):
    """{id da pessoa no Discord: ID no jogo}, das fichas que o bot postou no canal."""
    achados = {}
    async for mensagem in canal.history(limit=300):
        if mensagem.author.id != canal.guild.me.id or not mensagem.embeds:
            continue
        ficha = mensagem.embeds[0]
        dono, numero = re.match(r"<@!?(\d+)>", ficha.description or ""), valor(ficha, ID)
        if dono and numero:
            achados.setdefault(int(dono[1]), numero.strip("`"))  # vale a mais nova
    return achados


class Ids(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_servidor_pronto(self):
        for servidor in self.bot.guilds:  # registrado no servidor, o comando aparece na hora
            self.bot.tree.copy_global_to(guild=servidor)
            try:
                await self.bot.tree.sync(guild=servidor)
            except discord.HTTPException as erro:
                print(f"O /ids não entrou em {servidor.name} ({erro}). O resto do bot funciona.")

    @app_commands.command(description="Mostra o ID no jogo de quem tá na call com você, pronto pra copiar")
    @app_commands.describe(pessoa="Só o de uma pessoa, mesmo que ela não esteja na call")
    async def ids(self, interacao: discord.Interaction, pessoa: discord.Member | None = None):
        call = interacao.user.voice and interacao.user.voice.channel
        if pessoa is None and call is None:
            await interacao.response.send_message("Entra numa call primeiro, ou escolhe a pessoa no comando.",
                                                  ephemeral=True)
            return
        gente = [pessoa] if pessoa else [m for m in call.members if not m.bot and m != interacao.user]
        if not gente:
            await interacao.response.send_message("Só tem você na call.", ephemeral=True)
            return
        await interacao.response.defer(ephemeral=True)

        lista = [(*separar_apelido(membro), membro.id) for membro in gente]
        canal = achar(interacao.guild.text_channels, CANAL)
        if canal and not all(numero for _, numero, _ in lista):
            fichas = await ids_das_fichas(canal)
            lista = [(nick, numero or fichas.get(quem), quem) for nick, numero, quem in lista]
        lista.sort(key=lambda item: item[0].lower())
        com_id = [f"**{discord.utils.escape_markdown(nick)}**\n```\n{numero}\n```" for nick, numero, _ in lista if numero]
        sem_id = [discord.utils.escape_markdown(nick) for nick, numero, _ in lista if not numero]
        for i in range(0, len(com_id), POR_MENSAGEM):
            await interacao.followup.send("".join(com_id[i:i + POR_MENSAGEM]), ephemeral=True)
        if sem_id:
            await interacao.followup.send(f"Ainda sem ID na ficha: {', '.join(sem_id)}."[:2000], ephemeral=True)


async def setup(bot):
    await bot.add_cog(Ids(bot))
