"""Contagem do wipe. A liderança copia o SERVER LIFETIME do menu do jogo, e o bot faz a conta do dia.

No ROB RUN cada servidor dura 7 dias. Aí vem o Federal Raid, que leva tudo e fecha o servidor. Por isso a conta não
se repete sozinha: quando o clã escolhe outro servidor, alguém marca de novo.
Não usa banco de dados: a data fica no aviso do #avisos, e é dali que o bot lê. Apagou o aviso, acabou a contagem.
"""
import asyncio
import re
from datetime import datetime, timedelta

import discord
from discord import ui

import visual
from recursos.avisos import chamando
from recursos.comum import BRASILIA, Corrigir, achar, agora, e_lideranca

CANAL, CANAL_DA_LIDERANCA = "avisos", "liderança"
DURA = timedelta(days=7)  # a Kefir avisou que isso ainda pode mudar
LEMBRA = timedelta(days=1)  # quanto antes sai o lembrete
MARCADO, CHEGANDO, WIPOU = "Wipe marcado", "O wipe tá chegando", "Wipou!"
MARCA = "Contagem do wipe"  # vai no rodapé, e é por ela que o bot acha o aviso
UM_AVISO_POR_VEZ = asyncio.Lock()  # senão um lembrete da data velha podia sair por cima de uma marcada agora


# ---------------------------------------------------------------- a conta
def ler_tempo(texto):
    """Aceita "3D 19H", "17H 11M" e "3 dias e 19 horas". Devolve None se não der pra entender."""
    achado = re.fullmatch(r"[^0-9]*?(?:([0-9]+)d[a-z]*)?(?:([0-9]+)h[a-z]*)?(?:([0-9]+)m[a-z]*)?",
                          "".join(texto.lower().split()))
    if not achado or not any(achado.groups()):
        return None
    dias, horas, minutos = (int(numero or 0) for numero in achado.groups())
    return timedelta(days=dias, hours=horas, minutes=minutos)


def sem_minutos(viveu):
    """De 1 dia pra cima o jogo só mostra dias e horas."""
    return viveu >= timedelta(days=1) and not viveu % timedelta(hours=1)


def calcular(viveu, hora):
    """Quando o servidor completa os 7 dias.

    Sem os minutos, o wipe pode ser até 1 hora antes da conta. Fica a hora cheia que cabe nesse intervalo, porque os
    servidores de todo dia abrem em hora cheia.
    """
    fim = hora + DURA - viveu
    return fim.replace(minute=0, second=0, microsecond=0) if sem_minutos(viveu) else fim


# ---------------------------------------------------------------- o aviso
def e_aviso(mensagem):
    return (mensagem.author.id == mensagem.guild.me.id and bool(mensagem.embeds)
            and mensagem.embeds[0].footer.text == MARCA)


async def ler(canal):
    """(título, data) do aviso que tá valendo, ou (None, None)."""
    async for mensagem in canal.history(limit=200):
        if e_aviso(mensagem):
            aviso = mensagem.embeds[0]
            data = re.search(r"<t:([0-9]+):F>", aviso.description or "")
            return aviso.title, data and datetime.fromtimestamp(int(data[1]), BRASILIA)
    return None, None


async def publicar(canal, titulo, texto, quando=None, chamar=False):
    """Manda o aviso novo e tira o antigo, pra ficar um só."""
    if quando:
        marca = int(quando.timestamp())
        texto = f"<t:{marca}:F>, <t:{marca}:R>.\n{texto}"
    aviso = discord.Embed(title=titulo, description=texto, colour=visual.AMARELO).set_footer(text=MARCA)
    novo = await canal.send(embed=aviso, **(chamando(canal.guild, "Wipe") if chamar else {}))
    async for mensagem in canal.history(limit=200, before=novo):
        if e_aviso(mensagem):
            await mensagem.delete()


async def conferir(servidor):
    """Quando é o próximo wipe, ou None. Se tá na hora de um lembrete, manda. Quem chama é o relógio do placar."""
    canal = achar(servidor.text_channels, CANAL)
    if canal is None:
        return None
    async with UM_AVISO_POR_VEZ:
        titulo, quando = await ler(canal)
        if quando is None:
            return None
        falta = quando - agora()
        if falta > timedelta():
            if falta <= LEMBRA and titulo != CHEGANDO:
                await publicar(canal, CHEGANDO, "Gasta o que der: dinheiro, base, arma e carro vão embora com o "
                               "servidor.", quando, chamar=True)
            return quando
        # Ficou desligado e voltou dias depois? Atualiza, mas não acorda ninguém.
        await publicar(canal, WIPOU, "Servidor novo, tudo do zero. A contagem volta quando a liderança marcar o "
                       "próximo.", chamar=falta > -timedelta(hours=6))
    if lideranca := achar(servidor.text_channels, CANAL_DA_LIDERANCA):
        await lideranca.send("O servidor do jogo fechou. Faltam duas coisas: **Mexer no saldo**, com \"O saldo certo "
                             "é\" e 0, e **Marcar wipe** quando o clã escolher o servidor novo. Os botões tão na "
                             "mensagem fixada deste canal.")
    return None


# ---------------------------------------------------------------- marcar
class Marcar(ui.Modal, title="Marcar wipe"):
    viveu = ui.Label(text="SERVER LIFETIME", component=ui.TextInput(max_length=30, placeholder="Ex.: 3D 19H"),
                     description="Copia do menu do jogo, em cima do RUN. É quanto ele já viveu, não quanto falta.")

    def __init__(self, viveu=None):
        super().__init__()
        self.viveu.component.default = viveu

    async def on_submit(self, interacao):
        texto, canal = self.viveu.component.value, achar(interacao.guild.text_channels, CANAL)
        viveu, erro = ler_tempo(texto), None
        if canal is None:
            erro = f"Não achei o canal #{CANAL}."
        elif viveu is None:
            erro = f"Não entendi \"{texto}\". Escreve igual tá no jogo, tipo 3D 19H."
        elif viveu >= DURA:
            erro = f"O servidor dura {DURA.days} dias, então ele já teria fechado. Confere o número."
        if erro:
            await interacao.response.send_message(erro, ephemeral=True, view=Corrigir(lambda: Marcar(texto)))
            return
        await interacao.response.defer(ephemeral=True, thinking=True)
        quando = calcular(viveu, agora())
        async with UM_AVISO_POR_VEZ:
            await publicar(canal, MARCADO, "O servidor fecha e leva dinheiro, base, arma e carro. Quer que eu te chame "
                           "um dia antes? Digita `/menu` e marca Wipe em **Meus avisos**.", quando)
        interacao.client.dispatch("placar_mudou")
        folga = " Pode variar até 1 hora, porque o jogo não mostrou os minutos." if sem_minutos(viveu) else ""
        await interacao.followup.send(f"Marcado pra <t:{int(quando.timestamp())}:F>, no {canal.mention} e na "
                                      f"lateral.{folga}", ephemeral=True)


async def marcar(interacao):
    if e_lideranca(interacao.user):
        await interacao.response.send_modal(Marcar())
    else:
        await interacao.response.send_message("Só Oficial e Líder marcam o wipe.", ephemeral=True)
