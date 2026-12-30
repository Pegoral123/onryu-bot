"""Call na hora: entrou em "Criar call", nasce uma call da pessoa. Quando esvazia, ela some.

No chat da call sai um botão pra mudar o nome e o limite. O dono também muda pela engrenagem do canal,
e essa parte funciona até com o bot desligado.
Não usa banco de dados: o dono vai escrito no botão, e é por ele que o bot reconhece as calls quando religa.
"""
import asyncio
import contextlib
import logging
import re

import discord
from discord import ui
from discord.ext import commands

import visual
from montar import chave
from recursos.comum import achar, botoes, e_lideranca, separar_apelido

ENTRADA = "Criar call"  # o canal onde se entra pra criar; quem vê ele tá no estrutura.py
ICONE = "🔊"
LIMITES = {2, 3, 4, 5, 6, 8, 10, 12, 15, 20}  # o que aparece pra escolher
MARCA = r"onryu:call:(\d+)"
JA_SAIU = 40032  # como o Discord avisa que a pessoa não tá mais em call nenhuma

DO_DONO = discord.PermissionOverwrite(view_channel=True, connect=True, manage_channels=True)
# Sem "connect" o Discord nega o resto junto, e o bot não consegue nem mover nem apagar.
DO_BOT = discord.PermissionOverwrite(view_channel=True, connect=True, manage_channels=True, move_members=True,
                                     send_messages=True, read_message_history=True)

log = logging.getLogger("onryu")


def com_icone(nome):
    return f"{ICONE}・{nome}"[:100]


def sem_icone(nome):
    return nome.split("・", 1)[-1]


def painel(nome, limite, dono_id):
    pessoas = f"Cabem {limite} pessoas" if limite else "Sem limite de pessoas"
    return ui.LayoutView(timeout=None).add_item(ui.Container(
        ui.TextDisplay(f"### {discord.utils.escape_markdown(nome)}\n"
                       f"<@{dono_id}>, essa call é tua. {pessoas}, e ela some quando todo mundo sair."),
        ui.ActionRow(Ajustar(dono_id)), accent_colour=visual.AMARELO))


# ---------------------------------------------------------------- nome e limite
class Ajustes(ui.Modal, title="Nome e limite da call"):
    def __init__(self, calls, canal, dono_id):
        super().__init__()
        self.calls, self.canal, self.dono_id = calls, canal, dono_id
        self.nome = ui.TextInput(default=sem_icone(canal.name)[:40], max_length=40, placeholder="Ex.: Farm no banco")
        self.limite = ui.Select(options=[
            discord.SelectOption(label=f"{n} pessoas" if n else "Sem limite", value=str(n),
                                 default=n == canal.user_limit)
            for n in sorted({0, canal.user_limit} | LIMITES)])
        self.add_item(ui.Label(text="Nome da call", component=self.nome))
        self.add_item(ui.Label(text="Quantas pessoas cabem", component=self.limite))

    async def on_submit(self, interacao):
        limite = int(self.limite.values[0])
        nome = " ".join(self.nome.value.split()) or sem_icone(self.canal.name)
        await interacao.response.edit_message(view=painel(nome, limite, self.dono_id))
        with contextlib.suppress(discord.NotFound):  # a call acabou enquanto a pessoa preenchia
            if limite != self.canal.user_limit:
                await self.canal.edit(user_limit=limite, reason=f"Pedido de {interacao.user}")
            if nome != sem_icone(self.canal.name) and not await self.calls.trocar_nome(self.canal, nome):
                await interacao.followup.send("O nome novo entra sozinho em alguns minutos: o Discord só deixa "
                                              "trocar 2 vezes a cada 10 minutos.", ephemeral=True)


class Ajustar(ui.DynamicItem[ui.Button], template=MARCA):
    def __init__(self, dono_id):
        super().__init__(ui.Button(label="Nome e limite", style=discord.ButtonStyle.primary,
                                   custom_id=f"onryu:call:{dono_id}"))
        self.dono_id = dono_id

    @classmethod
    async def from_custom_id(cls, interacao, item, achado):
        return cls(int(achado[1]))

    async def interaction_check(self, interacao):
        dentro = {membro.id for membro in interacao.channel.members}
        herdou = self.dono_id not in dentro and interacao.user.id in dentro
        if interacao.user.id == self.dono_id or herdou or e_lideranca(interacao.user):
            return True
        await interacao.response.send_message("Só quem criou a call muda isso. Se a pessoa sair, quem ficou pode.",
                                              ephemeral=True)
        return False

    async def callback(self, interacao):
        calls = interacao.client.get_cog("Calls")
        await interacao.response.send_modal(Ajustes(calls, interacao.channel, self.dono_id))


# ---------------------------------------------------------------- nascer e sumir
class Calls(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.donos = {}  # id da call -> id do dono. Só entra aqui o que o bot criou, e só isso ele apaga
        self.criando = set()
        self.trocando = {}  # id da call -> troca de nome que o Discord tá segurando

    async def cog_load(self):
        self.bot.add_dynamic_items(Ajustar)

    @commands.Cog.listener()
    async def on_ready(self):
        """Ligou, ou a internet caiu e voltou: arruma o que aconteceu enquanto isso."""
        for servidor in self.bot.guilds:
            for canal in servidor.voice_channels:
                dono_id = await self.dono_da(canal)
                if dono_id:
                    self.donos[canal.id] = dono_id
                    if not canal.members:
                        await self.apagar(canal)
            entrada = achar((c for c in servidor.voice_channels if c.id not in self.donos), ENTRADA)
            if entrada is None:
                print(f'Não achei o canal "{ENTRADA}" em {servidor.name}. Abre o onryu.bat pra criar.')
                continue
            for membro in list(entrada.members):
                await self.criar(membro, entrada)

    async def dono_da(self, canal):
        """Quem criou, se for uma call daqui. O chat só é lido se alguém tem permissão própria no canal."""
        if not any(p.manage_channels and not isinstance(alvo, discord.Role) for alvo, p in canal.overwrites.items()):
            return None
        async for mensagem in canal.history(limit=5, oldest_first=True):
            for custom_id in botoes(mensagem.components) if mensagem.author.id == self.bot.user.id else ():
                if achado := re.fullmatch(MARCA, custom_id):
                    return int(achado[1])
        return None

    @commands.Cog.listener()
    async def on_voice_state_update(self, membro, antes, depois):
        if antes.channel == depois.channel:  # só mutou ou abriu a câmera
            return
        if antes.channel and antes.channel.id in self.donos and not antes.channel.members:
            await self.apagar(antes.channel)
        entrou = depois.channel
        if entrou and entrou.id not in self.donos and chave(entrou.name) == chave(ENTRADA) and not membro.bot:
            await self.criar(membro, entrou)

    async def criar(self, membro, entrada):
        if membro.id in self.criando:  # entrou, saiu e entrou de novo antes de ficar pronta
            return
        self.criando.add(membro.id)
        nome, call = f"Call de {separar_apelido(membro)[0]}", None
        servidor = entrada.guild
        try:
            call = await servidor.create_voice_channel(
                com_icone(nome), category=entrada.category, reason=f"{membro} entrou em {ENTRADA}",
                overwrites={**entrada.overwrites, servidor.self_role or servidor.me: DO_BOT, membro: DO_DONO})
            self.donos[call.id] = membro.id
            await membro.move_to(call)
        except discord.HTTPException as erro:
            if call:
                await self.apagar(call)
            if erro.code != JA_SAIU:
                log.warning("Não criei a call de %s (%s). O cargo do bot precisa de 'Gerenciar canais', "
                            "'Mover membros' e 'Conectar'.", membro, erro)
            return
        finally:
            self.criando.discard(membro.id)
        with contextlib.suppress(discord.NotFound):  # saiu tão rápido que a call já sumiu
            await call.send(view=painel(nome, 0, membro.id))

    async def apagar(self, call):
        if self.donos.pop(call.id, None) is None:
            return
        if troca := self.trocando.pop(call.id, None):
            troca.cancel()
        try:
            await call.delete(reason="Call vazia")
        except discord.NotFound:
            pass
        except discord.HTTPException as erro:
            log.warning("Não apaguei a call vazia %s (%s).", call, erro)

    async def trocar_nome(self, call, nome):
        """Devolve False se o Discord segurou a troca. Aí ela fica na fila e entra quando ele liberar."""
        if antiga := self.trocando.pop(call.id, None):
            antiga.cancel()

        async def trocar():
            with contextlib.suppress(discord.HTTPException):  # a call pode acabar antes da vez dela
                await call.edit(name=com_icone(nome), reason="Nome escolhido na call")

        troca = self.trocando[call.id] = asyncio.create_task(trocar())
        await asyncio.wait({troca}, timeout=5)
        return troca.done()


async def setup(bot):
    await bot.add_cog(Calls(bot))
