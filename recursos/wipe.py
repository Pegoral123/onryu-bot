"""Contagem do wipe. A liderança diz o dia que o servidor do jogo começou, o dia que ele termina e a hora, e o bot
acompanha pelo horário de Brasília.

No fim o servidor fecha e leva tudo, e o clã escolhe outro. Por isso a conta não se repete sozinha: trocou de
servidor, alguém marca de novo.
Não usa banco de dados: as datas ficam no aviso do #avisos, e é dali que o bot lê. Apagou o aviso, acabou a contagem.
"""
import asyncio
import contextlib
import re
from datetime import date, datetime, time, timedelta

import discord
from discord import ui

import visual
from recursos.avisos import chamando
from recursos.comum import BRASILIA, Corrigir, achar, agora, e_lideranca, escrever_hora, ler_hora, opcoes_de_dia

CANAL, CANAL_DA_LIDERANCA = "avisos", "liderança"
DURA = 7  # dias que um servidor do jogo tem durado. Só serve pra estranhar uma data digitada errado
LEMBRA = timedelta(days=1)  # quanto antes sai o lembrete
MARCA = "Contagem do wipe"  # vai no rodapé, e é por ela que o bot acha o aviso
UM_AVISO_POR_VEZ = asyncio.Lock()  # senão um lembrete da data velha podia sair por cima de uma marcada agora

MARCADO, CHEGANDO, WIPOU = "Wipe marcado", "O wipe tá chegando", "Wipou!"
TEXTOS = {
    MARCADO: "No fim o servidor fecha e leva dinheiro, base, arma e carro. Quer que eu te chame um dia antes? Digita "
             "`/menu` e marca Wipe em **Meus avisos**.",
    CHEGANDO: "Gasta o que der: dinheiro, base, arma e carro vão embora com o servidor.",
    WIPOU: "Servidor novo, tudo do zero. A contagem volta quando a liderança marcar o próximo.",
}


# ---------------------------------------------------------------- o aviso
def andamento(comeco, fim):
    """Em que dia o servidor tá: "🟩🟩🟩⬜⬜⬜⬜ Dia 3 de 7"."""
    total, hoje = (fim - comeco).days, (agora() - comeco).days + 1
    if hoje < 1:
        return "Ainda não abriu"
    barra = "🟩" * hoje + "⬜" * (total - hoje) + " " if total <= 10 else ""
    return f"{barra}Dia {hoje} de {total}"


def descrever(titulo, comeco=None, fim=None):
    linhas = []
    if comeco:
        linhas.append(f"{'Começou' if comeco <= agora() else 'Começa'}: <t:{int(comeco.timestamp())}:f>")
    if fim:
        linhas.append(f"Termina: <t:{int(fim.timestamp())}:F>, <t:{int(fim.timestamp())}:R>")
    if comeco:
        linhas.append(andamento(comeco, fim))
    return "\n".join([*linhas, "", TEXTOS[titulo]]).strip()


def e_aviso(mensagem):
    return (mensagem.author.id == mensagem.guild.me.id and bool(mensagem.embeds)
            and mensagem.embeds[0].footer.text == MARCA)


async def ler(canal):
    """(mensagem, começo, fim) do aviso que tá valendo. Sem aviso, ou se já wipou, o fim é None."""
    async for mensagem in canal.history(limit=200):
        if e_aviso(mensagem):
            # O começo é escrito com "f" e o fim com "F". Aviso de antes da v13 só tem o fim.
            datas = {estilo: datetime.fromtimestamp(int(numero), BRASILIA) for numero, estilo in
                     re.findall(r"<t:([0-9]+):([fF])>", mensagem.embeds[0].description or "")}
            return mensagem, datas.get("f"), datas.get("F")
    return None, None, None


async def publicar(canal, titulo, comeco=None, fim=None, chamar=False):
    """Manda o aviso novo e tira o antigo, pra ficar um só."""
    aviso = discord.Embed(title=titulo, description=descrever(titulo, comeco, fim), colour=visual.AMARELO)
    novo = await canal.send(embed=aviso.set_footer(text=MARCA), **(chamando(canal.guild, "Wipe") if chamar else {}))
    async for mensagem in canal.history(limit=200, before=novo):
        if e_aviso(mensagem):
            await mensagem.delete()


async def conferir(servidor):
    """Quando é o próximo wipe, ou None. Aproveita pra virar o dia no aviso e mandar o lembrete que tiver na hora.
    Quem chama é o relógio do placar."""
    canal = achar(servidor.text_channels, CANAL)
    if canal is None:
        return None
    async with UM_AVISO_POR_VEZ:
        mensagem, comeco, fim = await ler(canal)
        if fim is None:
            return None
        aviso, falta = mensagem.embeds[0], fim - agora()
        if falta > timedelta():
            if falta <= LEMBRA and aviso.title != CHEGANDO:
                await publicar(canal, CHEGANDO, comeco, fim, chamar=True)
            elif comeco and andamento(comeco, fim) not in aviso.description:  # virou o dia
                aviso.description = descrever(aviso.title, comeco, fim)
                await mensagem.edit(embed=aviso)
            return fim
        # Ficou desligado e voltou dias depois? Atualiza, mas não acorda ninguém.
        await publicar(canal, WIPOU, chamar=falta > -timedelta(hours=6))
    if lideranca := achar(servidor.text_channels, CANAL_DA_LIDERANCA):
        await lideranca.send("O servidor do jogo fechou. Faltam duas coisas: **Mexer no saldo**, com \"O saldo certo "
                             "é\" e 0, e **Marcar wipe** quando o clã escolher o servidor novo. Os botões tão na "
                             "mensagem fixada deste canal.")
    return None


# ---------------------------------------------------------------- marcar
class Marcar(ui.Modal, title="Marcar wipe"):
    comecou = ui.Label(text="Dia que o servidor começou", component=ui.Select(placeholder="Escolhe o dia"))
    termina = ui.Label(text="Dia que ele termina", component=ui.Select(placeholder="Escolhe o dia"))
    hora = ui.Label(text="Hora", component=ui.TextInput(max_length=10, placeholder="Ex.: 14h ou 14:30"),
                    description="De Brasília. Ele termina na mesma hora em que começou.")

    def __init__(self, comecou=None, termina=None, hora=None):
        super().__init__()
        self.comecou.component.options = opcoes_de_dia(range(1, -14, -1), comecou)  # de amanhã pra trás
        self.termina.component.options = opcoes_de_dia(range(25), termina)
        self.hora.component.default = hora

    async def on_submit(self, interacao):
        dias, texto = (self.comecou.component.values[0], self.termina.component.values[0]), self.hora.component.value
        canal, hora = achar(interacao.guild.text_channels, CANAL), ler_hora(texto)
        comeco, fim = (datetime.combine(date.fromisoformat(dia), hora or time(), BRASILIA) for dia in dias)
        erro = None
        if canal is None:
            erro = f"Não achei o canal #{CANAL}."
        elif hora is None:
            erro = f"Não entendi a hora \"{texto}\". Escreve tipo 14h ou 14:30."
        elif fim <= comeco:
            erro = "O dia que termina tem que vir depois do dia que começou."
        elif fim <= agora():
            erro = "Essa data já passou, então o servidor já teria fechado."
        if erro:
            await interacao.response.send_message(erro, ephemeral=True, view=Corrigir(lambda: Marcar(*dias, texto)))
            return
        await interacao.response.defer(ephemeral=True, thinking=True)
        async with UM_AVISO_POR_VEZ:
            await publicar(canal, MARCADO, comeco, fim)
        interacao.client.dispatch("placar_mudou")
        marca, total = int(fim.timestamp()), (fim - comeco).days
        estranho = (f" Só confere uma coisa: deu {total} {'dias' if total > 1 else 'dia'}, e os servidores do jogo têm "
                    f"durado {DURA}." if total != DURA else "")
        await interacao.followup.send(f"Marcado: termina <t:{marca}:F>, <t:{marca}:R>. Já tá no {canal.mention} e na "
                                      f"lateral.{estranho}", ephemeral=True)


async def marcar(interacao):
    """Abre o formulário, já com as datas que tão valendo, pra dar pra corrigir só uma delas."""
    if not e_lideranca(interacao.user):
        await interacao.response.send_message("Só Oficial e Líder marcam o wipe.", ephemeral=True)
        return
    antes, canal = (), achar(interacao.guild.text_channels, CANAL)
    with contextlib.suppress(asyncio.TimeoutError, discord.HTTPException):  # o Discord só espera 3 segundos
        _, comeco, fim = await asyncio.wait_for(ler(canal), 1.5) if canal else (None, None, None)
        if fim:
            antes = comeco and comeco.date().isoformat(), fim.date().isoformat(), escrever_hora(fim)
    await interacao.response.send_modal(Marcar(*antes))
