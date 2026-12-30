"""Reunião com chamada. A liderança marca, o bot avisa o clã, chama de novo na hora e anota quem apareceu.

Quem não pode ir avisa pelo botão, como pede a regra 8. A chamada é feita no canal de voz Reunião: quem passa por
lá, de 15 minutos antes até ele ficar vazio, entra na lista. No fim, a liderança recebe quem foi, quem avisou e
quem faltou.
Não usa banco de dados: a data e as listas ficam no próprio aviso, e é por ele que o bot se acha quando religa.
"""
import re
from datetime import date, datetime, time, timedelta

import discord
from discord import ui
from discord.ext import commands, tasks

import visual
from montar import de_cargo_pra_cima
from recursos.apresentacao import CARGO_DE_MEMBRO, e_membro
from recursos.avisos import chamando
from recursos.comum import (BRASILIA, Corrigir, achar, agora, anotar, e_lideranca, limpo, quem_ta, sem_parar,
                            separar_apelido, tem_botao)

CANAL, CALL, CANAL_DA_LIDERANCA = "avisos", "Reunião", "liderança"
CLA = de_cargo_pra_cima(CARGO_DE_MEMBRO)
CEDO = timedelta(minutes=15)  # quem chega antes da hora também conta
VAZIA = timedelta(minutes=15)  # sem ninguém na call por esse tempo, acabou
MAXIMO = timedelta(hours=4)  # depois disso a chamada fecha, mesmo se ficou gente de papo na call
TARDE = timedelta(hours=1)  # o bot voltou mais de 1 hora depois do começo: não adianta mais chamar

MARCADA, ROLANDO, ACABOU, CANCELADA = "Reunião marcada", "Reunião rolando", "Reunião encerrada", "Reunião cancelada"
NAO_VAO, FORAM = "Não vão poder", "Apareceram"
DIAS = ("Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo")


def ler_hora(texto):
    """Aceita "21h", "21h30", "21:30" e "21". Devolve None se não der pra entender."""
    achado = re.fullmatch(r"([0-9]{1,2})(?:[h:]([0-9]{2}))?(?:h|hs|hrs|hora|horas)?", "".join(texto.lower().split()))
    if not achado or int(achado[1]) > 23 or int(achado[2] or 0) > 59:
        return None
    return time(int(achado[1]), int(achado[2] or 0))


class Reuniao:
    """Uma reunião que ainda não acabou. Tudo o que tem aqui tá escrito no aviso dela."""

    def __init__(self, mensagem):
        self.mensagem, self.aviso = mensagem, mensagem.embeds[0]
        marca = re.search(r"^<t:([0-9]+):F>", self.aviso.description, re.M)
        self.quando = datetime.fromtimestamp(int(marca[1]), BRASILIA)
        self.avisaram, self.foram = quem_ta(self.aviso, NAO_VAO), quem_ta(self.aviso, FORAM)
        self.com_gente = None  # a última vez que o bot viu alguém na call

    async def escrever(self, titulo=None, **mudancas):
        antes, self.aviso.title = self.aviso.title, titulo or self.aviso.title
        anotar(self.aviso, NAO_VAO, self.avisaram, "Ninguém avisou")
        if self.foram or self.aviso.title == ACABOU:
            anotar(self.aviso, FORAM, self.foram, "Ninguém")
        try:
            self.mensagem = await self.mensagem.edit(embed=self.aviso, **mudancas)
        except discord.HTTPException:
            self.aviso.title = antes  # não mudou lá, então a próxima volta tenta de novo
            raise


# ---------------------------------------------------------------- marcar e cancelar
class Marcar(ui.Modal, title="Marcar reunião"):
    dia = ui.Label(text="Dia", component=ui.Select(placeholder="Escolhe o dia"))
    hora = ui.Label(text="Hora", component=ui.TextInput(max_length=10, placeholder="Ex.: 21h ou 21:30"),
                    description="No horário de Brasília.")
    assunto = ui.Label(text="Assunto", component=ui.TextInput(max_length=150, placeholder="Ex.: onde vai ser a base"))

    def __init__(self, dia=None, hora=None, assunto=None):
        super().__init__()
        for i in range(14):
            data = agora().date() + timedelta(days=i)
            nome = ("Hoje", "Amanhã")[i] if i < 2 else DIAS[data.weekday()]
            self.dia.component.add_option(label=f"{nome}, {data:%d/%m}", value=data.isoformat(),
                                          default=data.isoformat() == dia)
        self.hora.component.default, self.assunto.component.default = hora, assunto

    async def on_submit(self, interacao):
        dia, texto, assunto = self.dia.component.values[0], self.hora.component.value, self.assunto.component.value
        servidor, hora = interacao.guild, ler_hora(texto)
        canal, call = achar(servidor.text_channels, CANAL), achar(servidor.voice_channels, CALL)
        quando, erro = datetime.combine(date.fromisoformat(dia), hora or time(), BRASILIA), None
        if canal is None or call is None:
            erro = f"Não achei o #{CANAL} ou o canal de voz {CALL}."
        elif hora is None:
            erro = f"Não entendi a hora \"{texto}\". Escreve tipo 21h ou 21:30."
        elif quando <= agora():
            erro = "Essa hora já passou."
        if erro:
            refazer = Corrigir(lambda: Marcar(dia, texto, assunto))
            await interacao.response.send_message(erro, ephemeral=True, view=refazer)
            return
        await interacao.response.defer(ephemeral=True, thinking=True)
        marca = int(quando.timestamp())
        aviso = discord.Embed(title=MARCADA, colour=visual.AMARELO, description=(
            f"**{limpo(assunto)}**\n<t:{marca}:F>, <t:{marca}:R>\nNo canal {call.mention}"))
        anotar(aviso, NAO_VAO, [], "Ninguém avisou")
        aviso.set_footer(text=f"Marcada por {separar_apelido(interacao.user)[0]}")
        mensagem = await canal.send(embed=aviso, view=BotoesDoAviso(), **chamando(servidor, *CLA))
        interacao.client.get_cog("Reunioes").abertas[mensagem.id] = Reuniao(mensagem)
        await interacao.followup.send(f"Marcada pra <t:{marca}:F>, com aviso no {canal.mention}. Na hora eu chamo de "
                                      "novo e começo a chamada.", ephemeral=True)


class Cancelar(ui.Modal, title="Cancelar reunião"):
    motivo = ui.Label(text="Motivo", component=ui.TextInput(max_length=100, placeholder="Ex.: metade do clã não pode"),
                      description="O clã é avisado. Pra mudar o dia, cancela e marca outra.")

    def __init__(self, reuniao):
        super().__init__()
        self.reuniao = reuniao

    async def on_submit(self, interacao):
        reuniao, abertas = self.reuniao, interacao.client.get_cog("Reunioes").abertas
        if abertas.pop(reuniao.mensagem.id, None) is None:
            await interacao.response.send_message("Essa já acabou ou já foi cancelada.", ephemeral=True)
            return
        await interacao.response.defer(ephemeral=True, thinking=True)
        reuniao.aviso.colour = None
        reuniao.aviso.add_field(name="Motivo", value=limpo(self.motivo.component.value))
        await reuniao.escrever(CANCELADA, view=None)
        await reuniao.mensagem.reply(**chamando(interacao.guild, *CLA, texto="essa reunião foi cancelada."))
        await interacao.followup.send("Cancelada, e o clã foi avisado.", ephemeral=True)


class BotoesDoAviso(ui.View):
    FALTA = "onryu:reuniao:falta"

    def __init__(self):
        super().__init__(timeout=None)

    async def achar_reuniao(self, interacao):
        reuniao = interacao.client.get_cog("Reunioes").abertas.get(interacao.message.id)
        if reuniao is None:
            await interacao.response.send_message("Essa reunião já acabou.", ephemeral=True)
        return reuniao

    @ui.button(label="Não vou poder", style=discord.ButtonStyle.secondary, custom_id=FALTA)
    async def falta(self, interacao, botao):
        reuniao, eu = await self.achar_reuniao(interacao), interacao.user.id
        if reuniao is None:
            return
        if eu in reuniao.avisaram:
            reuniao.avisaram.remove(eu)
            resposta = "Boa, então te espero lá."
        else:
            reuniao.avisaram.append(eu)
            resposta = "Anotado, a liderança vai ver que você avisou. Se der pra ir, clica de novo."
        await interacao.response.send_message(resposta, ephemeral=True)
        await reuniao.escrever()

    @ui.button(label="Cancelar", style=discord.ButtonStyle.secondary, custom_id="onryu:reuniao:cancelar")
    async def cancelar(self, interacao, botao):
        if not e_lideranca(interacao.user):
            await interacao.response.send_message("Só Oficial e Líder cancelam reunião.", ephemeral=True)
        elif reuniao := await self.achar_reuniao(interacao):
            await interacao.response.send_modal(Cancelar(reuniao))


async def marcar(interacao):
    if e_lideranca(interacao.user):
        await interacao.response.send_modal(Marcar())
    else:
        await interacao.response.send_message("Só Oficial e Líder marcam reunião.", ephemeral=True)


# ---------------------------------------------------------------- a chamada
class Reunioes(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.abertas = {}  # id do aviso -> Reuniao

    async def cog_load(self):
        self.bot.add_view(BotoesDoAviso())

    async def cog_unload(self):
        self.olhar.cancel()

    @commands.Cog.listener()
    async def on_servidor_pronto(self):
        self.olhar.start()
        for servidor in self.bot.guilds:
            canal = achar(servidor.text_channels, CANAL)
            if canal is None or achar(servidor.voice_channels, CALL) is None:
                print(f"Não achei o #{CANAL} ou o canal de voz {CALL} em {servidor.name}. Sem eles não dá pra marcar "
                      "reunião.")
                continue
            async for mensagem in canal.history(limit=200):
                if mensagem.author.id == servidor.me.id and tem_botao(mensagem, BotoesDoAviso.FALTA):
                    self.abertas[mensagem.id] = Reuniao(mensagem)

    @tasks.loop(seconds=30)
    async def olhar(self):
        for reuniao in list(self.abertas.values()):
            with sem_parar("a reunião"):
                try:
                    await self.acompanhar(reuniao)
                except discord.NotFound:  # apagaram o aviso, então a reunião não vale mais
                    self.abertas.pop(reuniao.mensagem.id, None)

    async def acompanhar(self, reuniao):
        servidor, hora = reuniao.mensagem.guild, agora()
        passou = hora - reuniao.quando
        if passou < -CEDO:
            return
        call = achar(servidor.voice_channels, CALL)
        na_call = [membro.id for membro in call.members if not membro.bot] if call else []
        chegaram = [pessoa for pessoa in na_call if pessoa not in reuniao.foram]
        reuniao.foram += chegaram
        if na_call or reuniao.com_gente is None:
            reuniao.com_gente = hora
        comecou = passou >= timedelta() and reuniao.aviso.title == MARCADA

        if comecou and passou > TARDE:
            reuniao.aviso.add_field(name="Chamada", value="Não deu pra fazer, o bot tava desligado na hora.")
            await reuniao.escrever(ACABOU, view=None)
            self.abertas.pop(reuniao.mensagem.id, None)
        elif min(passou, hora - reuniao.com_gente) >= VAZIA or passou >= MAXIMO:
            await self.encerrar(reuniao)
        elif comecou:
            await reuniao.escrever(ROLANDO)
            texto = f"a reunião é agora, no {call.mention}." if call else "a reunião é agora."
            await reuniao.mensagem.reply(**chamando(servidor, *CLA, texto=texto))
        elif chegaram:
            await reuniao.escrever()

    async def encerrar(self, reuniao):
        """Fecha a lista do aviso e manda a chamada completa pra liderança."""
        servidor, foram = reuniao.mensagem.guild, reuniao.foram
        reuniao.aviso.colour = None
        await reuniao.escrever(ACABOU, view=None)
        self.abertas.pop(reuniao.mensagem.id, None)
        canal = achar(servidor.text_channels, CANAL_DA_LIDERANCA)
        if canal is None:
            return
        avisaram = [pessoa for pessoa in reuniao.avisaram if pessoa not in foram]
        faltaram = [m.id for m in servidor.members if e_membro(m) and not m.bot and m.id not in {*foram, *avisaram}]
        chamada = discord.Embed(title=f"Chamada da reunião de {reuniao.quando:%d/%m}", colour=visual.AZUL,
                                description=reuniao.aviso.description.splitlines()[0])
        for nome, gente in ((FORAM, foram), ("Avisaram antes", avisaram), ("Faltaram sem avisar", faltaram)):
            anotar(chamada, f"{nome} ({len(gente)})", gente, "Ninguém")
        await canal.send(embed=chamada)


async def setup(bot):
    await bot.add_cog(Reunioes(bot))
