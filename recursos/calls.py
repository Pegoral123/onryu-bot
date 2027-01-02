"""Call na hora: entrou em "Criar call", nasce uma call da pessoa. Quando esvazia, ela some.

O menu, o Bora e o SOS também abrem uma. Como aí a pessoa pode nem tá em call, ela espera vazia por uns minutos.
O nome e o limite mudam pelo /call, de qualquer canal, ou pelo botão no chat da call. O dono também muda pela
engrenagem do canal, e essa parte funciona até com o bot desligado.
Não usa banco de dados: o dono vai escrito no botão, e é por ele que o bot reconhece as calls quando religa.
"""
import asyncio
import contextlib
import logging
import re
from datetime import timedelta

import discord
from discord import app_commands, ui
from discord.ext import commands, tasks

import visual
from montar import botoes, chave
from recursos.apresentacao import e_membro
from recursos.comum import achar, e_lideranca, emojis_de, limpo, separar_apelido, sem_parar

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


def cabem(limite):
    return f"Cabem {limite} pessoas" if limite else "Sem limite de pessoas"


def painel(nome, limite, dono_id):
    return ui.LayoutView(timeout=None).add_item(ui.Container(
        ui.TextDisplay(f"### {limpo(nome)}\n"
                       f"<@{dono_id}>, essa call é tua. {cabem(limite)}, e ela some quando todo mundo sair.\n"
                       "-# O `/call` edita ela de qualquer canal."),
        ui.ActionRow(Ajustar(dono_id)), accent_colour=visual.AMARELO))


def pode_editar(membro, call, dono_id):
    """Quem criou e a liderança. Se quem criou saiu, quem ficou na call também."""
    dentro = {pessoa.id for pessoa in call.members}
    return membro.id == dono_id or e_lideranca(membro) or dono_id not in dentro and membro.id in dentro


# ---------------------------------------------------------------- editar
class Editar(ui.Modal, title="Editar call"):
    def __init__(self, calls, call):
        super().__init__()
        self.calls, self.call = calls, call
        self.nome = ui.TextInput(default=calls.nome_de(call)[:40], max_length=40, placeholder="Ex.: Farm no banco")
        self.limite = ui.Select(options=[
            discord.SelectOption(label=f"{n} pessoas" if n else "Sem limite", value=str(n),
                                 default=n == call.user_limit)
            for n in sorted({0, call.user_limit} | LIMITES)])
        self.add_item(ui.Label(text="Nome da call", component=self.nome))
        self.add_item(ui.Label(text="Quantas pessoas cabem", component=self.limite))

    async def on_submit(self, interacao):
        await interacao.response.defer(ephemeral=True, thinking=True)
        nome = " ".join(self.nome.value.split()) or self.calls.nome_de(self.call)
        resposta = await self.calls.mudar(self.call, nome, int(self.limite.values[0]), interacao.user)
        await interacao.followup.send(resposta, ephemeral=True)


class Ajustar(ui.DynamicItem[ui.Button], template=MARCA):
    """O botão no chat da call. O id do dono vai nele, e é por aí que o bot reconhece a call quando religa."""
    def __init__(self, dono_id):
        super().__init__(ui.Button(label="Editar call", style=discord.ButtonStyle.primary,
                                   custom_id=f"onryu:call:{dono_id}"))
        self.dono_id = dono_id

    @classmethod
    async def from_custom_id(cls, interacao, item, achado):
        return cls(int(achado[1]))

    async def callback(self, interacao):
        if pode_editar(interacao.user, interacao.channel, self.dono_id):
            await interacao.response.send_modal(Editar(interacao.client.get_cog("Calls"), interacao.channel))
        else:
            await interacao.response.send_message(f"Essa call é de <@{self.dono_id}>. Se a pessoa sair, quem ficou "
                                                  "pode editar.", ephemeral=True)


async def editar(interacao):
    """O /call e o botão do menu: edita a call em que a pessoa tá. Se não puder, a que ela abriu."""
    membro, calls = interacao.user, interacao.client.get_cog("Calls")
    atual = membro.voice and membro.voice.channel
    for call in (atual, calls.call_de(membro)):
        if call and call.id in calls.donos and pode_editar(membro, call, calls.donos[call.id]):
            await interacao.response.send_modal(Editar(calls, call))
            return
    if atual and atual.id in calls.donos:
        resposta = (f"A {atual.mention} é de <@{calls.donos[atual.id]}>. Se a pessoa sair, quem ficou pode editar. "
                    "Quer uma tua? Clica aqui.")
    else:
        resposta = "Você não tem call automática aberta agora. Abre uma aqui e edita com o `/call`."
    await interacao.response.send_message(resposta, ephemeral=True,
                                          view=visual.atalhos(emojis_de(interacao.guild), visual.CRIAR_CALL))


# ---------------------------------------------------------------- nascer e sumir
class Calls(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.donos = {}  # id da call -> id do dono. Só entra aqui o que o bot criou, e só isso ele apaga
        self.criando = set()
        self.trocando = {}  # id da call -> (nome novo, a troca), que o Discord pode segurar por uns minutos

    async def cog_load(self):
        self.bot.add_dynamic_items(Ajustar)

    async def cog_unload(self):
        self.varrer.cancel()

    def entrada_de(self, servidor):
        return achar((c for c in servidor.voice_channels if c.id not in self.donos), ENTRADA)

    def call_de(self, membro):
        """A call que a pessoa abriu e ainda tá de pé."""
        return next((c for c in membro.guild.voice_channels if self.donos.get(c.id) == membro.id), None)

    def nome_na_fila(self, call):
        """O nome novo que o Discord ainda tá segurando, ou None."""
        nome, troca = self.trocando.get(call.id, (None, None))
        return nome if troca and not troca.done() else None

    def nome_de(self, call):
        return self.nome_na_fila(call) or sem_icone(call.name)

    def tirar_da_fila(self, call):
        if call.id in self.trocando:
            self.trocando.pop(call.id)[1].cancel()

    @commands.Cog.listener()
    async def on_ready(self):
        """Ligou, ou a internet caiu e voltou: arruma o que aconteceu enquanto isso."""
        for servidor in self.bot.guilds:
            for canal in servidor.voice_channels:
                _, dono_id = await self.achar_painel(canal)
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

    async def achar_painel(self, canal):
        """(o painel, quem criou), se for uma call daqui. O chat só é lido se alguém tem permissão própria no canal."""
        if not any(p.manage_channels and not isinstance(alvo, discord.Role) for alvo, p in canal.overwrites.items()):
            return None, None
        async for mensagem in canal.history(limit=5, oldest_first=True):
            for custom_id in botoes(mensagem.components) if mensagem.author.id == self.bot.user.id else ():
                if achado := re.fullmatch(MARCA, custom_id):
                    return mensagem, int(achado[1])
        return None, None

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
        self.tirar_da_fila(call)
        try:
            await call.delete(reason="Call vazia")
        except discord.NotFound:
            pass
        except discord.HTTPException as erro:
            log.warning("Não apaguei a call vazia %s (%s).", call, erro)

    async def mudar(self, call, nome, limite, quem):
        """Faz o que a pessoa escolheu no formulário e devolve o que responder pra ela."""
        self.tirar_da_fila(call)  # o nome do formulário vale mais que o da fila, e o limite não pode esperar por ele
        try:
            if limite != call.user_limit:
                await call.edit(user_limit=limite, reason=f"Pedido de {quem}")
            if nome != sem_icone(call.name):
                await self.trocar_nome(call, nome)
        except discord.NotFound:
            return "Essa call já acabou."
        except discord.HTTPException as erro:
            log.warning("Não editei a call %s (%s). O cargo do bot precisa de 'Gerenciar canais' e 'Conectar'.",
                        call, erro)
            return ("O Discord não me deixou editar essa call. Quem cuida do servidor confere se o cargo do bot tem "
                    "**Gerenciar canais** e **Conectar**.")
        with contextlib.suppress(discord.HTTPException):
            mensagem, dono_id = await self.achar_painel(call)
            if mensagem:
                await mensagem.edit(view=painel(nome, limite, dono_id))
        if self.nome_na_fila(call):
            return (f"{cabem(limite)}. Já o nome **{limpo(nome)}** entra sozinho em alguns minutos, porque o Discord "
                    "só deixa trocar 2 vezes a cada 10 minutos.")
        return f"Pronto, ficou assim: {call.mention}. {cabem(limite)}."

    async def trocar_nome(self, call, nome):
        """Se o Discord segurar a troca, ninguém fica esperando: ela fica na fila e entra quando ele liberar."""
        async def trocar():
            try:
                await call.edit(name=com_icone(nome), reason="Nome escolhido na call")
            except discord.HTTPException as erro:  # devolve em vez de estourar: pode não ter mais ninguém esperando
                return erro

        troca = asyncio.create_task(trocar())
        self.trocando[call.id] = nome, troca
        await asyncio.wait({troca}, timeout=5)
        erro = troca.result() if troca.done() and not troca.cancelled() else None
        if erro:
            raise erro

    @app_commands.command(description="Edita a tua call automática: o nome e quantas pessoas cabem")
    async def call(self, interacao: discord.Interaction):
        await editar(interacao)


async def abrir_pelo_menu(interacao):
    membro, calls = interacao.user, interacao.client.get_cog("Calls")
    if not e_membro(membro):
        await interacao.response.send_message("Só quem já é do clã abre call.", ephemeral=True)
        return
    await interacao.response.defer(ephemeral=True, thinking=True)
    if call := calls.call_de(membro):
        resposta = f"Você já tem uma aberta: {call.mention}."
    elif call := await calls.abrir(membro, f"Call de {separar_apelido(membro)[0]}"):
        if membro.voice and await calls.levar(membro, call):
            resposta = f"Te levei pra {call.mention}."
        else:
            resposta = f"Tá aberta: {call.mention}. Se ninguém entrar em {ESPERA} minutos, ela some."
    else:
        await interacao.followup.send(f"Não consegui abrir a call. Tenta entrar no canal {ENTRADA}.", ephemeral=True)
        return
    await interacao.followup.send(resposta, ephemeral=True,
                                  view=visual.atalhos(emojis_de(interacao.guild), visual.EDITAR_CALL))


async def setup(bot):
    await bot.add_cog(Calls(bot))
