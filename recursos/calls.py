"""Call na hora: entrou em "Criar call", nasce uma call da pessoa. Quando esvazia, ela some.

O menu, o Bora e o SOS também abrem uma. Como aí a pessoa pode nem tá em call, ela espera vazia por uns minutos.
No chat da call sai um botão pra mudar o nome e o limite. O dono também muda pela engrenagem do canal,
e essa parte funciona até com o bot desligado.
Não usa banco de dados: o dono vai escrito no botão, e é por ele que o bot reconhece as calls quando religa.
"""
import asyncio
import contextlib
import logging
import re
from datetime import timedelta

import discord
from discord import ui
from discord.ext import commands, tasks

import visual
from montar import botoes, chave
from recursos.apresentacao import e_membro
from recursos.comum import achar, e_lideranca, separar_apelido, sem_parar

ENTRADA = "Criar call"  # o canal onde se entra pra criar; quem vê ele tá no estrutura.py
ICONE = "🔊"
LIMITES = {2, 3, 4, 5, 6, 8, 10, 12, 15, 20}  # o que aparece pra escolher
MARCA = r"onryu:call:(\d+)"
ESPERA = 15  # minutos que uma call aberta por botão fica vazia, esperando alguém entrar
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


def sobrou(call):
    return not call.members and discord.utils.utcnow() - call.created_at > timedelta(minutes=ESPERA)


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

    async def cog_unload(self):
        self.varrer.cancel()

    def entrada_de(self, servidor):
        return achar((c for c in servidor.voice_channels if c.id not in self.donos), ENTRADA)

    @commands.Cog.listener()
    async def on_ready(self):
        """Ligou, ou a internet caiu e voltou: arruma o que aconteceu enquanto isso."""
        for servidor in self.bot.guilds:
            for canal in servidor.voice_channels:
                dono_id = await self.dono_da(canal)
                if dono_id:
                    self.donos[canal.id] = dono_id
            entrada = self.entrada_de(servidor)
            if entrada is None:
                print(f'Não achei o canal "{ENTRADA}" em {servidor.name}. Abre o onryu.bat pra criar.')
                continue
            for membro in list(entrada.members):
                await self.receber(membro)
        if not self.varrer.is_running():
            self.varrer.start()

    @tasks.loop(minutes=5)
    async def varrer(self):
        """Apaga as que esvaziaram com o bot desligado e as abertas por botão onde ninguém entrou."""
        for call in [canal for servidor in self.bot.guilds for canal in servidor.voice_channels]:
            if call.id in self.donos and sobrou(call):
                with sem_parar("as calls vazias"):
                    await self.apagar(call)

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
            await self.receber(membro)

    async def receber(self, membro):
        """Entrou em Criar call: abre a dela e leva ela pra lá."""
        if membro.id in self.criando:  # entrou, saiu e entrou de novo antes de ficar pronta
            return
        self.criando.add(membro.id)
        try:
            call = await self.abrir(membro, f"Call de {separar_apelido(membro)[0]}")
            if call and not await self.levar(membro, call):
                await self.apagar(call)
        finally:
            self.criando.discard(membro.id)

    async def abrir(self, dono, nome, limite=0):
        """Cria uma call da pessoa, com o painel no chat. Devolve None se não deu."""
        servidor, entrada = dono.guild, self.entrada_de(dono.guild)
        if entrada is None:
            return None
        try:
            call = await servidor.create_voice_channel(
                com_icone(nome), category=entrada.category, user_limit=limite, reason=f"Call pra {dono}",
                overwrites={**entrada.overwrites, servidor.self_role or servidor.me: DO_BOT, dono: DO_DONO})
            self.donos[call.id] = dono.id
            await call.send(view=painel(nome, limite, dono.id))
        except discord.HTTPException as erro:
            log.warning("Não abri a call de %s (%s). O cargo do bot precisa de 'Gerenciar canais', 'Mover "
                        "membros' e 'Conectar'.", dono, erro)
            return None
        return call

    async def levar(self, membro, call):
        """Devolve False se não deu, quase sempre porque a pessoa já saiu de call."""
        try:
            await membro.move_to(call)
        except discord.HTTPException as erro:
            if erro.code != JA_SAIU:
                log.warning("Não levei %s pra call dela (%s). O cargo do bot precisa de 'Mover membros' e "
                            "'Conectar'.", membro, erro)
            return False
        return True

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


async def abrir_pelo_menu(interacao):
    membro, calls = interacao.user, interacao.client.get_cog("Calls")
    if not e_membro(membro):
        await interacao.response.send_message("Só quem já é do clã abre call.", ephemeral=True)
        return
    await interacao.response.defer(ephemeral=True, thinking=True)
    call = next((c for c in interacao.guild.voice_channels if calls.donos.get(c.id) == membro.id), None)
    if call:
        resposta = f"Você já tem uma aberta: {call.mention}."
    elif call := await calls.abrir(membro, f"Call de {separar_apelido(membro)[0]}"):
        if membro.voice and await calls.levar(membro, call):
            resposta = f"Te levei pra {call.mention}. O nome e o limite mudam no chat dela."
        else:
            resposta = (f"Tá aberta: {call.mention}. O nome e o limite mudam no chat dela. Se ninguém entrar em "
                        f"{ESPERA} minutos, ela some.")
    else:
        resposta = f"Não consegui abrir a call. Tenta entrar no canal {ENTRADA}."
    await interacao.followup.send(resposta, ephemeral=True)


async def setup(bot):
    await bot.add_cog(Calls(bot))
