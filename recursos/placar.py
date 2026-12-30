"""Placar na lateral: o saldo do clã e a contagem do wipe, no nome de dois canais travados no topo da lista.

O saldo vem do #caixa e muda a cada venda. O wipe vem do aviso no #avisos (ver wipe.py).
O Discord só deixa trocar o nome de um canal 2 vezes a cada 10 minutos. Numa sequência de vendas o número daqui
atrasa um pouco, e o do painel do #caixa não.
"""
import asyncio

from discord.ext import commands, tasks

from montar import achar_placar
from recursos import wipe
from recursos.caixa import CANAL as CAIXA, ler_saldo
from recursos.comum import achar, agora, com_ponto, sem_parar

SALDO, WIPE = "Saldo", "Wipe"


def contagem(quando):
    if quando is None:
        return f"{WIPE}: sem data"
    dias = (quando.date() - agora().date()).days
    if dias > 1:
        return f"{WIPE} em {dias} dias"
    minutos = f"{quando.minute:02}" if quando.minute else ""
    return f"{WIPE} {'amanhã' if dias else 'hoje'}, {quando.hour}h{minutos}"


async def escrever(servidor, qual, texto):
    """Troca o nome do canal, se mudou. O ícone na frente fica."""
    canal = achar_placar(servidor.voice_channels, qual)
    if canal:
        icone, barra, _ = canal.name.rpartition("・")
        if canal.name != (nome := f"{icone}{barra}{texto}"):
            await canal.edit(name=nome, reason="Placar")


class Placar(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_unload(self):
        self.olhar.cancel()

    @commands.Cog.listener()
    async def on_servidor_pronto(self):
        for servidor in self.bot.guilds:
            if None in (achar_placar(servidor.voice_channels, qual) for qual in (SALDO, WIPE)):
                print(f"Não achei o placar em {servidor.name}. Abre o onryu.bat pra criar.")
        self.olhar.start()

    @commands.Cog.listener()
    async def on_placar_mudou(self):
        """Começa a volta de novo. Se uma troca de nome tava na fila do Discord, ela dá lugar pra nova."""
        self.olhar.cancel()
        await asyncio.sleep(1)
        if not self.olhar.is_running():  # dois avisos juntos começam uma volta só
            self.olhar.start()

    @tasks.loop(minutes=5)
    async def olhar(self):
        for servidor in self.bot.guilds:
            with sem_parar("o placar da lateral"):
                quando = await wipe.conferir(servidor)
                caixa = achar(servidor.text_channels, CAIXA)
                saldo = await ler_saldo(caixa) if caixa else 0
                await asyncio.gather(escrever(servidor, WIPE, contagem(quando)),
                                     escrever(servidor, SALDO, f"{SALDO}: {com_ponto(saldo)}"))


async def setup(bot):
    await bot.add_cog(Placar(bot))
