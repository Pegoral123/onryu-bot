"""/ids: o ID no jogo do pessoal, pra copiar e chamar pro grupo.

Primeiro vem quem tá na call com você, um ID por caixa, porque caixa tem botão de copiar. Depois, o clã todo.
O ID vem do apelido, onde a ficha põe. Quem não tem ele lá, como o dono do servidor, é procurado nas fichas.
"""
import discord
from discord import app_commands
from discord.ext import commands

from recursos.apresentacao import CANAL, ID, e_membro, fichas, valor
from recursos.comum import achar, separar_apelido

CAIXAS, LINHAS = 15, 30  # quantos cabem folgado nas 2000 letras de uma mensagem


def limpo(texto):
    return discord.utils.escape_markdown(texto)


def em_partes(itens, tamanho):
    return [itens[i:i + tamanho] for i in range(0, len(itens), tamanho)]


async def achar_ids(servidor, gente):
    """[(nick, ID ou None, membro)], em ordem alfabética."""
    lista = [(*separar_apelido(membro), membro) for membro in gente]
    canal = achar(servidor.text_channels, CANAL)
    if canal and not all(numero for _, numero, _ in lista):
        achadas = {quem: (valor(m.embeds[0], ID) or "").strip("`") for quem, m in (await fichas(canal)).items()}
        lista = [(nick, numero or achadas.get(membro.id) or None, membro) for nick, numero, membro in lista]
    return sorted(lista, key=lambda item: item[0].lower())


class Ids(commands.Cog):
    @app_commands.command(description="Mostra o ID no jogo do pessoal, pronto pra copiar e convidar")
    @app_commands.describe(pessoa="Só o de uma pessoa")
    async def ids(self, interacao: discord.Interaction, pessoa: discord.Member | None = None):
        await interacao.response.defer(ephemeral=True)
        gente = [pessoa] if pessoa else [m for m in interacao.guild.members if not m.bot]
        lista = await achar_ids(interacao.guild, gente)
        call = interacao.user.voice and interacao.user.voice.channel
        perto = {m.id for m in call.members if m != interacao.user} if call else set()

        caixas = [f"**{limpo(nick)}**\n```\n{numero}\n```" for nick, numero, m in lista
                  if numero and (pessoa or m.id in perto)]
        tabela = [(nick.replace("`", "'"), numero) for nick, numero, m in lista
                  if numero and not pessoa and m.id not in perto]
        faltam = [limpo(nick) for nick, numero, m in lista if not numero and (pessoa or e_membro(m))]

        mensagens = []
        for i, parte in enumerate(em_partes(caixas, CAIXAS)):
            mensagens.append(("" if pessoa or i else "### Na tua call\n") + "".join(parte))
        largura = max((len(nick) for nick, _ in tabela), default=0)
        for i, parte in enumerate(em_partes(tabela, LINHAS)):
            titulo = "" if i else "### Resto do clã\n" if caixas else "### IDs do clã\n"
            mensagens.append(titulo + "```\n" + "\n".join(f"{nick:<{largura}}  {n}" for nick, n in parte) + "\n```")
        if faltam:
            mais = f" e mais {len(faltam) - LINHAS}" if len(faltam) > LINHAS else ""
            mensagens.append(f"Ainda sem ID na ficha: {', '.join(faltam[:LINHAS])}{mais}.")
        for mensagem in mensagens or ["Ninguém pôs o ID na ficha ainda."]:
            await interacao.followup.send(mensagem, ephemeral=True)


async def setup(bot):
    await bot.add_cog(Ids())
