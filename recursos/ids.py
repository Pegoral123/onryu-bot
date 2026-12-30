"""O ID no jogo do pessoal, pra copiar e chamar pro grupo.

/ids: primeiro vem quem tá na call com você, um ID por caixa, porque caixa tem botão de copiar. Depois, o clã todo.
Botão direito na pessoa > Apps > Ver ficha: o ID e a carteirinha dela.
O ID vem do apelido, onde a ficha põe. Quem não tem ele lá, como o dono do servidor, é procurado nas fichas.
"""
import discord
from discord import app_commands
from discord.ext import commands

from recursos.apresentacao import CANAL, ID, e_membro, fichas
from recursos.comum import achar, limpo, separar_apelido, valor

CAIXAS, LINHAS = 15, 30  # quantos cabem folgado nas 2000 letras de uma mensagem


def em_partes(itens, tamanho):
    return [itens[i:i + tamanho] for i in range(0, len(itens), tamanho)]


def em_caixa(nick, numero):
    return f"**{limpo(nick)}**\n```\n{numero}\n```"


async def achar_ids(servidor, gente):
    """[(nick, ID ou None, membro)], em ordem alfabética."""
    lista = [(*separar_apelido(membro), membro) for membro in gente]
    canal = achar(servidor.text_channels, CANAL)
    if canal and not all(numero for _, numero, _ in lista):
        achadas = {quem: (valor(m.embeds[0], ID) or "").strip("`") for quem, m in (await fichas(canal)).items()}
        lista = [(nick, numero or achadas.get(membro.id) or None, membro) for nick, numero, membro in lista]
    return sorted(lista, key=lambda item: item[0].lower())


async def mostrar(interacao, pessoa=None):
    """A lista, só pra quem pediu."""
    await interacao.response.defer(ephemeral=True, thinking=True)
    gente = [pessoa] if pessoa else [m for m in interacao.guild.members if not m.bot]
    lista = await achar_ids(interacao.guild, gente)
    call = interacao.user.voice and interacao.user.voice.channel
    perto = {m.id for m in call.members if m != interacao.user} if call else set()

    caixas = [em_caixa(nick, numero) for nick, numero, m in lista if numero and (pessoa or m.id in perto)]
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


@app_commands.context_menu(name="Ver ficha")
@app_commands.guild_only()
async def ver_ficha(interacao: discord.Interaction, membro: discord.Member):
    await interacao.response.defer(ephemeral=True)
    canal = achar(interacao.guild.text_channels, CANAL)
    mensagem = (await fichas(canal)).get(membro.id) if canal else None
    ficha = mensagem.embeds[0] if mensagem else None
    nick, numero = separar_apelido(membro)
    numero = numero or ficha and (valor(ficha, ID) or "").strip("`")
    texto = em_caixa(nick, numero) if numero else ""
    if ficha:
        await interacao.followup.send(texto, embed=ficha, ephemeral=True)
    else:
        await interacao.followup.send(f"{texto}{limpo(nick)} ainda não preencheu a ficha.", ephemeral=True)


class Ids(commands.Cog):
    @app_commands.command(description="Mostra o ID no jogo do pessoal, pronto pra copiar e convidar")
    @app_commands.describe(pessoa="Só o de uma pessoa")
    async def ids(self, interacao: discord.Interaction, pessoa: discord.Member | None = None):
        await mostrar(interacao, pessoa)


async def setup(bot):
    bot.tree.add_command(ver_ficha)
    await bot.add_cog(Ids())
